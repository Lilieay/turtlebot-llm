"""Test node lifecycle with ROS transport doubles."""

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
    """Import the real node using isolated ROS API doubles, never real keys."""
    overrides = {}
    instances = []

    class Header:
        def __init__(self):
            self.stamp = 'capture-time'
            self.frame_id = 'source-camera'

    class Image:
        def __init__(self):
            self.header = Header()

    class SceneObservation:
        pass

    class Node:
        def __init__(self, name):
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

    modules = {
        'rclpy': {
            'init': Mock(),
            'spin': Mock(),
            'ok': lambda: True,
            'shutdown': Mock(),
        },
        'rclpy.node': {'Node': Node},
        'rclpy.qos': {'qos_profile_sensor_data': object()},
        'rclpy.executors': {
            'ExternalShutdownException': type(
                'ExternalShutdownException', (Exception,), {}
            )
        },
        'ai_interfaces': {},
        'ai_interfaces.msg': {'SceneObservation': SceneObservation},
        'sensor_msgs': {},
        'sensor_msgs.msg': {'Image': Image},
        'std_msgs': {},
        'std_msgs.msg': {'Header': Header},
        'cv_bridge': {'CvBridge': Mock},
    }
    for name, attrs in modules.items():
        module = ModuleType(name)
        module.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, module)
    source = Path(__file__).parents[1] / 'vlm_pkg' / 'vlm__node.py'
    spec = importlib.util.spec_from_file_location(
        'vlm_node_under_test', source
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'ThreadPoolExecutor', Executor)
    monkeypatch.setattr(
        module, 'load_api_key', lambda *args: 'dummy-private-key'
    )
    clock = [100.0]
    # Replace this module's time reference without changing the global module.
    monkeypatch.setattr(
        module, 'time', SimpleNamespace(monotonic=lambda: clock[0])
    )
    return SimpleNamespace(
        module=module,
        overrides=overrides,
        instances=instances,
        Image=Image,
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
def test_invalid_startup_cleans_ros_node(runtime, name, value):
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
    """Release the camera and ROS node when opening a webcam fails."""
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


def test_ros_image_conversion(runtime, monkeypatch):
    """Use cv_bridge's BGR conversion before calling the cloud adapter."""
    node = runtime.module.VlmNode()
    describe = Mock(return_value='ด้านหน้ามีโต๊ะ')
    monkeypatch.setattr(runtime.module, 'describe_frame', describe)
    image = runtime.Image()
    assert node._describe(image) == 'ด้านหน้ามีโต๊ะ'
    node._bridge.imgmsg_to_cv2.assert_called_once_with(
        image, desired_encoding='bgr8'
    )
    assert describe.call_args.args[1:] == (
        'dummy-private-key',
        'qwen/qwen3.8-27b',
    )
    node.destroy_node()


@pytest.mark.parametrize('interrupt', ['keyboard', 'external'])
def test_main_shutdown(runtime, interrupt):
    """Handle both keyboard and ROS executor shutdown without leaking nodes."""
    error = (
        KeyboardInterrupt
        if interrupt == 'keyboard'
        else (runtime.module.ExternalShutdownException)
    )
    runtime.module.rclpy.spin.side_effect = error()
    runtime.module.main()
    assert runtime.instances[-1].destroyed == 1
    runtime.module.rclpy.shutdown.assert_called_once()


def test_webcam_array_to_cloud(runtime, monkeypatch):
    """Pass webcam BGR arrays directly to the provider without cv_bridge."""
    node = runtime.module.VlmNode()
    describe = Mock(return_value='มีวงกลม')
    monkeypatch.setattr(runtime.module, 'describe_frame', describe)
    frame = np.zeros((10, 10, 3), np.uint8)
    assert node._describe(frame) == 'มีวงกลม'
    assert describe.call_args.args[0] is frame
    node._bridge.imgmsg_to_cv2.assert_not_called()
    node.destroy_node()


def test_main_startup_failure(runtime, monkeypatch):
    """Shut down the ROS context if constructor configuration fails."""
    runtime.overrides['interval_sec'] = 0
    with pytest.raises(ValueError):
        runtime.module.main()
    runtime.module.rclpy.shutdown.assert_called_once()
    assert runtime.instances[-1].destroyed == 1


def test_external_context_already_shutdown(runtime):
    """Avoid a second shutdown when ROS has already closed the context."""
    runtime.module.rclpy.spin.side_effect = (
        runtime.module.ExternalShutdownException()
    )
    runtime.module.rclpy.ok = lambda: False
    runtime.module.main()
    runtime.module.rclpy.shutdown.assert_not_called()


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
