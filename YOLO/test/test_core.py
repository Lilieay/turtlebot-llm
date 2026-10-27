"""Exercise timing, uncertainty, geometry, and the Bridge JSON contract."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from yolo_pkg.detector import (
    Detector, describe, Observation, parse_boxes, payload,
)
from yolo_pkg.settings import FrameGate, load_labels, Settings


LABELS = {'person': 'คน', 'cardboard box': 'กล่องกระดาษ'}
NAMES = {0: 'person', 1: 'cardboard box'}


@pytest.mark.parametrize('kwargs', [
    {'interval_sec': -0.1}, {'interval_sec': float('nan')},
    {'interval_sec': float('inf')}, {'confidence': -0.1},
    {'confidence': 1.1}, {'confidence': float('nan')},
    {'uncertain_below': 0.1}, {'image_size': 0}, {'image_size': 63},
    {'max_frame_age_sec': 0}, {'max_detections': 0}, {'model': ''},
])
def test_invalid_settings(kwargs):
    """Bad parameters must fail before any expensive model loading."""
    with pytest.raises(ValueError):
        Settings(**kwargs)


def test_five_second_rest_and_staleness():
    """Long inference must not cause overlap, queueing, or immediate retries."""
    gate = FrameGate(Settings(interval_sec=5.0))
    assert gate.start(100, 100)
    assert not gate.start(101, 101)
    assert gate.finish(110, 100)
    assert not gate.start(114.99, 114.99)
    assert gate.start(115, 115)
    assert not gate.finish(146, 115)
    assert not gate.start(151, 115)  # New arrival needed after camera stops.
    assert not gate.start(151, 152)  # Invalid future receipt timestamp.
    assert gate.start(151, 151)


def test_default_continuous_mode_uses_no_rest_or_overlap():
    """Start the next fresh frame as soon as the previous inference finishes."""
    settings = Settings()
    assert settings.interval_sec == 0.0
    gate = FrameGate(settings)
    assert gate.start(100, 100)
    assert not gate.start(100.01, 100.01)
    assert gate.finish(100.05, 100)
    assert gate.start(100.05, 100.04)
    assert not gate.start(100.06, 100.06)


def test_fractional_rest_can_limit_local_inference():
    """Allow short user-selected rests without forcing a full second."""
    gate = FrameGate(Settings(interval_sec=0.1))
    assert gate.start(100, 100)
    assert gate.finish(100.05, 100)
    assert not gate.start(100.1, 100.1)
    assert gate.start(100.16, 100.16)


def test_boxes_uncertainty_and_image_regions():
    """Only above-threshold labels become image-relative detections."""
    detections = parse_boxes([
        [-0.1, 0.1, 0.2, 0.9, 0.8, 0],
        [0.4, 0.1, 0.6, 0.5, 0.4, 1],
        [0.8, 0.1, 1.1, 0.5, 0.9, 0],
        [0.3, 0.1, 0.4, 0.5, 0.2, 0],
    ], NAMES, LABELS, 0.35, 0.55)
    assert len(detections) == 3
    assert {item.image_region for item in detections} == {
        'left', 'center', 'right',
    }
    box = next(item for item in detections if item.label == 'cardboard box')
    assert box.uncertain
    assert 'อาจเป็นกล่องกระดาษ' in describe(detections)
    assert 'พบคน 2 รายการ' in describe(detections)
    assert all(0 <= v <= 1 for item in detections for v in item.bbox_xyxyn)


@pytest.mark.parametrize('row', [
    [0, 0, 1, 1, float('nan'), 0],
    [0, 0, 1, 1, 0.8, 0.5],
    [0, 0, 1, 1, 1.1, 0],
    [0, 0, 1],
])
def test_invalid_model_output(row):
    """Do not publish corrupt coordinates or fabricated confidence."""
    with pytest.raises(ValueError):
        parse_boxes([row], NAMES, LABELS, 0.35, 0.55)


def test_empty_detection_is_not_clear_path():
    """No detections must not claim that no obstacle exists."""
    text = describe(())
    assert 'รายการที่ตั้งไว้' in text
    assert 'ปลอดภัย' not in text
    assert 'ทางโล่ง' not in text


def test_payload_round_trip():
    """Keep source time, result time, demo flag and observation IDs distinct."""
    detections = parse_boxes([[0, 0, 0.2, 0.9, 0.8, 0]],
                             NAMES, LABELS, 0.35, 0.55)
    observation = Observation(describe(detections), detections, 640, 480, 12.3)
    capture = {'sec': 123, 'nanosec': 456}
    created = {'sec': 129, 'nanosec': 789}
    result = payload(observation, 'obs-test', capture, created,
                     'camera_optical_frame', 'model.pt', True)
    decoded = json.loads(json.dumps(result, ensure_ascii=False,
                                    allow_nan=False))
    assert decoded['header']['stamp'] == capture
    assert decoded['generated_at'] == created
    assert decoded['observation_id'] == 'obs-test'
    assert decoded['is_demo'] is True
    assert decoded['objects'][0]['bbox_xyxyn'] == [0, 0, 0.2, 0.9]
    assert decoded['objects'][0]['confidence'] == 0.8


@pytest.mark.parametrize('value', [[], {}, {'person': ''}, {'person': 3}])
def test_label_file_validation(tmp_path, value):
    """Reject incomplete mappings instead of publishing mislabeled classes."""
    path = tmp_path / 'labels.json'
    path.write_text(json.dumps(value), encoding='utf-8')
    with pytest.raises(ValueError):
        load_labels(path)


def test_custom_label_file(tmp_path):
    """Allow teams to change the vocabulary without changing Python code."""
    path = tmp_path / 'labels.json'
    path.write_text(json.dumps(LABELS), encoding='utf-8')
    assert load_labels(path) == LABELS


def test_detector_adapter_preserves_frame_and_local_arguments():
    """Verify conversion from SDK tensors using a fake local predictor."""
    class Tensor:
        def __init__(self, value):
            self.value = value

        def cpu(self):
            return self

        def tolist(self):
            return self.value

    calls = []

    class Model:
        def predict(self, **kwargs):
            calls.append(kwargs)
            return [SimpleNamespace(
                boxes=SimpleNamespace(
                    xyxyn=Tensor([[0.1, 0.2, 0.3, 0.9]]),
                    conf=Tensor([0.8]), cls=Tensor([0.0]),
                ), names=NAMES,
            )]

    detector = Detector.__new__(Detector)
    detector.settings, detector.labels, detector.model = Settings(), LABELS, Model()
    frame = np.zeros((480, 640, 3), np.uint8)
    observation = detector.predict(frame)
    assert calls[0]['source'] is frame
    assert calls[0]['device'] == 'cpu'
    assert calls[0]['save'] is False
    assert observation.width == 640 and observation.height == 480
    assert observation.detections[0].label == 'person'
    with pytest.raises(ValueError):
        detector.predict(np.zeros((10, 10), np.uint8))
