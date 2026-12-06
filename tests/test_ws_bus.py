"""Verify WebSocket hub pub/sub, RPC, parameter services, and actions."""

import time

import pytest

from ai_interfaces.action import CancelResponse, GoalResponse, GoalStatus, GuideToDestination
from ai_interfaces.msg import NavigationState, Subtitle, UserRequest, deserialize_message, serialize_message
from ai_interfaces.srv import Trigger
from ai_interfaces.types import (
    DurabilityPolicy, Parameter, ParameterDescriptor, QoSProfile, SetParametersResult,
)
from ai_interfaces.ws_node import (
    SingleThreadedWsExecutor, WsActionClient, WsActionServer, WsContext, WsNode,
)


def spin_until(executor, predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        executor.spin_once(timeout_sec=0.02)
    assert predicate(), 'WebSocket operation timed out'


def test_pubsub_fanout_retain_and_counts():
    ctx = WsContext()
    ctx.init()
    executor = SingleThreadedWsExecutor(context=ctx)
    pub_node = WsNode('pub_node', context=ctx)
    sub_node = WsNode('sub_node', context=ctx)
    executor.add_node(pub_node)
    executor.add_node(sub_node)
    try:
        pub = pub_node.create_publisher(
            NavigationState,
            '/robot/navigation_state',
            QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        msg = NavigationState(request_id='req-1', destination_id='A', phase='READY', ready_for_goal=True)
        pub.publish(msg)

        received = []
        sub = sub_node.create_subscription(NavigationState, '/robot/navigation_state', received.append, 10)
        spin_until(executor, lambda: len(received) == 1)
        assert received[0].phase == 'READY'
        assert received[0].ready_for_goal is True
        assert pub.get_subscription_count() == 1
        assert sub_node.count_publishers('/robot/navigation_state') == 1

        pub.publish(NavigationState(request_id='req-2', destination_id='B', phase='NAVIGATING'))
        spin_until(executor, lambda: len(received) == 2)
        assert received[1].destination_id == 'B'

        sub_node.destroy_subscription(sub)
        spin_until(executor, lambda: pub.get_subscription_count() == 0)
    finally:
        executor.shutdown()
        pub_node.destroy_node()
        sub_node.destroy_node()
        ctx.shutdown()


def test_rpc_trigger_and_disconnect_error():
    ctx = WsContext()
    ctx.init()
    executor = SingleThreadedWsExecutor(context=ctx)
    server_node = WsNode('srv_node', context=ctx)
    client_node = WsNode('cli_node', context=ctx)
    executor.add_node(server_node)
    executor.add_node(client_node)
    try:
        def handle(req, resp):
            resp.success = True
            resp.message = 'ok-ws'
            return resp

        server_node.create_service(Trigger, '/robot/navigation_outcome', handle)
        client = client_node.create_client(Trigger, '/robot/navigation_outcome')
        spin_until(executor, client.service_is_ready)
        fut = client.call_async(Trigger.Request())
        spin_until(executor, fut.done)
        assert fut.result().success is True
        assert fut.result().message == 'ok-ws'

        server_node.destroy_node()
        spin_until(executor, lambda: not client.service_is_ready())
        failed = client.call_async(Trigger.Request())
        spin_until(executor, failed.done)
        with pytest.raises(RuntimeError):
            failed.result()
    finally:
        executor.shutdown()
        server_node.destroy_node()
        client_node.destroy_node()
        ctx.shutdown()


def test_parameter_services_and_validation_over_websocket():
    ctx = WsContext()
    ctx.init()
    executor = SingleThreadedWsExecutor(context=ctx)
    node = WsNode('subtitle_node', context=ctx, parameter_overrides=[Parameter('mode', 'standard')])
    caller = WsNode('caller_node', context=ctx)
    executor.add_node(node)
    executor.add_node(caller)
    try:
        node.declare_parameter('mode', 'standard')
        node.declare_parameter('fixed', 1.5, ParameterDescriptor(read_only=True))
        node.add_on_set_parameters_callback(
            lambda params: SetParametersResult(
                all(p.value in ('standard', 'friendly') for p in params if p.name == 'mode'),
                'bad mode',
            ),
        )
        spin_until(executor, lambda: caller._is_service_ready('/subtitle_node/set_parameters'))

        fut_ok = caller._call_service(
            '/subtitle_node/set_parameters',
            {'parameters': [{'name': 'mode', 'value': 'friendly'}]},
            None,
        )
        spin_until(executor, fut_ok.done)
        assert fut_ok.result()['results'][0]['successful'] is True
        assert node.get_parameter('mode').value == 'friendly'

        fut_bad = caller._call_service(
            '/subtitle_node/set_parameters',
            {'parameters': [{'name': 'mode', 'value': 'unknown'}]},
            None,
        )
        spin_until(executor, fut_bad.done)
        assert fut_bad.result()['results'][0]['successful'] is False
        assert node.get_parameter('mode').value == 'friendly'

        fut_ro = caller._call_service(
            '/subtitle_node/set_parameters',
            {'parameters': [{'name': 'fixed', 'value': 2.0}]},
            None,
        )
        spin_until(executor, fut_ro.done)
        assert fut_ro.result()['results'][0]['successful'] is False
    finally:
        executor.shutdown()
        node.destroy_node()
        caller.destroy_node()
        ctx.shutdown()


def test_action_accept_reject_feedback_cancel_and_disconnect():
    ctx = WsContext()
    ctx.init()
    executor = SingleThreadedWsExecutor(context=ctx)
    server_node = WsNode('action_srv', context=ctx)
    client_node = WsNode('action_cli', context=ctx)
    executor.add_node(server_node)
    executor.add_node(client_node)
    active_handles = []
    try:
        def accept_goal(goal):
            return GoalResponse.ACCEPT if goal.destination_id in ('A', 'B') else GoalResponse.REJECT

        def accept_cancel(handle):
            return CancelResponse.ACCEPT

        def execute(handle):
            active_handles.append(handle)
            handle.publish_feedback(GuideToDestination.Feedback(distance_remaining_m=1.25))

        WsActionServer(
            server_node,
            GuideToDestination,
            '/guide/navigate',
            execute_callback=execute,
            goal_callback=accept_goal,
            cancel_callback=accept_cancel,
        )
        client = WsActionClient(client_node, GuideToDestination, '/guide/navigate')
        spin_until(executor, client.server_is_ready)

        rej = client.send_goal_async(GuideToDestination.Goal(request_id='r0', destination_id='Z'))
        spin_until(executor, rej.done)
        assert rej.result().accepted is False

        feedback = []
        acc = client.send_goal_async(
            GuideToDestination.Goal(request_id='r1', destination_id='A'),
            feedback_callback=lambda msg: feedback.append(msg.feedback.distance_remaining_m),
        )
        spin_until(executor, acc.done)
        handle = acc.result()
        assert handle.accepted is True
        res_fut = handle.get_result_async()
        spin_until(executor, lambda: len(feedback) == 1)
        assert feedback == [1.25]
        active_handles[-1].succeed(GuideToDestination.Result(error_code=0, error_msg=''))
        spin_until(executor, res_fut.done)
        assert res_fut.result().status == GoalStatus.STATUS_SUCCEEDED

        c_acc = client.send_goal_async(GuideToDestination.Goal(request_id='r2', destination_id='B'))
        spin_until(executor, c_acc.done)
        c_handle = c_acc.result()
        c_res = c_handle.get_result_async()
        cancel_fut = c_handle.cancel_goal_async()
        spin_until(executor, cancel_fut.done)
        assert len(cancel_fut.result().goals_canceling) == 1
        assert active_handles[-1].is_cancel_requested is True
        active_handles[-1].canceled(GuideToDestination.Result(error_code=1, error_msg='canceled'))
        spin_until(executor, c_res.done)
        assert c_res.result().status == GoalStatus.STATUS_CANCELED
        assert c_res.result().result.error_code == 1

        d_acc = client.send_goal_async(GuideToDestination.Goal(request_id='r3', destination_id='A'))
        spin_until(executor, d_acc.done)
        d_res = d_acc.result().get_result_async()
        server_node.destroy_node()
        spin_until(executor, d_res.done)
        assert d_res.result().status == GoalStatus.STATUS_ABORTED
        assert d_res.result().result.error_code == 99
    finally:
        executor.shutdown()
        server_node.destroy_node()
        client_node.destroy_node()
        ctx.shutdown()


def test_message_json_round_trip():
    req = UserRequest(request_id='r1', session_id='s1', text='ไปจุด A')
    decoded = deserialize_message(serialize_message(req), UserRequest)
    assert decoded == req
    sub = Subtitle(text='กำลังพาไปจุด A')
    assert deserialize_message(serialize_message(sub), Subtitle) == sub
