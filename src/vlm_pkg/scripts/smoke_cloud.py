"""Call the actual cloud once with a synthetic image, without ROS."""

import argparse
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vlm_pkg.cloud import describe_frame  # noqa: E402
from vlm_pkg.config import load_api_key  # noqa: E402


def main():
    """Load dotenv and avoid printing keys or raw HTTP responses."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', default='')
    parser.add_argument('--model', default='qwen/qwen3.8-27b')
    args = parser.parse_args()
    frame = np.full((400, 640, 3), 255, dtype=np.uint8)
    cv2.rectangle(frame, (80, 100), (250, 300), (0, 0, 255), -1)
    cv2.circle(frame, (450, 200), 90, (255, 0, 0), -1)
    try:
        text = describe_frame(frame, load_api_key(args.env_file), args.model)
    except Exception as error:
        print(f'Cloud smoke test FAILED ({type(error).__name__})')
        # Only CloudError contains a deliberately credential-free message.
        from vlm_pkg.cloud import CloudError

        if isinstance(error, CloudError):
            print(str(error))
        return 1
    print('Cloud smoke test PASSED (synthetic image only)')
    print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
