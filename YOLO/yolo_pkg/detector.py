"""Run prompted YOLOE locally; never call a cloud inference service."""

from collections import Counter
from dataclasses import asdict, dataclass
import math
import os
from pathlib import Path
import time

from yolo_pkg.settings import ROOT, load_labels


@dataclass(frozen=True)
class Detection:
    """Describe a box in normalized image coordinates, not map coordinates."""

    label: str
    label_th: str
    confidence: float
    bbox_xyxyn: tuple
    image_region: str
    uncertain: bool


@dataclass(frozen=True)
class Observation:
    """Keep text and structured detections from the same inference."""

    description: str
    detections: tuple
    width: int
    height: int
    inference_ms: float


def describe(detections):
    """Produce bounded Thai captions without navigation or safety claims."""
    if not detections:
        return 'ยังตรวจไม่พบวัตถุในรายการที่ตั้งไว้จากภาพนี้'
    counts = Counter((item.label_th, item.uncertain) for item in detections)
    phrases = []
    for (name, uncertain), count in counts.items():
        prefix = 'อาจเป็น' if uncertain else 'พบ'
        phrases.append(f'{prefix}{name} {count} รายการ')
    return 'ในภาพ: ' + '、'.join(phrases)


def parse_boxes(boxes, names, labels, threshold, uncertain_below):
    """Validate model outputs and attach image-relative positions."""
    detections = []
    for row in boxes:
        if len(row) != 6:
            raise ValueError('Expected normalized x1,y1,x2,y2,confidence,class')
        x1, y1, x2, y2, confidence, class_id = map(float, row)
        if not all(math.isfinite(v) for v in row):
            raise ValueError('Nonfinite detection output')
        if not 0 <= confidence <= 1 or class_id != int(class_id):
            raise ValueError('Invalid detection confidence or class')
        if confidence < threshold:
            continue
        label = names[int(class_id)]
        if label not in labels:
            raise ValueError('Model returned a class outside the prompt list')
        x1, y1, x2, y2 = [max(0.0, min(1.0, v))
                          for v in (x1, y1, x2, y2)]
        if x2 <= x1 or y2 <= y1:
            continue
        center = (x1 + x2) / 2
        region = 'left' if center < 1 / 3 else (
            'right' if center > 2 / 3 else 'center'
        )
        detections.append(Detection(
            label, labels[label], confidence, (x1, y1, x2, y2), region,
            confidence < uncertain_below,
        ))
    return tuple(sorted(detections, key=lambda item: (
        item.label, item.bbox_xyxyn[0], item.bbox_xyxyn[1]
    )))


def payload(observation, observation_id, captured_at, generated_at,
            frame_id, model, is_demo=False):
    """Serialize one observation; timestamps must be supplied by its source."""
    return {
        'schema_version': 1,
        'source': 'yolo_local',
        'model': model,
        'observation_id': observation_id,
        'header': {'stamp': captured_at, 'frame_id': frame_id},
        'generated_at': generated_at,
        'is_demo': is_demo,
        'description': observation.description,
        'image': {'width': observation.width, 'height': observation.height},
        'inference_ms': observation.inference_ms,
        'objects': [asdict(item) for item in observation.detections],
    }


class Detector:
    """Load prompts once and reuse the local model for successive frames."""

    def __init__(self, settings):
        """Keep downloaded weights and encoder caches inside YOLO/.cache."""
        self.settings = settings
        self.labels = load_labels(settings.labels_file)
        cache = ROOT / '.cache'
        cache.mkdir(parents=True, exist_ok=True)
        for name, directory in (
            ('YOLO_CONFIG_DIR', 'ultralytics'),
            ('MPLCONFIGDIR', 'matplotlib'),
            ('HF_HOME', 'huggingface'),
            ('TORCH_HOME', 'torch'),
        ):
            os.environ.setdefault(name, str(cache / directory))
        os.environ.setdefault('YOLO_AUTOINSTALL', 'false')
        from ultralytics import YOLOE, settings as ultra_settings
        weights = ROOT / 'weights'
        weights.mkdir(parents=True, exist_ok=True)
        ultra_settings.update({'sync': False, 'weights_dir': str(weights)})

        model_path = Path(settings.model).expanduser()
        if model_path.name == settings.model:
            model_path = ROOT / 'weights' / settings.model
            model_path.parent.mkdir(parents=True, exist_ok=True)
        if '-pf.' in model_path.name:
            raise ValueError('Use a text-prompt checkpoint, without -pf')
        self.model = YOLOE(str(model_path))
        self.model.to(settings.device)
        # The SDK otherwise downloads the encoder into the caller's cwd.
        from ultralytics.utils.downloads import attempt_download_asset
        variant = getattr(self.model.model, 'text_model', 'mobileclip:blt')
        encoder = ('mobileclip2_b.ts' if variant.startswith('mobileclip2:')
                   else 'mobileclip_blt.ts')
        attempt_download_asset(str(weights / encoder))
        self.model.set_classes(list(self.labels))

    def predict(self, frame):
        """Infer one uint8 BGR image and return only validated detections."""
        if (frame is None or frame.ndim != 3 or frame.shape[2] != 3
                or frame.dtype.name != 'uint8' or not frame.size):
            raise ValueError('Expected a nonempty uint8 BGR image')
        started = time.monotonic()
        result = self.model.predict(
            source=frame, device=self.settings.device,
            imgsz=self.settings.image_size, conf=self.settings.confidence,
            max_det=self.settings.max_detections,
            verbose=False, save=False,
        )[0]
        boxes = result.boxes
        if boxes is None:
            raise ValueError('Detector returned no box output')
        rows = [list(coords) + [score, class_id]
                for coords, score, class_id in zip(
                    boxes.xyxyn.cpu().tolist(), boxes.conf.cpu().tolist(),
                    boxes.cls.cpu().tolist())]
        detections = parse_boxes(
            rows, result.names, self.labels, self.settings.confidence,
            self.settings.uncertain_below,
        )
        height, width = frame.shape[:2]
        return Observation(
            describe(detections), detections, width, height,
            round((time.monotonic() - started) * 1000, 2),
        )


def draw_boxes(frame, observation):
    """Draw English labels; OpenCV's built-in font cannot render Thai."""
    import cv2
    canvas = frame.copy()
    for item in observation.detections:
        x1, y1, x2, y2 = item.bbox_xyxyn
        first = (int(x1 * observation.width), int(y1 * observation.height))
        last = (int(x2 * observation.width), int(y2 * observation.height))
        cv2.rectangle(canvas, first, last, (0, 220, 255), 2)
        cv2.putText(
            canvas, f'{item.label} {item.confidence:.2f}',
            (first[0], max(15, first[1] - 5)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 220, 255), 1,
        )
    return canvas
