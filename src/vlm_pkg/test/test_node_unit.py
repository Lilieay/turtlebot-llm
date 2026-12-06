"""Test VlmNode lifecycle with WebSocket transport doubles."""

from concurrent.futures import Future
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from vlm_pkg.cloud import CloudError


@pytest.fixture
def runtime(monkeypatch):
    """Import the real node using isolated WebSocket API doubles, never real keys."""
    overrides = {}
    instances = []

    class Header:
        def __init__(self):
            self.stamp = 'capture-time'
            self.frame_id = 'source-camera'

    class Image:
        def __init__(self):
            self.header = Header()
            self.to_bgr = Mock(return_value=np.zeros((4, 4, 3), np.uint8))

    class SceneObservation:
        pass

    class ExternalShutdownException(Exception):
        pass

    class WsNode:
        def __init__(self, name, **kwargs):
            self.parameters = {}
            self.logger = Mock()
            self.publisher = Mock()
            self.timer = Mock()
            self.subscription_args = None
            self.destroyed = 0
            instances.append(self)

        def declare_parameter(self, name, value):
            self.parameters[name] = overrides.get(name, value)

        def get_parameter(self, name):
            return SimpleNamespace(value=self.parameters[name])

        def create_publisher(self, *args):
            self.publisher_args = args
            return self.publisher

        def create_subscription(self, *args):
            self.subscription_args = args
            return Mock()

        def create_timer(self, *args):
            return self.timer

        def get_logger(self):
            return self.logger

        def get_clock(self):
            return SimpleNamespace(
                now=lambda: SimpleNamespace(to_msg=lambda: 'completion-time')
            )

        def destroy_node(self):
            self.destroyed += 1

    class Executor:
        def __init__(self, **kwargs):
            self.jobs = []
            self.shutdown = Mock()

        def submit(self, fn, image):
            future = Future()
            self.jobs.append((fn, image, future))
            return future

    ws_node_mod = ModuleType('ai_interfaces.ws_node')
    ws_node_mod.__dict__.update({
        'WsNode': WsNode,
        'init': Mock(),
        'spin': Mock(),
        'ok': lambda: True,
        'shutdown': Mock(),
    })
    msg_mod = ModuleType('ai_interfaces.msg')
    msg_mod.__dict__.update({'SceneObservation': SceneObservation, 'Image': Image})
    types_mod = ModuleType('ai_interfaces.types')
    types_mod.__dict__.update({
        'Header': Header,
        'ExternalShutdownException': ExternalShutdownException,
        'qos_profile_sensor_data': object(),
    })
    root_mod = ModuleType('ai_interfaces')
    root_mod.__dict__.update({'ws_node': ws_node_mod})
    for name, module in (
        ('ai_interfaces', root_mod),
        ('ai_interfaces.ws_node', ws_node_mod),
        ('ai_interfaces.msg', msg_mod),
        ('ai_interfaces.types', types_mod),
    ):
        monkeypatch.setitem(sys.modules, name, module)

    source = Path(__file__).parents[1] / 'vlm_pkg' / 'vlm__node.py'
    spec = importlib.util.spec_from_file_location('vlm_node_under_test', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'ThreadPoolExecutor', Executor)
    monkeypatch.setattr(module, 'load_api_key', lambda *args: 'dummy-private-key')
    clock = [100.0]
    monkeypatch.setattr(module, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    return SimpleNamespace(
        module=module,
        overrides=overrides,
        instances=instances,
        Image=Image,
        ExternalShutdownException=ExternalShutdownException,
        clock=clock,
    )


def test_default_topics_and_no_image(runtime):
    """Wire the shared interface and wait without calling the cloud."""
    node = runtime.module.VlmNode()
    assert node.publisher_args[1] == '/vlm/scene'
    assert node.subscription_args[1] == '/camera/image_raw'
    node._tick()
    assert not node._executor.jobs
    node.destroy_node()


def test_only_one_request_and_latest_frame(runtime):
    """Keep one in-flight request and replace queued images with the latest."""
    node = runtime.module.VlmNode()
    first, middle, latest = [runtime.Image() for _ in range(3)]
    node._on_image(first)
    first.header.frame_id = 'changed-after-receipt'
    node._tick()
    node._on_image(middle)
    node._on_image(latest)
    node._tick()
    assert len(node._executor.jobs) == 1
    node._executor.jobs[0][2].set_result('ด้านหน้ามีคน')
    node._tick()
    msg = node.publisher.publish.call_args.args[0]
    assert msg.description == 'ด้านหน้ามีคน'
    assert msg.header.frame_id == 'source-camera'
    assert msg.header.stamp == 'capture-time'
    assert msg.generated_at == 'completion-time'
    assert msg.observation_id.startswith('obs-')
    node._tick()
    assert len(node._executor.jobs) == 1
    runtime.clock[0] += 5
    node._tick()
    assert len(node._executor.jobs) == 2
    assert node._executor.jobs[1][1] is latest
    node._executor.jobs[1][2].set_result('ด้านหน้ามีโต๊ะ')
    node._tick()
    second = node.publisher.publish.call_args.args[0]
    assert second.observation_id != msg.observation_id
    node.destroy_node()


@pytest.mark.parametrize('status', [400, 401, 403, 404, 413, 422])
def test_permanent_http_stops_requests(runtime, status):
    """Do not burn requests repeatedly with an invalid key or model."""
    node = runtime.module.VlmNode()
    node._on_image(runtime.Image())
    node._tick()
    node._executor.jobs[0][2].set_exception(CloudError(status))
    node._tick()
    runtime.clock[0] += 1000
    node._on_image(runtime.Image())
    node._tick()
    node.publisher.publish.assert_not_called()
    assert not node._enabled
    assert len(node._executor.jobs) == 1
    node.destroy_node()


@pytest.mark.parametrize(
    'error,delay',
    [
        (CloudError(429, 120), 120),
        (CloudError(503), 60),
        (ValueError('dummy-private-key must not be logged'), 60),
    ],
)
def test_retry_and_secret_redaction(runtime, error, delay):
    """Publish nothing on failure and wait the full required retry interval."""
    node = runtime.module.VlmNode()
    node._on_image(runtime.Image())
    node._tick()
    node._executor.jobs[0][2].set_exception(error)
    node._tick()
    assert node._next_request == 100 + delay
    assert 'dummy-private-key' not in str(node.logger.error.call_args)
    node.publisher.publish.assert_not_called()
    runtime.clock[0] += delay - 1
    node._on_image(runtime.Image())
    node._tick()
    assert len(node._executor.jobs) == 1
    runtime.clock[0] += 1
    node._tick()
    assert len(node._executor.jobs) == 2
    node.destroy_node()


def test_stale_queued_frame(runtime):
    """Discard queued input when the camera stops producing fresh frames."""
    node = runtime.module.VlmNode()
    node._on_image(runtime.Image())
    runtime.clock[0] += 31
    node._tick()
    assert not node._executor.jobs
    node.destroy_node()


def test_stale_cloud_result(runtime):
    """Suppress a description that has aged out during inference."""
    node = runtime.module.VlmNode()
    node._on_image(runtime.Image())
    node._tick()
    runtime.clock[0] += 31
    node._executor.jobs[0][2].set_result('old description')
    node._tick()
    node.publisher.publish.assert_not_called()
    node.logger.warning.assert_called_once()
    node.destroy_node()


@pytest.mark.parametrize(
    'name,value',
    [
        ('interval_sec', 0),
        ('interval_sec', float('nan')),
        ('max_frame_age_sec', -1),
        ('max_frame_age_sec', float('inf')),
        ('model', ' '),
    ],
)
def test_invalid_startup_cleans_node(runtime, name, value):
    """Invalid settings fail before resources leak."""
    runtime.overrides[name] = value
    with pytest.raises(ValueError):
        runtime.module.VlmNode()
    assert runtime.instances[-1].destroyed == 1


def test_missing_key_cleans_node(runtime, monkeypatch):
    """Release the partially built node when key configuration is missing."""

    def missing(*args):
        raise ValueError('missing key')

    monkeypatch.setattr(runtime.module, 'load_api_key', missing)
    with pytest.raises(ValueError):
        runtime.module.VlmNode()
    assert runtime.instances[-1].destroyed == 1


def test_webcam_header_failure_and_cleanup(runtime, monkeypatch):
    """Use capture time, discard failed reads, and release the camera once."""
    runtime.overrides['use_webcam'] = True
    camera = Mock()
    camera.read.return_value = (True, np.zeros((4, 4, 3), np.uint8))
    monkeypatch.setattr(
        runtime.module.cv2, 'VideoCapture', Mock(return_value=camera)
    )
    node = runtime.module.VlmNode()
    node._tick()
    assert node._pending[1].frame_id == 'camera_optical_frame'
    assert node._pending[1].stamp == 'completion-time'
    camera.read.return_value = (False, None)
    node._tick()
    node._tick()
    assert node._latest is None
    node.logger.warning.assert_called_once()
    node.destroy_node()
    node.destroy_node()
    camera.release.assert_called_once()
    node.timer.cancel.assert_called_once()
    node._executor.shutdown.assert_called_once_with(
        wait=True, cancel_futures=True
    )
    assert node.destroyed == 1


def test_unavailable_webcam_cleanup(runtime, monkeypatch):
    """Release the camera and node when opening a webcam fails."""
    runtime.overrides['use_webcam'] = True
    camera = Mock()
    camera.isOpened.return_value = False
    monkeypatch.setattr(
        runtime.module.cv2, 'VideoCapture', Mock(return_value=camera)
    )
    with pytest.raises(RuntimeError, match='Cannot open'):
        runtime.module.VlmNode()
    camera.release.assert_called_once()
    assert runtime.instances[-1].destroyed == 1


def test_ws_image_conversion(runtime, monkeypatch):
    """Decode Image payload to BGR before calling the cloud adapter."""
    node = runtime.module.VlmNode()
    describe = Mock(return_value='ด้านหน้ามีโต๊ะ')
    monkeypatch.setattr(runtime.module, 'describe_frame', describe)
    image = runtime.Image()
    assert node._describe(image) == 'ด้านหน้ามีโต๊ะ'
    image.to_bgr.assert_called_once_with()
    assert describe.call_args.args[1:] == (
        'dummy-private-key',
        'qwen/qwen3.8-27b',
    )
    node.destroy_node()


@pytest.mark.parametrize('interrupt', ['keyboard', 'external'])
def test_main_shutdown(runtime, interrupt):
    """Handle both keyboard and WebSocket executor shutdown without leaking nodes."""
    error = (
        KeyboardInterrupt
        if interrupt == 'keyboard'
        else runtime.ExternalShutdownException
    )
    runtime.module.ws_node.spin.side_effect = error()
    runtime.module.main()
    assert runtime.instances[-1].destroyed == 1
    runtime.module.ws_node.shutdown.assert_called_once()


def test_webcam_array_to_cloud(runtime, monkeypatch):
    """Pass webcam BGR arrays directly to the provider without decoding."""
    node = runtime.module.VlmNode()
    describe = Mock(return_value='มีวงกลม')
    monkeypatch.setattr(runtime.module, 'describe_frame', describe)
    frame = np.zeros((10, 10, 3), np.uint8)
    assert node._describe(frame) == 'มีวงกลม'
    assert describe.call_args.args[0] is frame
    node.destroy_node()


def test_main_startup_failure(runtime):
    """Shut down the WebSocket context if constructor configuration fails."""
    runtime.overrides['interval_sec'] = 0
    with pytest.raises(ValueError):
        runtime.module.main()
    runtime.module.ws_node.shutdown.assert_called_once()
    assert runtime.instances[-1].destroyed == 1


def test_external_context_already_shutdown(runtime):
    """Avoid a second shutdown when WebSocket context has already closed."""
    runtime.module.ws_node.spin.side_effect = runtime.ExternalShutdownException()
    runtime.module.ws_node.ok = lambda: False
    runtime.module.main()
    runtime.module.ws_node.shutdown.assert_not_called()


def test_worker_does_not_block_camera_callbacks(runtime, monkeypatch):
    """Keep accepting camera input while a real background thread is busy."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    started, release = Event(), Event()

    def slow_cloud(*args):
        started.set()
        assert release.wait(timeout=2)
        return 'ด้านหน้ามีโต๊ะ'

    monkeypatch.setattr(
        runtime.module, 'ThreadPoolExecutor', ThreadPoolExecutor
    )
    monkeypatch.setattr(runtime.module, 'describe_frame', slow_cloud)
    node = runtime.module.VlmNode()
    try:
        node._on_image(runtime.Image())
        node._tick()
        assert started.wait(timeout=1)
        first_future = node._pending[0]
        latest = runtime.Image()
        node._on_image(latest)
        node._tick()
        assert node._pending[0] is first_future
        assert node._latest[0] is latest
        assert not first_future.done()
        release.set()
        first_future.result(timeout=1)
        node._tick()
        assert node.publisher.publish.call_args.args[0].description == (
            'ด้านหน้ามีโต๊ะ'
        )
    finally:
        release.set()
        node.destroy_node()
