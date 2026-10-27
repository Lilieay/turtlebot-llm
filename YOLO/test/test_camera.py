"""Reproduce dropped webcam frames without opening a physical camera."""

import numpy as np
import pytest

from yolo_pkg import camera as module


class FakeCapture:
    """Model a device that yields frames, fails, or cannot open."""

    def __init__(self, frames=(), opened=True):
        self.frames = iter(frames)
        self.opened = opened
        self.releases = 0

    def isOpened(self):
        return self.opened

    def read(self):
        frame = next(self.frames, None)
        return frame is not None, frame

    def release(self):
        self.opened = False
        self.releases += 1


def setup_camera(monkeypatch, captures, timeout=10):
    """Use a controlled clock to exercise recovery without sleeping."""
    clock = [100.0]
    requested = []
    queue = iter(captures)

    def open_camera(index):
        requested.append(index)
        return next(queue)

    monkeypatch.setattr(module.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(module.cv2, 'VideoCapture', open_camera)
    return module.RecoveringCamera(3, timeout), clock, requested


def test_one_good_frame_then_dropped_frame_recovers(monkeypatch, capsys):
    """The user's one-frame-then-read-failure must not end the program."""
    first = np.zeros((4, 4, 3), np.uint8)
    second = np.ones((4, 4, 3), np.uint8)
    device = FakeCapture([first, None, second])
    camera, clock, requested = setup_camera(monkeypatch, [device])
    assert camera.read() is first
    assert camera.read() is None
    clock[0] += 0.1
    assert camera.read() is second
    assert requested == [3]
    assert 'Webcam recovered' in capsys.readouterr().err
    camera.release()
    assert device.releases == 1


def test_persistent_failure_reopens_same_device(monkeypatch):
    """A stalled capture is released before opening a replacement."""
    frame = np.ones((4, 4, 3), np.uint8)
    stalled, replacement = FakeCapture(), FakeCapture([frame])
    camera, clock, requested = setup_camera(monkeypatch, [stalled, replacement])
    assert camera.read() is None
    clock[0] += 2
    assert camera.read() is None
    assert stalled.releases == 1
    assert requested == [3, 3]
    assert camera.read() is frame
    camera.release()
    assert replacement.releases == 1


def test_unavailable_camera_eventually_stops(monkeypatch):
    """Repeated failures are bounded, even if reopening fails."""
    stalled, unavailable = FakeCapture(), FakeCapture(opened=False)
    camera, clock, _ = setup_camera(monkeypatch, [stalled, unavailable])
    assert camera.read() is None
    clock[0] += 2
    assert camera.read() is None
    clock[0] += 8
    with pytest.raises(RuntimeError, match='unavailable for 10s'):
        camera.read()
    camera.release()
    assert unavailable.releases == 1


def test_empty_frame_is_not_forwarded(monkeypatch):
    """An empty image must never reach the detector or preview."""
    device = FakeCapture([np.empty((0, 0, 3), np.uint8)])
    camera, _, _ = setup_camera(monkeypatch, [device])
    assert camera.read() is None
    camera.release()


def test_open_failure_releases_device(monkeypatch):
    """Initial permission/index errors remain clear and release the device."""
    device = FakeCapture(opened=False)
    monkeypatch.setattr(module.cv2, 'VideoCapture', lambda index: device)
    with pytest.raises(RuntimeError, match='Cannot open webcam'):
        module.RecoveringCamera(0)
    assert device.releases == 1


@pytest.mark.parametrize('timeout', [0, -1, float('nan'), float('inf')])
def test_invalid_timeout_fails_before_camera_open(monkeypatch, timeout):
    """Reject invalid recovery settings without touching hardware."""
    def unexpected(index):
        raise AssertionError('Camera must not be opened')

    monkeypatch.setattr(module.cv2, 'VideoCapture', unexpected)
    with pytest.raises(ValueError, match='timeout'):
        module.RecoveringCamera(0, timeout)


def test_cli_processes_pending_result_during_camera_dropout(monkeypatch, capsys):
    """Keep preview responsive and emit a valid result during a lost frame."""
    from concurrent.futures import Future
    import json

    from yolo_pkg import cli
    from yolo_pkg.detector import Observation

    frame = np.ones((4, 4, 3), np.uint8)
    device = FakeCapture([frame, None, frame])
    keys = iter([-1, -1, ord('q')])
    predictions, previews, destroyed = [], [], []

    class FakeDetector:
        def __init__(self, settings):
            pass

        def predict(self, image):
            predictions.append(image)
            return Observation('พบคน', (), 4, 4, 1)

    class Worker:
        def __init__(self, max_workers):
            assert max_workers == 1

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def submit(self, function, *args):
            future = Future()
            future.set_result(function(*args))
            return future

    monkeypatch.setattr(cli, 'Detector', FakeDetector)
    monkeypatch.setattr(cli, 'ThreadPoolExecutor', Worker)
    monkeypatch.setattr(module.cv2, 'VideoCapture', lambda index: device)
    monkeypatch.setattr(module.cv2, 'imshow',
                        lambda name, image: previews.append(image))
    monkeypatch.setattr(module.cv2, 'waitKey', lambda delay: next(keys))
    monkeypatch.setattr(module.cv2, 'destroyAllWindows',
                        lambda: destroyed.append(True))
    assert cli.main(['--show']) == 0
    output = capsys.readouterr()
    records = [json.loads(line) for line in output.out.splitlines()]
    assert len(records) == len(predictions) == 1
    assert records[0]['description'] == 'พบคน'
    assert all(image is not None and image.size for image in previews)
    assert 'retrying' in output.err and 'recovered' in output.err
    assert output.err.index('[1/3]') < output.err.index('Model ready')
    assert output.err.index('[2/3]') < output.err.index('[3/3]')
    assert 'Camera streaming: 4x4' in output.err
    assert device.releases == 1 and destroyed == [True]


def test_cli_announces_model_loading_before_it_can_wait(monkeypatch, capsys):
    """An interrupted model load must still show which stage was waiting."""
    from yolo_pkg import cli

    def interrupted(settings):
        assert '[1/3] Loading' in capsys.readouterr().err
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, 'Detector', interrupted)
    assert cli.main([]) == 0
    assert 'Stopped by Ctrl+C' in capsys.readouterr().err


