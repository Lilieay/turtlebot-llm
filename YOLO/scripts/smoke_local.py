"""Check cached CPU inference while blocking Python TCP connections."""

import importlib.util
import json
from pathlib import Path
import socket
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yolo_pkg.detector import Detector  # noqa: E402
from yolo_pkg.settings import Settings  # noqa: E402


def main():
    """Run after one online prediction has downloaded the model and encoder."""
    attempts = []
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def blocked(connection, address):
        attempts.append(str(address))
        raise RuntimeError('Offline smoke test blocks TCP connections')

    socket.socket.connect = blocked
    socket.socket.connect_ex = blocked
    try:
        detector = Detector(Settings())
        import cv2
        import numpy as np
        assets = (Path(importlib.util.find_spec('ultralytics').origin).parent
                  / 'assets')
        image = cv2.imread(str(assets / 'bus.jpg'))
        timings = []
        for _ in range(6):
            result = detector.predict(image)
            timings.append(result.inference_ms)
        people = sum(item.label == 'person' for item in result.detections)
        blank = detector.predict(np.zeros((480, 640, 3), np.uint8))
        if people < 1 or blank.detections or attempts:
            raise RuntimeError('Local inference smoke test failed')
        print(json.dumps({
            'tcp_connect_attempts': attempts,
            'people_detected': people,
            'blank_detections': len(blank.detections),
            'median_inference_ms': statistics.median(timings),
            'range_inference_ms': [min(timings), max(timings)],
            'samples': len(timings),
        }))
    finally:
        socket.socket.connect = original_connect
        socket.socket.connect_ex = original_connect_ex
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
