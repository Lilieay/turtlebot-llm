"""Test local YOLOE with an image or webcam without requiring ROS."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import time
from uuid import uuid4

from yolo_pkg.detector import Detector, draw_boxes, payload
from yolo_pkg.settings import FrameGate, Settings


def timestamp(seconds=None):
    """Return a ROS-compatible UTC Unix timestamp."""
    nanoseconds = time.time_ns() if seconds is None else int(seconds * 1e9)
    sec, nanosec = divmod(nanoseconds, 1_000_000_000)
    return {'sec': sec, 'nanosec': nanosec}


def parser():
    """Expose only options implemented by this standalone runner."""
    cli = argparse.ArgumentParser(description=__doc__)
    source = cli.add_mutually_exclusive_group()
    source.add_argument('--image', type=Path)
    source.add_argument('--camera-index', type=int, default=0)
    cli.add_argument('--model', default=Settings.model)
    cli.add_argument('--device', default='cpu')
    cli.add_argument('--labels', default='')
    cli.add_argument('--conf', type=float, default=0.35)
    cli.add_argument('--uncertain-below', type=float, default=0.55)
    cli.add_argument('--imgsz', type=int, default=640)
    cli.add_argument('--interval', type=float, default=Settings.interval_sec,
                     help='Rest after inference; 0 means continuous (default)')
    cli.add_argument('--camera-timeout', type=float, default=10.0,
                     help='Retry/reopen after failed reads for this many seconds')
    cli.add_argument('--output', type=Path, help='Write JSON lines')
    cli.add_argument('--annotated', type=Path, help='Image mode only')
    cli.add_argument('--show', action='store_true', help='Open preview window')
    cli.add_argument('--is-demo', action='store_true')
    cli.add_argument('--capture-time', type=float,
                     help='Image capture Unix time, if known; image mode only')
    return cli


def main(argv=None):
    """Write JSON locally; ROS publication is performed by yolo_node."""
    cli = parser()
    args = cli.parse_args(argv)
    if args.annotated and not args.image:
        cli.error('--annotated requires --image')
    if args.capture_time is not None and not args.image:
        cli.error('--capture-time requires --image')
    stream = None
    camera = None
    try:
        settings = Settings(
            model=args.model, device=args.device, confidence=args.conf,
            uncertain_below=args.uncertain_below, image_size=args.imgsz,
            interval_sec=args.interval, labels_file=args.labels,
        )
        print('[1/3] Loading local YOLOE model...', file=sys.stderr,
              flush=True)
        started = time.monotonic()
        detector = Detector(settings)
        print(f'Model ready ({time.monotonic() - started:.1f}s)',
              file=sys.stderr, flush=True)
        import cv2
        if args.output:
            stream = args.output.open('a', encoding='utf-8')

        def emit(observation, captured_at):
            record = payload(
                observation, f'obs-{uuid4().hex}', captured_at, timestamp(),
                'camera_optical_frame', settings.model, args.is_demo,
            )
            line = json.dumps(record, ensure_ascii=False, allow_nan=False)
            print(line, flush=True)
            if stream is not None:
                stream.write(line + '\n')
                stream.flush()

        if args.image:
            frame = cv2.imread(str(args.image))
            if frame is None:
                raise ValueError(f'Cannot read image: {args.image}')
            observation = detector.predict(frame)
            # A file's load/mtime is not a trustworthy capture timestamp.
            captured_at = (timestamp(args.capture_time)
                           if args.capture_time is not None else None)
            emit(observation, captured_at)
            if args.annotated:
                if not cv2.imwrite(str(args.annotated),
                                   draw_boxes(frame, observation)):
                    raise ValueError('Cannot write annotated image')
            return 0

        print(f'[2/3] Opening webcam {args.camera_index}... '
              'Allow camera access if macOS asks.',
              file=sys.stderr, flush=True)
        from yolo_pkg.camera import RecoveringCamera
        camera = RecoveringCamera(args.camera_index, args.camera_timeout)
        print('[3/3] Webcam opened; waiting for the first frame...',
              file=sys.stderr, flush=True)
        print('Local YOLOE: Ctrl+C or q/Esc to stop; no cloud API',
              file=sys.stderr, flush=True)
        gate = FrameGate(settings)
        pending = None
        first_frame = True
        preview_ready = False
        with ThreadPoolExecutor(max_workers=1) as worker:
            while True:
                frame = camera.read()
                captured_at, received_at = timestamp(), time.monotonic()
                if frame is not None and first_frame:
                    height, width = frame.shape[:2]
                    print(f'Camera streaming: {width}x{height}; '
                          'analyzing the first image...',
                          file=sys.stderr, flush=True)
                    first_frame = False
                if args.show and not preview_ready and frame is not None:
                    cv2.imshow('YOLOE realtime detection', frame)
                if pending is not None and pending[0].done():
                    future, source_frame, stamp, received = pending
                    pending = None
                    try:
                        observation = future.result()
                    finally:
                        fresh = gate.finish(time.monotonic(), received)
                    if fresh:
                        emit(observation, stamp)
                        if args.show:
                            # Show each result on its own source frame.
                            cv2.imshow('YOLOE realtime detection',
                                       draw_boxes(source_frame, observation))
                            preview_ready = True
                if args.show and cv2.waitKey(1) & 0xFF in (ord('q'), 27):
                    break
                if (frame is not None and pending is None
                        and gate.start(time.monotonic(), received_at)):
                    snapshot = frame.copy()
                    pending = (worker.submit(detector.predict, snapshot),
                               snapshot, captured_at, received_at)
                if frame is None:
                    time.sleep(0.05)
                elif not args.show:
                    time.sleep(0.001)
    except KeyboardInterrupt:
        print('Stopped by Ctrl+C', file=sys.stderr, flush=True)
        return 0
    except Exception as error:
        print(f'{type(error).__name__}: {error}', file=sys.stderr)
        return 1
    finally:
        if camera is not None:
            camera.release()
        if args.show and 'cv2' in locals():
            cv2.destroyAllWindows()
        if stream is not None:
            stream.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
