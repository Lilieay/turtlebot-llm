"""Validated detector settings shared by the CLI and ROS node."""

from dataclasses import dataclass
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = 'yoloe-26n-seg.pt'
DEFAULT_LABELS = (
    ('person', 'คน'),
    ('cardboard box', 'กล่องกระดาษ'),
    ('traffic cone', 'กรวยจราจร'),
    ('chair', 'เก้าอี้'),
    ('bottle', 'ขวด'),
    ('backpack', 'กระเป๋าเป้'),
    ('suitcase', 'กระเป๋าเดินทาง'),
)


def load_labels(path=''):
    """Read an English prompt to Thai display-name mapping."""
    if not path:
        return dict(DEFAULT_LABELS)
    with Path(path).expanduser().open(encoding='utf-8') as stream:
        labels = json.load(stream)
    if not isinstance(labels, dict) or not labels:
        raise ValueError('Labels must be a nonempty JSON object')
    for prompt, name in labels.items():
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError('Every label needs an English prompt')
        if not isinstance(name, str) or not name.strip():
            raise ValueError('Every label needs a Thai display name')
    return labels


@dataclass(frozen=True)
class Settings:
    """Use continuous local inference unless a rest is explicitly requested."""

    model: str = DEFAULT_MODEL
    device: str = 'cpu'
    confidence: float = 0.35
    uncertain_below: float = 0.55
    image_size: int = 640
    interval_sec: float = 0.0
    max_frame_age_sec: float = 30.0
    max_detections: int = 30
    labels_file: str = ''

    def __post_init__(self):
        """Reject invalid settings before opening a camera or a model."""
        if not self.model.strip() or not self.device.strip():
            raise ValueError('model and device must not be empty')
        for value in (self.confidence, self.uncertain_below):
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError('Confidence thresholds must be in [0, 1]')
        if self.uncertain_below < self.confidence:
            raise ValueError('uncertain_below must be >= confidence')
        if not math.isfinite(self.interval_sec) or self.interval_sec < 0:
            raise ValueError('interval_sec must be finite and nonnegative')
        if (not math.isfinite(self.max_frame_age_sec)
                or self.max_frame_age_sec <= 0):
            raise ValueError('max_frame_age_sec must be positive and finite')
        if self.image_size < 32 or self.image_size % 32:
            raise ValueError('image_size must be a positive multiple of 32')
        if self.max_detections < 1:
            raise ValueError('max_detections must be positive')


class FrameGate:
    """Consume each frame once, with a rest after inference completes."""

    def __init__(self, settings):
        """Start ready for the first fresh frame."""
        self.interval = settings.interval_sec
        self.max_age = settings.max_frame_age_sec
        self.next_at = 0.0
        self.busy = False

    def start(self, now, received_at):
        """Accept a fresh frame only when the previous job has finished."""
        age = now - received_at
        if self.busy or now < self.next_at or not 0 <= age <= self.max_age:
            return False
        self.busy = True
        return True

    def finish(self, now, received_at):
        """Set the next start time and report whether a result is fresh."""
        self.busy = False
        self.next_at = now + self.interval
        return 0 <= now - received_at <= self.max_age
