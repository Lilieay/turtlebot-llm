"""Check typed requests on ROS and bounded transport failure behavior."""

import time
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest

rclpy = pytest.importorskip('rclpy')
Context = pytest.importorskip('rclpy.context').Context
SingleThreadedExecutor = pytest.importorskip('rclpy.executors').SingleThreadedExecutor
Node = pytest.importorskip('rclpy.node').Node
Parameter = pytest.importorskip('rclpy.parameter').Parameter
Time = pytest.importorskip('rclpy.time').Time
UserRequest = pytest.importorskip('ai_interfaces.msg').UserRequest

from agent_pkg.testing import text_input_node  # noqa: E402, I100


def test_official_receiver_gets_two_original_texts_with_fresh_ros_deadlines():
    """Receive official requests with separate UUIDs and full lifetimes."""
    context = Context()
    rclpy.init(context=context)
    sender = text_input_node.TextInputNode(context=context, parameter_overrides=[
        Parameter('use_sim_time', value=True),
    ])
    receiver = Node('text_input_receiver', context=context)
    executor = SingleThreadedExecutor(context=context)
    executor.add_node(receiver)
    received = []
    subscription = receiver.create_subscription(
        UserRequest, '/guide/user_request', received.append, 10,
    )
    texts = ['  พาไปบูธคอม  ', 'กลับจุดเริ่มต้น']
    try:
        assert sender.publish_text(' \t') is False
        for index, text in enumerate(texts, start=1):
            sender.get_clock().set_ros_time_override(Time(seconds=index * 100))
            assert sender.publish_text(text) is True
            deadline = time.monotonic() + 5.0
            while len(received) < index and time.monotonic() < deadline:
                executor.spin_once(timeout_sec=0.02)
            assert len(received) == index
        assert [request.text for request in received] == texts
        assert len({request.request_id for request in received}) == 2
        for index, request in enumerate(received, start=1):
            assert str(UUID(request.request_id)) == request.request_id
            assert UUID(request.request_id).version == 4
            assert request.session_id == 'mock-session-metadata-only'
            assert (request.valid_until.sec, request.valid_until.nanosec) == (
                index * 100 + 30, 0,
            )
        assert sender.publish_text('') is False
        executor.spin_once(timeout_sec=0.1)
        assert len(received) == 2
    finally:
        receiver.destroy_subscription(subscription)
        executor.remove_node(receiver)
        executor.shutdown()
        receiver.destroy_node()
        sender.destroy_node()
        context.shutdown()


def publisher_stub(monkeypatch, *, subscribers=1):
    """Replace transport boundaries without initializing a ROS graph."""
    publisher = Mock(topic_name='/remapped/user_request')
    publisher.get_subscription_count.return_value = subscribers
    logger = Mock()
    clock = SimpleNamespace(now=lambda: Time(seconds=100))
    node = SimpleNamespace(
        context=SimpleNamespace(get_domain_id=lambda: 87), _publisher=publisher,
        get_logger=lambda: logger, get_clock=lambda: clock,
    )
    monkeypatch.setattr(text_input_node.rclpy, 'ok', lambda *, context: True)
    return node, publisher, logger, clock


@pytest.mark.parametrize('text', ['', ' \t\n'])
def test_blank_text_does_not_publish_or_allocate_a_request(monkeypatch, text):
    """Ignore empty input before touching transport or request identity."""
    node, publisher, _, _ = publisher_stub(monkeypatch)
    identifier = Mock()
    monkeypatch.setattr(text_input_node, 'uuid4', identifier)
    assert text_input_node.TextInputNode.publish_text(node, text) is False
    publisher.publish.assert_not_called()
    publisher.get_subscription_count.assert_not_called()
    publisher.wait_for_all_acked.assert_not_called()
    identifier.assert_not_called()


def test_missing_subscriber_stops_after_five_seconds_without_sending(monkeypatch):
    """Bound discovery independently of ROS time and never queue stale input."""
    node, publisher, logger, _ = publisher_stub(monkeypatch, subscribers=0)
    elapsed = [0.0]
    waits = []

    def advance(seconds):
        waits.append(seconds)
        elapsed[0] += seconds

    monkeypatch.setattr(text_input_node.time, 'monotonic', lambda: elapsed[0])
    monkeypatch.setattr(text_input_node.time, 'sleep', advance)
    identifier = Mock()
    monkeypatch.setattr(text_input_node, 'uuid4', identifier)
    assert text_input_node.TextInputNode.publish_text(node, 'พาไปบูธคอม') is False
    assert 5.0 <= elapsed[0] <= 5.1
    assert waits and all(0 < seconds <= 0.1 for seconds in waits)
    publisher.publish.assert_not_called()
    publisher.wait_for_all_acked.assert_not_called()
    identifier.assert_not_called()
    message = logger.warning.call_args.args[0]
    assert 'not sent' in message
    assert '/remapped/user_request' in message
    assert 'ROS domain 87' in message
    assert 'Start intent_node' in message


