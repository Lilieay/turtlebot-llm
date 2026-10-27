"""Recover from temporary webcam read failures without inventing frames."""

import math
import sys
import time

import cv2


class RecoveringCamera:
    """Retry briefly and reopen the same device before giving up."""

    def __init__(self, index, timeout=10.0):
        """Open a camera; bound consecutive read failures by elapsed time."""
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError('Camera timeout must be positive and finite')
        self.index = index
        self.timeout = timeout
        self._unavailable_since = None
        self._reopened_at = time.monotonic()
        self._camera = cv2.VideoCapture(index)
        if not self._camera.isOpened():
            self.release()
            raise RuntimeError('Cannot open webcam; check permissions/index')

    def read(self):
        """Return only fresh frames; None means the caller should retry."""
        ok, frame = (self._camera.read() if self._camera.isOpened()
                     else (False, None))
        now = time.monotonic()
        if ok and frame is not None and frame.size:
            if self._unavailable_since is not None:
                print('Webcam recovered', file=sys.stderr)
            self._unavailable_since = None
            return frame
        if self._unavailable_since is None:
            self._unavailable_since = now
            self._reopened_at = now
            print(f'Webcam frame unavailable; retrying for up to '
                  f'{self.timeout:g}s...', file=sys.stderr)
        if now - self._unavailable_since >= self.timeout:
            raise RuntimeError(
                f'Webcam unavailable for {self.timeout:g}s; '
                'close other camera apps and check the camera connection/index'
            )
        if now - self._reopened_at >= 2.0:
            self._camera.release()
            self._camera = cv2.VideoCapture(self.index)
            self._reopened_at = now
            print('Reopening webcam...', file=sys.stderr)
        return None

    def release(self):
        """Release the active camera on exit."""
        self._camera.release()
