#!/usr/bin/env python3
"""Cross-platform launcher for the turtlebot-llm WebSocket hub and nodes."""

import argparse
import os
import signal
import socket
import subprocess
import sys
import time

VALID_COMPONENTS = ('hub', 'intent', 'subtitle', 'mock_robot', 'vlm')


def _wait_for_port(host: str, port: int, timeout_sec: float = 5.0) -> None:
    connect_host = '127.0.0.1' if host in ('0.0.0.0', '::', '') else host
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((connect_host, port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f'WebSocket hub did not listen on {connect_host}:{port}')


def _terminate_processes(processes: list[subprocess.Popen]) -> None:
    for proc in reversed(processes):
        if proc.poll() is None:
            proc.terminate()
    deadline = time.monotonic() + 3.0
    for proc in reversed(processes):
        if proc.poll() is None:
            remaining = max(0.0, deadline - time.monotonic())
            try:
                proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                proc.kill()


def parse_args(args=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--ws-url',
        default=None,
        help='WebSocket hub URL (default: ws://127.0.0.1:<port> when hub starts, else TB3_WS_URL)',
    )
    parser.add_argument('--host', default='0.0.0.0', help='Hub bind host')
    parser.add_argument('--port', type=int, default=8765, help='Hub bind port')
    parser.add_argument(
        '--components',
        default='hub,intent,subtitle',
        help='Comma-separated components from: hub,intent,subtitle,mock_robot,vlm',
    )
    parser.add_argument(
        '--subtitle-mode',
        choices=('standard', 'friendly'),
        default='standard',
    )
    parser.add_argument('--clock-skew-sec', type=float, default=0.6)
    return parser.parse_args(args)


def main(args=None) -> int:
    parsed = parse_args(args)
    components = [item.strip() for item in parsed.components.split(',') if item.strip()]
    unknown = [item for item in components if item not in VALID_COMPONENTS]
    if not components or unknown:
        print(f'Unknown or empty components: {unknown or components}', file=sys.stderr)
        return 2

    if parsed.ws_url is not None:
        ws_url = parsed.ws_url
    elif 'hub' in components:
        ws_url = f'ws://127.0.0.1:{parsed.port}'
    else:
        ws_url = os.environ.get('TB3_WS_URL', f'ws://127.0.0.1:{parsed.port}')

    processes: list[subprocess.Popen] = []

    def _stop_handler(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, _stop_handler)
    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, _stop_handler)

    try:
        if 'hub' in components:
            hub_cmd = [
                sys.executable, '-m', 'ai_interfaces.ws_hub',
                '--host', parsed.host,
                '--port', str(parsed.port),
            ]
            processes.append(subprocess.Popen(hub_cmd))
            _wait_for_port(parsed.host, parsed.port)

        node_commands = {
            'mock_robot': [
                sys.executable, '-m', 'agent_pkg.testing.mock_robot',
                '--ws-url', ws_url,
            ],
            'intent': [
                sys.executable, '-m', 'agent_pkg.intent_node',
                '--ws-url', ws_url,
                '--clock-skew-sec', str(parsed.clock_skew_sec),
            ],
            'subtitle': [
                sys.executable, '-m', 'agent_pkg.subtitle_node',
                '--ws-url', ws_url,
                '--subtitle-mode', parsed.subtitle_mode,
            ],
            'vlm': [
                sys.executable, '-m', 'vlm_pkg.vlm__node',
                '--ws-url', ws_url,
            ],
        }
        for name in components:
            if name == 'hub':
                continue
            processes.append(subprocess.Popen(node_commands[name]))

        while True:
            for proc in processes:
                code = proc.poll()
                if code is not None:
                    return code
            time.sleep(0.2)
    except KeyboardInterrupt:
        return 0
    finally:
        _terminate_processes(processes)


if __name__ == '__main__':
    raise SystemExit(main())