def test_discovery_delay_does_not_consume_the_request_lifetime(monkeypatch):
    """Start the full ROS deadline when the receiver becomes available."""
    node, publisher, _, clock = publisher_stub(monkeypatch, subscribers=0)
    elapsed = [0.0]

    def discover(seconds):
        elapsed[0] += seconds
        publisher.get_subscription_count.return_value = 1
        clock.now = lambda: Time(seconds=200)

    monkeypatch.setattr(text_input_node.time, 'monotonic', lambda: elapsed[0])
    monkeypatch.setattr(text_input_node.time, 'sleep', discover)
    assert text_input_node.TextInputNode.publish_text(node, 'next booth') is True
    request = publisher.publish.call_args.args[0]
    assert request.valid_until.sec == 230
    assert request.valid_until.nanosec == 0


def test_publish_reports_local_publication_without_waiting_or_retrying(monkeypatch):
    """Publish once and direct the operator to the receiver's own log."""
    node, publisher, logger, _ = publisher_stub(monkeypatch)
    publisher.wait_for_all_acked.side_effect = AssertionError('must not wait for DDS acks')
    assert text_input_node.TextInputNode.publish_text(node, 'go home') is True
    publisher.publish.assert_called_once()
    publisher.wait_for_all_acked.assert_not_called()
    request = publisher.publish.call_args.args[0]
    logger.info.assert_called_once_with(
        f'Published {request.request_id} on /remapped/user_request; '
        f'check intent_node for Received request {request.request_id}.',
    )
    logger.warning.assert_not_called()


@pytest.mark.parametrize('ending', [
    EOFError, KeyboardInterrupt, text_input_node.ExternalShutdownException,
])
def test_interactive_exit_cleans_up_after_repeated_input(monkeypatch, ending):
    """Skip blank lines, send input, then destroy the node and ROS context."""
    node = SimpleNamespace(
        context=object(), publish_text=Mock(), destroy_node=Mock(),
    )
    initialized = [False]
    init = Mock(side_effect=lambda **kwargs: initialized.__setitem__(0, True))
    shutdown = Mock(side_effect=lambda: initialized.__setitem__(0, False))
    monkeypatch.setattr(text_input_node.rclpy, 'init', init)
    monkeypatch.setattr(text_input_node.rclpy, 'ok', lambda **kwargs: initialized[0])
    monkeypatch.setattr(text_input_node.rclpy, 'shutdown', shutdown)
    monkeypatch.setattr(text_input_node, 'TextInputNode', lambda: node)
    monkeypatch.setattr('builtins.input', Mock(side_effect=[' ', 'พาไปบูธคอม', ending()]))
    text_input_node.main()
    node.publish_text.assert_called_once_with('พาไปบูธคอม')
    node.destroy_node.assert_called_once()
    shutdown.assert_called_once()
    assert not initialized[0]


@pytest.mark.parametrize('invalid_input', [
    pytest.param(
        UnicodeDecodeError('utf-8', b'\xe0\xb8hello', 0, 2, 'invalid continuation byte'),
        id='decode-error',
    ),
    pytest.param('\udce0\udcb8hello', id='surrogateescaped-text'),
])
def test_invalid_utf8_input_is_skipped_before_the_next_valid_line(
    monkeypatch, invalid_input,
):
    """Reject malformed terminal input, then send the next valid request."""
    logger = Mock()
    node = SimpleNamespace(
        context=object(), publish_text=Mock(), destroy_node=Mock(),
        get_logger=lambda: logger,
    )
    initialized = [False]
    init = Mock(side_effect=lambda **kwargs: initialized.__setitem__(0, True))
    shutdown = Mock(side_effect=lambda: initialized.__setitem__(0, False))
    monkeypatch.setattr(text_input_node.rclpy, 'init', init)
    monkeypatch.setattr(text_input_node.rclpy, 'ok', lambda **kwargs: initialized[0])
    monkeypatch.setattr(text_input_node.rclpy, 'shutdown', shutdown)
    monkeypatch.setattr(text_input_node, 'TextInputNode', lambda: node)
    read_input = Mock(side_effect=[invalid_input, 'พาไปบูธคอม', EOFError()])
    monkeypatch.setattr('builtins.input', read_input)
    text_input_node.main()
    node.publish_text.assert_called_once_with('พาไปบูธคอม')
    assert read_input.call_count == 3
    logger.warning.assert_called_once()
    warning = logger.warning.call_args.args[0]
    assert 'UTF-8' in warning
    assert 'not sent' in warning
    assert 'stty iutf8' in warning
    node.destroy_node.assert_called_once()
    shutdown.assert_called_once()
    assert not initialized[0]


def test_external_shutdown_is_not_repeated_during_cleanup(monkeypatch):
    """Destroy the input node even when ROS has already shut down."""
    node = SimpleNamespace(context=object(), destroy_node=Mock())
    active = [True]

    def interrupted_input(_):
        active[0] = False
        raise text_input_node.ExternalShutdownException()

    shutdown = Mock()
    monkeypatch.setattr(text_input_node.rclpy, 'init', lambda **kwargs: None)
    monkeypatch.setattr(text_input_node.rclpy, 'ok', lambda **kwargs: active[0])
    monkeypatch.setattr(text_input_node.rclpy, 'shutdown', shutdown)
    monkeypatch.setattr(text_input_node, 'TextInputNode', lambda: node)
    monkeypatch.setattr('builtins.input', interrupted_input)
    text_input_node.main()
    node.destroy_node.assert_called_once()
    shutdown.assert_not_called()
