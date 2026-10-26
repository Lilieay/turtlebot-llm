"""Preview a local webcam and describe images with Qwen Cloud without ROS."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import math
from pathlib import Path
import sys
import time

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vlm_pkg.cloud import CloudError, describe_frame  # noqa: E402
from vlm_pkg.config import load_api_key  # noqa: E402


def main():
    """Preview the camera while one cloud request runs in the background."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--camera-index', type=int, default=0)
    parser.add_argument('--interval', type=float, default=5.0)
    parser.add_argument('--model', default='qwen/qwen3.8-27b')
    parser.add_argument(
        '--env-file', default=str(Path(__file__).resolve().parents[1] / '.env')
    )
    args = parser.parse_args()
    if not math.isfinite(args.interval) or args.interval < 1:
        parser.error('--interval must be finite and at least 1 second')
    try:
        api_key = load_api_key(args.env_file)
    except ValueError:
        print('กรุณาตั้ง GROQ_API_KEY ใน src/vlm_pkg/.env ให้ถูกต้อง')
        return 1
    camera = cv2.VideoCapture(args.camera_index)
    worker = ThreadPoolExecutor(max_workers=1)
    pending = None
    next_request = 0.0
    captured_at = 0.0
    exit_code = 0
    try:
        if not camera.isOpened():
            print('เปิดกล้องไม่ได้: ตรวจหมายเลขกล้องและสิทธิ์กล้อง')
            return 1
        print('ส่งภาพให้ Qwen Cloud; กด q / Esc / Ctrl+C เพื่อหยุด')
        while True:
            ok, frame = camera.read()
            if not ok or frame is None:
                print('อ่านภาพจากกล้องไม่ได้')
                exit_code = 1
                break
            cv2.imshow('Qwen Cloud Webcam', frame)
            if cv2.waitKey(1) & 0xFF in (ord('q'), 27):
                break
            if pending is not None and pending.done():
                try:
                    description = pending.result()
                    if time.monotonic() - captured_at <= 30:
                        print(description)
                    else:
                        print('ข้ามคำบรรยายจากภาพที่เกินอายุ 30 วินาที')
                    next_request = time.monotonic() + args.interval
                except Exception as error:
                    if isinstance(error, CloudError) and error.permanent:
                        print(f'{error}: ตรวจคีย์หรือโมเดลแล้วเปิดใหม่')
                        exit_code = 1
                        break
                    delay = (
                        error.retry_after
                        if isinstance(error, CloudError)
                        else 60
                    )
                    safe_error = (
                        str(error)
                        if isinstance(error, CloudError)
                        else type(error).__name__
                    )
                    print(f'Cloud: {safe_error}; รอ {delay:.0f} วินาที')
                    next_request = time.monotonic() + delay
                pending = None
            if pending is None and time.monotonic() >= next_request:
                captured_at = time.monotonic()
                pending = worker.submit(
                    describe_frame, frame.copy(), api_key, args.model
                )
    except KeyboardInterrupt:
        pass
    finally:
        camera.release()
        cv2.destroyAllWindows()
        if pending is not None and not pending.done():
            print('กำลังปิด รอคำขอ Cloud ที่ค้างอยู่จบก่อน...')
        worker.shutdown(wait=True, cancel_futures=True)
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