def test_cli_continuously_displays_results_on_their_source_frames(monkeypatch,
                                                               capsys):
    """Consecutive results must refresh one window without old-box overlays."""
    from concurrent.futures import Future
    import json

    from yolo_pkg import cli
    from yolo_pkg.detector import Observation

    frames = [np.full((4, 4, 3), number, np.uint8) for number in range(1, 5)]
    device = FakeCapture(frames)
    keys = iter([-1, -1, -1, ord('q')])
    predictions, drawn, windows = [], [], []

    class FakeDetector:
        def __init__(self, settings):
            assert settings.interval_sec == 0.0

        def predict(self, frame):
            number = int(frame[0, 0, 0])
            predictions.append(number)
            return Observation(str(number), (), 4, 4, 1)

    class Worker:
        def __init__(self, max_workers):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def submit(self, function, *args):
            future = Future()
            future.set_result(function(*args))
            return future

    def draw(frame, observation):
        assert int(frame[0, 0, 0]) == int(observation.description)
        drawn.append(int(observation.description))
        return frame

    monkeypatch.setattr(cli, 'Detector', FakeDetector)
    monkeypatch.setattr(cli, 'ThreadPoolExecutor', Worker)
    monkeypatch.setattr(cli, 'draw_boxes', draw)
    monkeypatch.setattr(module.cv2, 'VideoCapture', lambda index: device)
    monkeypatch.setattr(module.cv2, 'imshow',
                        lambda name, image: windows.append(name))
    monkeypatch.setattr(module.cv2, 'waitKey', lambda delay: next(keys))
    monkeypatch.setattr(module.cv2, 'destroyAllWindows', lambda: None)
    assert cli.main(['--show']) == 0
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert predictions == drawn == [1, 2, 3]
    assert [record['description'] for record in records] == ['1', '2', '3']
    assert set(windows) == {'YOLOE realtime detection'}
    assert device.releases == 1


def test_cli_announces_camera_open_before_it_can_wait(monkeypatch, capsys):
    """A blocked camera open must be identifiable independently of model load."""
    from yolo_pkg import cli

    monkeypatch.setattr(cli, 'Detector', lambda settings: None)

    def interrupted(*args):
        assert '[2/3] Opening webcam 0' in capsys.readouterr().err
        raise KeyboardInterrupt

    monkeypatch.setattr(module, 'RecoveringCamera', interrupted)
    assert cli.main([]) == 0
    assert 'Stopped by Ctrl+C' in capsys.readouterr().err
