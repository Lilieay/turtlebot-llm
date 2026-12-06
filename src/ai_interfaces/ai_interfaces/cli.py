"""Cross-platform CLI utilities replacing ros2 topic, param, and service commands."""

import argparse
import json
import os
import sys
import time
from typing import Any

from ai_interfaces.ws_hub import WsHubServer
from ai_interfaces.ws_node import SingleThreadedWsExecutor, WsContext, WsNode


class _RawMessage:
    """Pass-through message adapter for printing untyped JSON topics."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> '_RawMessage':
        return cls(data)


def _coerce_value(raw: str) -> Any:
    low = raw.lower()
    if low == 'true':
        return True
    if low == 'false':
        return False
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def _connect_node(ws_url: str, name: str) -> tuple[WsContext, WsNode]:
    ctx = WsContext(ws_url=ws_url)
    ctx.init()
    node = WsNode(name, context=ctx)
    return ctx, node


def _cmd_echo(args: argparse.Namespace) -> int:
    ctx, node = _connect_node(args.ws_url, 'tb3_ws_echo')
    executor = SingleThreadedWsExecutor(context=ctx)
    executor.add_node(node)
    received = 0

    def _on_msg(msg: _RawMessage) -> None:
        nonlocal received
        received += 1
        print(json.dumps(msg.payload, ensure_ascii=False, indent=2), flush=True)

    node.create_subscription(_RawMessage, args.topic, _on_msg, 10)
    try:
        while args.max_count <= 0 or received < args.max_count:
            executor.spin_once(timeout_sec=0.05)
    except KeyboardInterrupt:
        pass
    finally:
        executor.shutdown()
        node.destroy_node()
        ctx.shutdown()
    return 0


def _cmd_param(args: argparse.Namespace) -> int:
    target = '/' + args.node.lstrip('/')
    service = f'{target}/get_parameters' if args.param_action == 'get' else f'{target}/set_parameters'
    ctx, node = _connect_node(args.ws_url, 'tb3_ws_param')
    try:
        deadline = time.monotonic() + args.timeout
        while not node._is_service_ready(service) and time.monotonic() < deadline:
            time.sleep(0.02)
        if not node._is_service_ready(service):
            print(f'Service unavailable: {service}', file=sys.stderr)
            return 2
        if args.param_action == 'get':
            req = {'names': [args.name]} if args.name else {'names': []}
            fut = node._call_service(service, req, None)
            result = fut.result(timeout=args.timeout)
            values = result.get('values', {})
            if args.name:
                if args.name not in values:
                    print(f'Parameter not found: {args.name}', file=sys.stderr)
                    return 1
                print(json.dumps(values[args.name], ensure_ascii=False))
            else:
                print(json.dumps(values, ensure_ascii=False, indent=2))
            return 0
        req = {'parameters': [{'name': args.name, 'value': _coerce_value(args.value)}]}
        fut = node._call_service(service, req, None)
        result = fut.result(timeout=args.timeout)
        print(json.dumps(result, ensure_ascii=False))
        results = result.get('results', [])
        return 0 if results and all(item.get('successful') for item in results) else 1
    finally:
        node.destroy_node()
        ctx.shutdown()


def _cmd_call(args: argparse.Namespace) -> int:
    ctx, node = _connect_node(args.ws_url, 'tb3_ws_call')
    try:
        deadline = time.monotonic() + args.timeout
        while not node._is_service_ready(args.service) and time.monotonic() < deadline:
            time.sleep(0.02)
        if not node._is_service_ready(args.service):
            print(f'Service unavailable: {args.service}', file=sys.stderr)
            return 2
        req = json.loads(args.request) if args.request else {}
        fut = node._call_service(args.service, req, None)
        result = fut.result(timeout=args.timeout)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    finally:
        node.destroy_node()
        ctx.shutdown()


def build_parser() -> argparse.ArgumentParser:
    default_url = os.environ.get('TB3_WS_URL', 'ws://127.0.0.1:8765')
    parser = argparse.ArgumentParser(prog='tb3-ws', description='WebSocket CLI for turtlebot-llm')
    sub = parser.add_subparsers(dest='command', required=True)

    hub_p = sub.add_parser('hub', help='Run standalone WebSocket hub')
    hub_p.add_argument('--host', default='0.0.0.0')
    hub_p.add_argument('--port', type=int, default=8765)

    echo_p = sub.add_parser('echo', help='Echo JSON frames on a topic')
    echo_p.add_argument('topic')
    echo_p.add_argument('--ws-url', default=default_url)
    echo_p.add_argument('--max-count', type=int, default=0)

    param_p = sub.add_parser('param', help='Get or set a node parameter')
    param_sub = param_p.add_subparsers(dest='param_action', required=True)

    get_p = param_sub.add_parser('get')
    get_p.add_argument('node')
    get_p.add_argument('name', nargs='?')
    get_p.add_argument('--ws-url', default=default_url)
    get_p.add_argument('--timeout', type=float, default=5.0)

    set_p = param_sub.add_parser('set')
    set_p.add_argument('node')
    set_p.add_argument('name')
    set_p.add_argument('value')
    set_p.add_argument('--ws-url', default=default_url)
    set_p.add_argument('--timeout', type=float, default=5.0)

    call_p = sub.add_parser('call', help='Call a WebSocket RPC service')
    call_p.add_argument('service')
    call_p.add_argument('--request', default='{}')
    call_p.add_argument('--ws-url', default=default_url)
    call_p.add_argument('--timeout', type=float, default=5.0)

    return parser


def main(args=None) -> int:
    parsed = build_parser().parse_args(args)
    if parsed.command == 'hub':
        return WsHubServer_main(parsed)
    if parsed.command == 'echo':
        return _cmd_echo(parsed)
    if parsed.command == 'param':
        return _cmd_param(parsed)
    if parsed.command == 'call':
        return _cmd_call(parsed)
    return 1


def WsHubServer_main(parsed: argparse.Namespace) -> int:
    import asyncio
    hub = WsHubServer(host=parsed.host, port=parsed.port)
    print(f'WebSocket hub listening on ws://{parsed.host}:{parsed.port}', flush=True)
    try:
        asyncio.run(hub.serve_forever())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
