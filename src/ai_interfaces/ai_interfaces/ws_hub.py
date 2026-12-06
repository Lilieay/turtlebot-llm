"""Lightweight WebSocket pub/sub, RPC, and action broker for turtlebot-llm."""

import argparse
import asyncio
import json
import threading
from typing import Any
from uuid import uuid4

import websockets
from websockets.asyncio.server import ServerConnection, serve

from ai_interfaces.action import GoalStatus


class WsHubServer:
    """Route WebSocket topics, RPC services, and actions between nodes."""

    def __init__(self, host: str = '127.0.0.1', port: int = 8765) -> None:
        self.host = host
        self.port = port
        self._clients: dict[str, ServerConnection] = {}
        self._client_info: dict[str, dict[str, Any]] = {}
        self._retained: dict[str, dict[str, Any]] = {}
        self._services: dict[str, str] = {}
        self._actions: dict[str, str] = {}
        self._pending_calls: dict[str, tuple[str, str]] = {}
        self._active_goals: dict[str, tuple[str, str, str, bool]] = {}
        self._server = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop_event: asyncio.Event | None = None
        self.bound_port: int | None = None

    def _topic_counts(self, topic: str) -> tuple[int, int]:
        publishers = sum(
            1 for info in self._client_info.values()
            for t, _ in info['pubs'].values()
            if t == topic
        )
        subscribers = sum(
            1 for info in self._client_info.values()
            for t in info['subs'].values()
            if t == topic
        )
        return publishers, subscribers

    async def _send_json(self, client_id: str, payload: dict[str, Any]) -> None:
        ws = self._clients.get(client_id)
        if ws is None:
            return
        try:
            await ws.send(json.dumps(payload, ensure_ascii=False, separators=(',', ':')))
        except Exception:
            pass

    async def _broadcast(self, payload: dict[str, Any]) -> None:
        if not self._clients:
            return
        raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
        await asyncio.gather(
            *(self._safe_send_raw(ws, raw) for ws in list(self._clients.values())),
            return_exceptions=True,
        )

    @staticmethod
    async def _safe_send_raw(ws: ServerConnection, raw: str) -> None:
        try:
            await ws.send(raw)
        except Exception:
            pass

    async def _broadcast_topic_meta(self, topic: str) -> None:
        publishers, subscribers = self._topic_counts(topic)
        await self._broadcast({
            'op': 'topic_meta',
            'topic': topic,
            'publishers': publishers,
            'subscribers': subscribers,
        })

    async def _broadcast_service_meta(self, service: str) -> None:
        await self._broadcast({
            'op': 'service_meta',
            'service': service,
            'ready': service in self._services,
        })

    async def _broadcast_action_meta(self, action: str) -> None:
        await self._broadcast({
            'op': 'action_meta',
            'action': action,
            'ready': action in self._actions,
        })

    def _snapshot(self) -> dict[str, Any]:
        topics: set[str] = set()
        for info in self._client_info.values():
            topics.update(t for t, _ in info['pubs'].values())
            topics.update(info['subs'].values())
        topic_map = {}
        for topic in topics:
            publishers, subscribers = self._topic_counts(topic)
            topic_map[topic] = {'publishers': publishers, 'subscribers': subscribers}
        return {
            'topics': topic_map,
            'services': {svc: True for svc in self._services},
            'actions': {act: True for act in self._actions},
        }

    async def _ack(self, client_id: str, msg: dict[str, Any]) -> None:
        ack_id = msg.get('ack_id')
        if ack_id is not None:
            await self._send_json(client_id, {'op': 'ack', 'ack_id': ack_id})

    async def _handle_message(self, client_id: str, msg: dict[str, Any]) -> None:
        op = msg.get('op')
        info = self._client_info[client_id]

        if op == 'advertise':
            pub_id = str(msg['pub_id'])
            topic = str(msg['topic'])
            retain = bool(msg.get('retain', False))
            info['pubs'][pub_id] = (topic, retain)
            await self._broadcast_topic_meta(topic)
            await self._ack(client_id, msg)
            return

        if op == 'unadvertise':
            pub_id = str(msg['pub_id'])
            removed = info['pubs'].pop(pub_id, None)
            if removed is not None:
                await self._broadcast_topic_meta(removed[0])
            await self._ack(client_id, msg)
            return

        if op == 'subscribe':
            sub_id = str(msg['sub_id'])
            topic = str(msg['topic'])
            info['subs'][sub_id] = topic
            await self._broadcast_topic_meta(topic)
            await self._ack(client_id, msg)
            if topic in self._retained:
                await self._send_json(client_id, {
                    'op': 'message',
                    'topic': topic,
                    'sub_id': sub_id,
                    'data': self._retained[topic],
                })
            return

        if op == 'unsubscribe':
            sub_id = str(msg['sub_id'])
            topic = info['subs'].pop(sub_id, None)
            if topic is not None:
                await self._broadcast_topic_meta(topic)
            await self._ack(client_id, msg)
            return

        if op == 'publish':
            topic = str(msg['topic'])
            data = msg.get('data', {})
            if msg.get('retain'):
                self._retained[topic] = data
            targets = [
                cid for cid, cinfo in list(self._client_info.items())
                if topic in cinfo['subs'].values()
            ]
            if targets:
                raw = json.dumps(
                    {'op': 'message', 'topic': topic, 'data': data},
                    ensure_ascii=False,
                    separators=(',', ':'),
                )
                await asyncio.gather(
                    *(self._safe_send_raw(self._clients[cid], raw) for cid in targets if cid in self._clients),
                    return_exceptions=True,
                )
            return

        if op == 'register_service':
            service = str(msg['service'])
            self._services[service] = client_id
            info['services'].add(service)
            await self._broadcast_service_meta(service)
            await self._ack(client_id, msg)
            return

        if op == 'unregister_service':
            service = str(msg['service'])
            info['services'].discard(service)
            if self._services.get(service) == client_id:
                del self._services[service]
            await self._broadcast_service_meta(service)
            await self._ack(client_id, msg)
            return

        if op == 'call_service':
            call_id = str(msg['call_id'])
            service = str(msg['service'])
            owner_id = self._services.get(service)
            if owner_id is None or owner_id not in self._clients:
                await self._send_json(client_id, {
                    'op': 'service_response',
                    'call_id': call_id,
                    'ok': False,
                    'error': f'Service {service} unavailable',
                })
                return
            self._pending_calls[call_id] = (client_id, owner_id)
            await self._send_json(owner_id, {
                'op': 'service_request',
                'call_id': call_id,
                'service': service,
                'request': msg.get('request', {}),
            })
            return

        if op == 'service_response':
            call_id = str(msg['call_id'])
            entry = self._pending_calls.pop(call_id, None)
            if entry is not None:
                caller_id, _ = entry
                await self._send_json(caller_id, {
                    'op': 'service_response',
                    'call_id': call_id,
                    'ok': bool(msg.get('ok', True)),
                    'response': msg.get('response', {}),
                    'error': str(msg.get('error', '')),
                })
            return

        if op == 'register_action':
            action = str(msg['action'])
            self._actions[action] = client_id
            info['actions'].add(action)
            await self._broadcast_action_meta(action)
            await self._ack(client_id, msg)
            return

        if op == 'unregister_action':
            action = str(msg['action'])
            info['actions'].discard(action)
            if self._actions.get(action) == client_id:
                del self._actions[action]
            await self._broadcast_action_meta(action)
            await self._ack(client_id, msg)
            return

        if op == 'action_send_goal':
            goal_id = str(msg['goal_id'])
            action = str(msg['action'])
            owner_id = self._actions.get(action)
            if owner_id is None or owner_id not in self._clients:
                await self._send_json(client_id, {
                    'op': 'action_goal_response',
                    'goal_id': goal_id,
                    'accepted': False,
                    'error': f'Action {action} unavailable',
                })
                return
            self._active_goals[goal_id] = (client_id, owner_id, action, False)
            await self._send_json(owner_id, {
                'op': 'action_goal_request',
                'goal_id': goal_id,
                'action': action,
                'goal': msg.get('goal', {}),
            })
            return

        if op == 'action_goal_response':
            goal_id = str(msg['goal_id'])
            entry = self._active_goals.get(goal_id)
            if entry is None:
                return
            caller_id, owner_id, action, _ = entry
            accepted = bool(msg.get('accepted', False))
            if accepted:
                self._active_goals[goal_id] = (caller_id, owner_id, action, True)
            else:
                self._active_goals.pop(goal_id, None)
            await self._send_json(caller_id, {
                'op': 'action_goal_response',
                'goal_id': goal_id,
                'accepted': accepted,
                'error': str(msg.get('error', '')),
            })
            return

        if op == 'action_feedback':
            goal_id = str(msg['goal_id'])
            entry = self._active_goals.get(goal_id)
            if entry is not None:
                await self._send_json(entry[0], {
                    'op': 'action_feedback',
                    'goal_id': goal_id,
                    'feedback': msg.get('feedback', {}),
                })
            return

        if op == 'action_cancel_goal':
            goal_id = str(msg['goal_id'])
            cancel_id = str(msg['cancel_id'])
            entry = self._active_goals.get(goal_id)
            if entry is None:
                await self._send_json(client_id, {
                    'op': 'action_cancel_response',
                    'goal_id': goal_id,
                    'cancel_id': cancel_id,
                    'accepted': False,
                })
                return
            await self._send_json(entry[1], {
                'op': 'action_cancel_request',
                'goal_id': goal_id,
                'cancel_id': cancel_id,
            })
            return

        if op == 'action_cancel_response':
            goal_id = str(msg['goal_id'])
            cancel_id = str(msg['cancel_id'])
            entry = self._active_goals.get(goal_id)
            if entry is not None:
                await self._send_json(entry[0], {
                    'op': 'action_cancel_response',
                    'goal_id': goal_id,
                    'cancel_id': cancel_id,
                    'accepted': bool(msg.get('accepted', False)),
                })
            return

        if op == 'action_result':
            goal_id = str(msg['goal_id'])
            entry = self._active_goals.pop(goal_id, None)
            if entry is not None:
                await self._send_json(entry[0], {
                    'op': 'action_result',
                    'goal_id': goal_id,
                    'status': int(msg.get('status', GoalStatus.STATUS_UNKNOWN)),
                    'result': msg.get('result', {}),
                })

    async def _cleanup_client(self, client_id: str) -> None:
        self._clients.pop(client_id, None)
        info = self._client_info.pop(client_id, None)
        if info is None:
            return
        affected_topics = {t for t, _ in info['pubs'].values()} | set(info['subs'].values())
        for topic in affected_topics:
            await self._broadcast_topic_meta(topic)
        for service in list(info['services']):
            if self._services.get(service) == client_id:
                del self._services[service]
                await self._broadcast_service_meta(service)
        for action in list(info['actions']):
            if self._actions.get(action) == client_id:
                del self._actions[action]
                await self._broadcast_action_meta(action)
        for call_id, (caller_id, owner_id) in list(self._pending_calls.items()):
            if owner_id == client_id:
                self._pending_calls.pop(call_id, None)
                await self._send_json(caller_id, {
                    'op': 'service_response',
                    'call_id': call_id,
                    'ok': False,
                    'error': 'Service provider disconnected',
                })
            elif caller_id == client_id:
                self._pending_calls.pop(call_id, None)
        for goal_id, (caller_id, owner_id, _action, accepted) in list(self._active_goals.items()):
            if owner_id == client_id:
                self._active_goals.pop(goal_id, None)
                if not accepted:
                    await self._send_json(caller_id, {
                        'op': 'action_goal_response',
                        'goal_id': goal_id,
                        'accepted': False,
                        'error': 'Action server disconnected',
                    })
                else:
                    await self._send_json(caller_id, {
                        'op': 'action_result',
                        'goal_id': goal_id,
                        'status': GoalStatus.STATUS_ABORTED,
                        'result': {'error_code': 99, 'error_msg': 'Action server disconnected'},
                    })
            elif caller_id == client_id:
                self._active_goals.pop(goal_id, None)

    async def _handler(self, websocket: ServerConnection) -> None:
        client_id = uuid4().hex
        try:
            raw_hello = await websocket.recv()
            hello = json.loads(raw_hello)
            if hello.get('op') != 'hello':
                return
            client_id = str(hello.get('client_id') or client_id)
            node_name = str(hello.get('node_name', 'anonymous'))
            self._clients[client_id] = websocket
            self._client_info[client_id] = {
                'node_name': node_name,
                'pubs': {},
                'subs': {},
                'services': set(),
                'actions': set(),
            }
            snapshot = self._snapshot()
            await self._send_json(client_id, {
                'op': 'hello_ack',
                'client_id': client_id,
                **snapshot,
            })
            async for raw in websocket:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(msg, dict):
                    await self._handle_message(client_id, msg)
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            await self._cleanup_client(client_id)

    async def serve_forever(self) -> None:
        """Bind the WebSocket server and run until stopped."""
        self._stop_event = asyncio.Event()
        async with serve(self._handler, self.host, self.port, max_size=16 * 1024 * 1024) as server:
            self._server = server
            sock = server.sockets[0]
            self.bound_port = sock.getsockname()[1]
            await self._stop_event.wait()

    def start_background(self) -> str:
        """Start the hub in a daemon thread and return its WebSocket URL."""
        ready = threading.Event()
        errors: list[BaseException] = []

        def runner() -> None:
            loop = asyncio.new_event_loop()
            self._loop = loop
            asyncio.set_event_loop(loop)

            async def boot() -> None:
                self._stop_event = asyncio.Event()
                async with serve(
                    self._handler, self.host, self.port, max_size=16 * 1024 * 1024,
                ) as server:
                    self._server = server
                    self.bound_port = server.sockets[0].getsockname()[1]
                    ready.set()
                    await self._stop_event.wait()

            try:
                loop.run_until_complete(boot())
            except BaseException as exc:
                errors.append(exc)
                ready.set()
            finally:
                loop.close()

        self._thread = threading.Thread(target=runner, name='ws-hub', daemon=True)
        self._thread.start()
        ready.wait(timeout=5.0)
        if errors:
            raise errors[0]
        if self.bound_port is None:
            raise RuntimeError('WebSocket hub failed to bind')
        connect_host = '127.0.0.1' if self.host in ('0.0.0.0', '::', '') else self.host
        return f'ws://{connect_host}:{self.bound_port}'

    def stop(self) -> None:
        """Stop a background hub and close active client sockets."""
        loop = self._loop
        stop_event = self._stop_event
        if loop is not None and stop_event is not None and not loop.is_closed():
            loop.call_soon_threadsafe(stop_event.set)
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None


def main(args=None) -> int:
    """Run a standalone WebSocket hub for multi-process or multi-machine use."""
    parser = argparse.ArgumentParser(description='turtlebot-llm WebSocket hub')
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=8765)
    parsed = parser.parse_args(args)
    hub = WsHubServer(host=parsed.host, port=parsed.port)
    print(f'WebSocket hub listening on ws://{parsed.host}:{parsed.port}', flush=True)
    try:
        asyncio.run(hub.serve_forever())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
