#!/usr/bin/env python3
"""Read-only LLM-to-Robot WebSocket probe: measure discovery and warm RPC RTT."""

import argparse
import json
import math
import os
from pathlib import Path
import statistics
import time

from ai_interfaces import ws_node
from ai_interfaces.srv import Trigger
from ai_interfaces.ws_node import WsNode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--ws-url',
        default=os.environ.get('TB3_WS_URL', 'ws://127.0.0.1:8765'),
    )
    parser.add_argument('--samples', type=int, default=10)
    parser.add_argument('--timeout', type=float, default=5.0)
    parser.add_argument('--warmup-sec', type=float, default=2.0)
    parser.add_argument('--startup-attempts', type=int, default=3)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not 1 <= args.samples <= 50:
        parser.error('--samples must be 1..50')
    if not 1 <= args.startup_attempts <= 5:
        parser.error('--startup-attempts must be 1..5')
    if not math.isfinite(args.timeout) or not 0 < args.timeout <= 30:
        parser.error('--timeout must be >0 and <=30')
    if not math.isfinite(args.warmup_sec) or not 0 <= args.warmup_sec <= 10:
        parser.error('--warmup-sec must be 0..10')

    ctx = ws_node.init(args=['--ws-url', args.ws_url])
    node = WsNode('read_only_robot_link_probe', context=ctx)
    client = node.create_client(Trigger, '/robot/navigation_outcome')
    report = dict(
        status='STARTING',
        ws_url=args.ws_url,
        samples_requested=args.samples,
        response_timeout_sec=args.timeout,
        warmup_sec=args.warmup_sec,
        startup_attempts=[],
        samples=[],
        no_goal_or_velocity_commands=True,
    )

    def emit():
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
        if args.output:
            args.output.expanduser().write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                encoding='utf-8',
            )

    def call():
        before = node.get_clock().now().nanoseconds
        sent = time.monotonic()
        future = client.call_async(Trigger.Request())
        ws_node.spin_until_future_complete(node, future, timeout_sec=args.timeout)
        after = node.get_clock().now().nanoseconds
        elapsed = (time.monotonic() - sent) * 1000
        if not future.done():
            client.remove_pending_request(future)
            future.cancel()
            return dict(status='TIMEOUT', waited_ms=round(elapsed, 3))
        response = future.result()
        if response is None:
            raise RuntimeError('Service returned no response')
        try:
            snapshot = json.loads(response.message)
            remote = snapshot['stamp_ns']
        except (ValueError, KeyError, TypeError) as exc:
            raise RuntimeError(
                'Robot service replied with an unexpected schema; check Bridge version',
            ) from exc
        if type(remote) is not int or remote <= 0:
            raise RuntimeError('Robot service returned an invalid clock stamp')
        return dict(
            status='OK',
            rtt_ms=round(elapsed, 3),
            offset_low_ms=(remote - after) / 1e6,
            offset_high_ms=(remote - before) / 1e6,
        )

    try:
        start = time.monotonic()
        if not client.wait_for_service(timeout_sec=min(args.timeout, 10.0)):
            report.update(
                status='SERVICE_NOT_FOUND',
                error='Check WebSocket hub, Robot Bridge, and TB3_WS_URL',
            )
            emit()
            return 2
        report['discovery_s'] = round(time.monotonic() - start, 3)
        end = time.monotonic() + args.warmup_sec
        while time.monotonic() < end:
            ws_node.spin_once(node, timeout_sec=min(0.1, max(0.0, end - time.monotonic())))
        for _ in range(args.startup_attempts):
            row = call()
            report['startup_attempts'].append(row)
            if row['status'] == 'OK':
                break
        else:
            report.update(
                status='RPC_UNREACHABLE',
                error='Service discovered but no response after warm-up and bounded attempts',
            )
            emit()
            return 2
        for index in range(args.samples):
            row = call()
            row['sample'] = index + 1
            report['samples'].append(row)
            if row['status'] != 'OK':
                report.update(
                    status='MEASUREMENT_TIMEOUT',
                    error='Warm RPC response was lost/late; this is not a clean latency result',
                )
                emit()
                return 2
        rows = report['samples']
        best = min(rows, key=lambda row: row['rtt_ms'])
        report.update(
            status='OK',
            samples_completed=len(rows),
            rtt_median_ms=statistics.median(row['rtt_ms'] for row in rows),
            rtt_max_ms=max(row['rtt_ms'] for row in rows),
            best_clock_offset_bounds_ms=[best['offset_low_ms'], best['offset_high_ms']],
            navigation_state_publishers=node.count_publishers('/robot/navigation_state'),
            note='Positive clock offset means Robot ahead. Startup timeouts are reported separately.',
        )
        emit()
        return 0
    except Exception as exc:
        report.update(status='ERROR', error=f'{type(exc).__name__}: {exc}')
        emit()
        return 2
    finally:
        node.destroy_node()
        ws_node.try_shutdown(context=ctx)


if __name__ == '__main__':
    raise SystemExit(main())
