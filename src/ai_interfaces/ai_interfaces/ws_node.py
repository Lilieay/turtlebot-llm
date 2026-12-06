"""Single-threaded node, executor, pub/sub, service, and action primitives over WebSocket."""

import argparse
import asyncio
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass
import inspect
import json
import logging
import os
import queue
import sys
import threading
import time
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import websockets

from ai_interfaces.action import CancelResponse, GoalResponse, GoalStatus
from ai_interfaces.types import (
    DurabilityPolicy, ExternalShutdownException, InvalidParameterTypeException,
    Parameter, ParameterDescriptor, QoSProfile, SetParametersResult, Time,
)
from ai_interfaces.ws_hub import WsHubServer

NANOSECONDS = 1_000_000_000


class WsContext:
    """Own WebSocket hub URL and lifecycle state for one or more nodes."""

    def __init__(self, ws_url: str | None = None, domain_id: int = 0) -> None:
        self._explicit_ws_url = ws_url
        self.ws_url: str | None = ws_url
        self._domain_id = domain_id
        self._hub: WsHubServer | None = None
        self._ok = False
        self._lock = threading.Lock()

    def init(self, args: Sequence[str] | None = None) -> None:
        with self._lock:
            if self._ok:
                return
            if self._explicit_ws_url is not None:
                self.ws_url = self._explicit_ws_url
            elif self.ws_url is None:
                parsed_url = _extract_ws_url(args)
                if parsed_url is not None:
                    self.ws_url = parsed_url
                else:
                    self._hub = WsHubServer(host='127.0.0.1', port=0)
                    self.ws_url = self._hub.start_background()
            self._ok = True

    def ok(self) -> bool:
        return self._ok

    def get_domain_id(self) -> int:
        return self._domain_id

    def shutdown(self) -> None:
        with self._lock:
            self._ok = False
            if self._hub is not None:
                self._hub.stop()
                self._hub = None


_default_context_lock = threading.Lock()
_default_context: WsContext | None = None


def _extract_ws_url(args: Sequence[str] | None) -> str | None:
    if args:
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument('--ws-url', default=None)
        known, _ = parser.parse_known_args(list(args))
        if known.ws_url:
            return known.ws_url
    return os.environ.get('TB3_WS_URL') or None


def get_default_context() -> WsContext:
    global _default_context
    with _default_context_lock:
        if _default_context is None:
            _default_context = WsContext(ws_url=os.environ.get('TB3_WS_URL', 'ws://127.0.0.1:8765'))
        return _default_context


def init(args: Sequence[str] | None = None, *, context: WsContext | None = None) -> WsContext:
    """Initialize a provided WsContext or the global CLI context."""
    if context is not None:
        context.init(args)
        return context
    cli_args = sys.argv[1:] if args is None else args
    ws_url = _extract_ws_url(cli_args) or 'ws://127.0.0.1:8765'
    with _default_context_lock:
        global _default_context
        _default_context = WsContext(ws_url=ws_url)
        _default_context.init(cli_args)
        return _default_context


def ok(*, context: WsContext | None = None) -> bool:
    """Return whether the target context is active."""
    ctx = context if context is not None else _default_context
    return ctx is not None and ctx.ok()


def shutdown(*, context: WsContext | None = None) -> None:
    """Shut down the target context."""
    ctx = context if context is not None else _default_context
    if ctx is not None:
        ctx.shutdown()


def try_shutdown(*, context: WsContext | None = None) -> None:
    """Shut down the context when active without raising on repeat calls."""
    if ok(context=context):
        shutdown(context=context)


class _ClockTime:
    """Timestamp supporting both integer nanoseconds and Time message conversion."""

    def __init__(self, nanoseconds: int) -> None:
        self.nanoseconds = int(nanoseconds)

    def to_msg(self) -> Time:
        sec, nanosec = divmod(self.nanoseconds, NANOSECONDS)
        return Time(sec=sec, nanosec=nanosec)


class WsClock:
    """Wall-clock provider backed by Python's time.time_ns()."""

    def now(self) -> _ClockTime:
        return _ClockTime(time.time_ns())


class WsLogger:
    """Emit structured logs to both stderr (capfd) and Python logging (caplog)."""

    def __init__(self, node_name: str) -> None:
        self._node_name = node_name
        self._py_logger = logging.getLogger(node_name)

    def _emit(self, level_name: str, level_no: int, message: str) -> None:
        text = str(message)
        self._py_logger.log(level_no, text)
        print(f'[{level_name}] [{self._node_name}]: {text}', file=sys.stderr, flush=True)

    def info(self, message: str) -> None:
        self._emit('INFO', logging.INFO, message)

    def warning(self, message: str) -> None:
        self._emit('WARN', logging.WARNING, message)

    def error(self, message: str) -> None:
        self._emit('ERROR', logging.ERROR, message)


class WsTimer:
    """Single-threaded periodic timer driven by SingleThreadedWsExecutor."""

    def __init__(self, period_sec: float, callback: Callable[[], None]) -> None:
        self.timer_period_ns = round(period_sec * NANOSECONDS)
        self._period_sec = float(period_sec)
        self.callback = callback
        self._canceled = False
        self._next_run = time.monotonic() + self._period_sec

    def cancel(self) -> None:
        self._canceled = True

    def is_canceled(self) -> bool:
        return self._canceled


class WsPublisher:
    """Topic publisher sending JSON payloads over the node's WebSocket connection."""

    def __init__(
        self,
        node: 'WsNode',
        msg_type: type[Any],
        topic: str,
        qos: QoSProfile,
    ) -> None:
        self._node = node
        self._msg_type = msg_type
        self.topic_name = topic
        self._qos = qos
        self._retain = qos.durability == DurabilityPolicy.TRANSIENT_LOCAL
        self._pub_id = uuid4().hex

    def publish(self, message: Any) -> None:
        payload = message.to_dict() if hasattr(message, 'to_dict') else message
        self._node._ws_publish(self.topic_name, payload, retain=self._retain)

    def get_subscription_count(self) -> int:
        return self._node._ws_topic_subscriber_count(self.topic_name)

    def wait_for_all_acked(self, timeout_sec: float = 0.0) -> bool:
        return True


class WsSubscription:
    """Topic subscription registered with the WebSocket hub."""

    def __init__(
        self,
        sub_id: str,
        msg_type: type[Any],
        topic: str,
        callback: Callable[[Any], None],
    ) -> None:
        self.sub_id = sub_id
        self.msg_type = msg_type
        self.topic_name = topic
        self.callback = callback


class WsServiceClient:
    """Asynchronous RPC client backed by WebSocket call_service frames."""

    def __init__(self, node: 'WsNode', srv_type: type[Any], service_name: str) -> None:
        self._node = node
        self._srv_type = srv_type
        self.service_name = service_name

    def service_is_ready(self) -> bool:
        return self._node._is_service_ready(self.service_name)

    def wait_for_service(self, timeout_sec: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout_sec
        while not self.service_is_ready() and time.monotonic() < deadline:
            time.sleep(0.02)
        return self.service_is_ready()

    def call_async(self, request: Any) -> Future:
        req_dict = request.to_dict() if hasattr(request, 'to_dict') else request
        return self._node._call_service(self.service_name, req_dict, self._srv_type.Response)

    def remove_pending_request(self, future: Future) -> None:
        self._node._discard_service_call(future)


class WsClientGoalHandle:
    """Client handle for tracking an accepted action goal and canceling it."""

    def __init__(self, client: 'WsActionClient', goal_id: str, accepted: bool) -> None:
        self._client = client
        self._goal_id = goal_id
        self.accepted = accepted

    def get_result_async(self) -> Future:
        return self._client._get_result_future(self._goal_id)

    def cancel_goal_async(self) -> Future:
        return self._client._cancel_goal(self._goal_id, self)


class WsActionClient:
    """Action client transporting goal, feedback, cancel, and result over WebSocket."""

    def __init__(
        self,
        node: 'WsNode',
        action_type: type[Any],
        action_name: str,
        **_: Any,
    ) -> None:
        self._node = node
        self._action_type = action_type
        self.action_name = action_name
        self._goal_futures: dict[str, Future] = {}
        self._result_futures: dict[str, Future] = {}
        self._feedback_callbacks: dict[str, Callable[[Any], None]] = {}
        self._cancel_futures: dict[str, tuple[Future, WsClientGoalHandle]] = {}
        self._destroyed = False
        self._node._register_action_client(self)

    def server_is_ready(self) -> bool:
        return not self._destroyed and self._node._is_action_ready(self.action_name)

    def send_goal_async(
        self,
        goal: Any,
        feedback_callback: Callable[[Any], None] | None = None,
    ) -> Future:
        goal_id = uuid4().hex
        goal_future: Future = Future()
        result_future: Future = Future()
        self._goal_futures[goal_id] = goal_future
        self._result_futures[goal_id] = result_future
        if feedback_callback is not None:
            self._feedback_callbacks[goal_id] = feedback_callback
        goal_dict = goal.to_dict() if hasattr(goal, 'to_dict') else goal
        self._node._send_action_goal(self.action_name, goal_id, goal_dict)
        return goal_future

    def _get_result_future(self, goal_id: str) -> Future:
        return self._result_futures.setdefault(goal_id, Future())

    def _cancel_goal(self, goal_id: str, handle: WsClientGoalHandle) -> Future:
        cancel_id = uuid4().hex
        cancel_future: Future = Future()
        self._cancel_futures[cancel_id] = (cancel_future, handle)
        self._node._send_action_cancel(goal_id, cancel_id)
        return cancel_future

    def _on_goal_response(self, goal_id: str, accepted: bool, error: str) -> None:
        future = self._goal_futures.pop(goal_id, None)
        if future is None or future.done():
            return
        if not accepted:
            self._feedback_callbacks.pop(goal_id, None)
        future.set_result(WsClientGoalHandle(self, goal_id, accepted))

    def _on_feedback(self, goal_id: str, fb_dict: dict[str, Any]) -> None:
        callback = self._feedback_callbacks.get(goal_id)
        if callback is None:
            return
        fb = self._action_type.Feedback.from_dict(fb_dict)
        self._node._enqueue_callback(lambda: callback(SimpleNamespace(feedback=fb)))

    def _on_cancel_response(self, cancel_id: str, accepted: bool) -> None:
        entry = self._cancel_futures.pop(cancel_id, None)
        if entry is None:
            return
        future, handle = entry
        if not future.done():
            future.set_result(SimpleNamespace(goals_canceling=[handle] if accepted else []))

    def _on_result(self, goal_id: str, status: int, result_dict: dict[str, Any]) -> None:
        self._feedback_callbacks.pop(goal_id, None)
        future = self._result_futures.get(goal_id)
        if future is None or future.done():
            return
        response = self._action_type.GetResultResponse(
            status=status,
            result=self._action_type.Result.from_dict(result_dict),
        )
        future.set_result(response)

    def destroy(self) -> None:
        self._destroyed = True
        self._node._unregister_action_client(self)


class WsServerGoalHandle:
    """Server-side handle for publishing feedback and completing an action goal."""

    def __init__(self, server: 'WsActionServer', goal_id: str, request: Any) -> None:
        self._server = server
        self._goal_id = goal_id
        self.request = request
        self.is_cancel_requested = False
        self._terminated = False

    def publish_feedback(self, feedback: Any) -> None:
        if self._terminated:
            return
        fb_dict = feedback.to_dict() if hasattr(feedback, 'to_dict') else feedback
        self._server._node._send_action_feedback(self._goal_id, fb_dict)

    def succeed(self, result: Any = None) -> None:
        self._finish(GoalStatus.STATUS_SUCCEEDED, result)

    def canceled(self, result: Any = None) -> None:
        self._finish(GoalStatus.STATUS_CANCELED, result)

    def abort(self, result: Any = None) -> None:
        self._finish(GoalStatus.STATUS_ABORTED, result)

    def _finish(self, status: int, result: Any) -> None:
        if self._terminated:
            return
        self._terminated = True
        self._server._active_handles.pop(self._goal_id, None)
        res_dict = result.to_dict() if hasattr(result, 'to_dict') else (result or {})
        self._server._node._send_action_result(self._goal_id, status, res_dict)


class WsActionServer:
    """Action server executing callbacks sequentially on the node's executor."""

    def __init__(
        self,
        node: 'WsNode',
        action_type: type[Any],
        action_name: str,
        *,
        execute_callback: Callable[[WsServerGoalHandle], Any],
        goal_callback: Callable[[Any], int],
        cancel_callback: Callable[[WsServerGoalHandle], int],
    ) -> None:
        self._node = node
        self._action_type = action_type
        self.action_name = action_name
        self._execute_callback = execute_callback
        self._goal_callback = goal_callback
        self._cancel_callback = cancel_callback
        self._active_handles: dict[str, WsServerGoalHandle] = {}
        self._destroyed = False
        self._node._register_action_server(self)

    def _handle_goal_request(self, goal_id: str, goal_dict: dict[str, Any]) -> None:
        if self._destroyed:
            self._node._send_action_goal_response(goal_id, False)
            return
        goal = self._action_type.Goal.from_dict(goal_dict)
        decision = self._goal_callback(goal)
        accepted = decision == GoalResponse.ACCEPT
        self._node._send_action_goal_response(goal_id, accepted)
        if not accepted:
            return
        handle = WsServerGoalHandle(self, goal_id, goal)
        self._active_handles[goal_id] = handle
        outcome = self._execute_callback(handle)
        if inspect.iscoroutine(outcome):
            outcome.close()
        elif outcome is not None and not handle._terminated:
            handle.succeed(outcome)

    def _handle_cancel_request(self, goal_id: str, cancel_id: str) -> None:
        handle = self._active_handles.get(goal_id)
        if handle is None or self._destroyed:
            self._node._send_action_cancel_response(goal_id, cancel_id, False)
            return
        decision = self._cancel_callback(handle)
        accepted = decision == CancelResponse.ACCEPT
        if accepted:
            handle.is_cancel_requested = True
        self._node._send_action_cancel_response(goal_id, cancel_id, accepted)

    def destroy(self) -> None:
        self._destroyed = True
        self._node._unregister_action_server(self)


def _normalize_qos(qos: QoSProfile | int) -> QoSProfile:
    if isinstance(qos, QoSProfile):
        return qos
    return QoSProfile(depth=int(qos))


def _param_type_matches(default_value: Any, new_value: Any) -> bool:
    if default_value is None:
        return True
    if isinstance(default_value, bool):
        return isinstance(new_value, bool)
    if isinstance(default_value, int):
        return isinstance(new_value, int) and not isinstance(new_value, bool)
    if isinstance(default_value, float):
        return isinstance(new_value, (int, float)) and not isinstance(new_value, bool)
    if isinstance(default_value, str):
        return isinstance(new_value, str)
    return isinstance(new_value, type(default_value))


class WsNode:
    """Single-threaded node connecting publishers, subscriptions, RPCs, and actions to WsHubServer."""

    def __init__(
        self,
        node_name: str,
        *,
        context: WsContext | None = None,
        ws_url: str | None = None,
        parameter_overrides: Sequence[Parameter] | None = None,
    ) -> None:
        self._node_name = node_name
        self.context = context if context is not None else get_default_context()
        if not self.context.ok():
            self.context.init()
        self._ws_url = ws_url or self.context.ws_url or 'ws://127.0.0.1:8765'
        self._client_id = uuid4().hex
        self._logger = WsLogger(node_name)
        self._clock = WsClock()
        self._overrides: dict[str, Any] = {
            p.name: p.value for p in (parameter_overrides or ())
        }
        self._parameters: dict[str, Any] = {}
        self._parameter_descriptors: dict[str, ParameterDescriptor] = {}
        self._parameter_callbacks: list[Callable[[list[Parameter]], SetParametersResult]] = []

        self._callback_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._executor_wakeups: list[threading.Event] = []
        self._timers: list[WsTimer] = []
        self._publishers: dict[str, WsPublisher] = {}
        self._subscriptions: dict[str, WsSubscription] = {}
        self._services: dict[str, tuple[type[Any], Callable[[Any, Any], Any]]] = {}
        self._pending_rpc: dict[str, tuple[Future, type[Any]]] = {}
        self._action_clients: list[WsActionClient] = []
        self._action_servers: dict[str, WsActionServer] = {}

        self._topic_meta: dict[str, tuple[int, int]] = {}
        self._service_ready: dict[str, bool] = {}
        self._action_ready: dict[str, bool] = {}
        self._ack_waiters: dict[str, threading.Event] = {}
        self._state_lock = threading.Lock()

        self._loop: asyncio.AbstractEventLoop | None = None
        self._ws = None
        self._connected = threading.Event()
        self._closed = False
        self._ws_thread = threading.Thread(
            target=self._ws_worker,
            name=f'ws-node-{node_name}',
            daemon=True,
        )
        self._ws_thread.start()
        self._connected.wait(timeout=5.0)
        self._register_parameter_services()

    def _register_parameter_services(self) -> None:
        prefix = f'/{self._node_name.lstrip("/")}'
        self._register_raw_service(f'{prefix}/get_parameters', self._srv_get_parameters)
        self._register_raw_service(f'{prefix}/set_parameters', self._srv_set_parameters)

    def _srv_get_parameters(self, request: dict[str, Any]) -> dict[str, Any]:
        names = request.get('names')
        if not names:
            return {'values': dict(self._parameters)}
        return {'values': {name: self._parameters[name] for name in names if name in self._parameters}}

    def _srv_set_parameters(self, request: dict[str, Any]) -> dict[str, Any]:
        raw_params = request.get('parameters', [])
        params = [Parameter(name=str(item['name']), value=item.get('value')) for item in raw_params]
        results = self.set_parameters(params)
        return {
            'results': [{'successful': r.successful, 'reason': r.reason} for r in results],
        }

    def _ws_worker(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._ws_session_loop())
        finally:
            loop.close()

    async def _ws_session_loop(self) -> None:
        while not self._closed:
            try:
                async with websockets.connect(
                    self._ws_url, max_size=16 * 1024 * 1024,
                ) as ws:
                    self._ws = ws
                    await ws.send(json.dumps({
                        'op': 'hello',
                        'client_id': self._client_id,
                        'node_name': self._node_name,
                    }))
                    raw_ack = await ws.recv()
                    ack = json.loads(raw_ack)
                    with self._state_lock:
                        for topic, counts in ack.get('topics', {}).items():
                            self._topic_meta[topic] = (
                                int(counts.get('publishers', 0)),
                                int(counts.get('subscribers', 0)),
                            )
                        for svc, ready in ack.get('services', {}).items():
                            self._service_ready[svc] = bool(ready)
                        for act, ready in ack.get('actions', {}).items():
                            self._action_ready[act] = bool(ready)
                    await self._resync_registrations(ws)
                    self._connected.set()
                    async for raw in ws:
                        if self._closed:
                            break
                        try:
                            frame = json.loads(raw)
                        except ValueError:
                            continue
                        if isinstance(frame, dict):
                            self._handle_frame(frame)
            except asyncio.CancelledError:
                break
            except Exception:
                self._ws = None
                self._connected.clear()
                if self._closed:
                    break
                await asyncio.sleep(0.1)

    async def _resync_registrations(self, ws) -> None:
        with self._state_lock:
            pubs = list(self._publishers.values())
            subs = list(self._subscriptions.values())
            services = list(self._services.keys())
            actions = list(self._action_servers.keys())
        for pub in pubs:
            await ws.send(json.dumps({
                'op': 'advertise',
                'pub_id': pub._pub_id,
                'topic': pub.topic_name,
                'retain': pub._retain,
            }))
        for sub in subs:
            await ws.send(json.dumps({
                'op': 'subscribe',
                'sub_id': sub.sub_id,
                'topic': sub.topic_name,
            }))
        for svc in services:
            await ws.send(json.dumps({'op': 'register_service', 'service': svc}))
        for act in actions:
            await ws.send(json.dumps({'op': 'register_action', 'action': act}))

    def _send_frame(self, payload: dict[str, Any], *, wait_ack: bool = False, timeout: float = 2.0) -> None:
        if self._closed or self._loop is None or self._loop.is_closed():
            return
        ack_event: threading.Event | None = None
        ack_id: str | None = None
        if wait_ack and self._connected.is_set():
            ack_id = uuid4().hex
            payload = {**payload, 'ack_id': ack_id}
            ack_event = threading.Event()
            with self._state_lock:
                self._ack_waiters[ack_id] = ack_event
        raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))

        async def _send() -> None:
            ws = self._ws
            if ws is not None:
                try:
                    await ws.send(raw)
                except Exception:
                    pass

        try:
            asyncio.run_coroutine_threadsafe(_send(), self._loop)
        except RuntimeError:
            if ack_id is not None:
                with self._state_lock:
                    self._ack_waiters.pop(ack_id, None)
            return
        if ack_event is not None:
            ack_event.wait(timeout=timeout)
            with self._state_lock:
                self._ack_waiters.pop(ack_id, None)

    def _enqueue_callback(self, fn: Callable[[], None]) -> None:
        if self._closed:
            return
        self._callback_queue.put(fn)
        with self._state_lock:
            wakeups = list(self._executor_wakeups)
        for ev in wakeups:
            ev.set()

    def _handle_frame(self, frame: dict[str, Any]) -> None:
        op = frame.get('op')
        if op == 'ack':
            ack_id = str(frame.get('ack_id', ''))
            with self._state_lock:
                ev = self._ack_waiters.get(ack_id)
            if ev is not None:
                ev.set()
            return

        if op == 'topic_meta':
            with self._state_lock:
                self._topic_meta[str(frame['topic'])] = (
                    int(frame.get('publishers', 0)),
                    int(frame.get('subscribers', 0)),
                )
            return

        if op == 'service_meta':
            with self._state_lock:
                self._service_ready[str(frame['service'])] = bool(frame.get('ready', False))
            return

        if op == 'action_meta':
            with self._state_lock:
                self._action_ready[str(frame['action'])] = bool(frame.get('ready', False))
            return

        if op == 'message':
            topic = str(frame['topic'])
            target_sub_id = frame.get('sub_id')
            data = frame.get('data', {})
            with self._state_lock:
                subs = [
                    sub for sub in self._subscriptions.values()
                    if sub.topic_name == topic and (target_sub_id is None or sub.sub_id == target_sub_id)
                ]
            for sub in subs:
                msg_obj = sub.msg_type.from_dict(data)
                self._enqueue_callback(lambda cb=sub.callback, msg=msg_obj: cb(msg))
            return

        if op == 'service_request':
            call_id = str(frame['call_id'])
            service = str(frame['service'])
            req_data = frame.get('request', {})
            with self._state_lock:
                svc_entry = self._services.get(service)
            if svc_entry is None:
                self._send_frame({
                    'op': 'service_response',
                    'call_id': call_id,
                    'ok': False,
                    'error': f'Service {service} not registered',
                })
                return
            srv_type, handler = svc_entry

            def _invoke() -> None:
                try:
                    if srv_type is None:
                        resp = handler(req_data)
                    else:
                        req_obj = srv_type.Request.from_dict(req_data)
                        resp_obj = handler(req_obj, srv_type.Response())
                        resp = resp_obj.to_dict() if hasattr(resp_obj, 'to_dict') else resp_obj
                    self._send_frame({
                        'op': 'service_response',
                        'call_id': call_id,
                        'ok': True,
                        'response': resp,
                    })
                except Exception as exc:
                    self._send_frame({
                        'op': 'service_response',
                        'call_id': call_id,
                        'ok': False,
                        'error': f'{type(exc).__name__}: {exc}',
                    })

            self._enqueue_callback(_invoke)
            return

        if op == 'service_response':
            call_id = str(frame['call_id'])
            with self._state_lock:
                entry = self._pending_rpc.pop(call_id, None)
            if entry is None:
                return
            future, resp_cls = entry
            if future.done():
                return
            if not frame.get('ok', True):
                future.set_exception(RuntimeError(str(frame.get('error', 'Service call failed'))))
            else:
                raw_resp = frame.get('response', {})
                val = resp_cls.from_dict(raw_resp) if resp_cls is not None else raw_resp
                future.set_result(val)
            return

        if op == 'action_goal_request':
            goal_id = str(frame['goal_id'])
            action = str(frame['action'])
            goal_data = frame.get('goal', {})
            with self._state_lock:
                server = self._action_servers.get(action)
            if server is None:
                self._send_action_goal_response(goal_id, False)
                return
            self._enqueue_callback(lambda s=server, gid=goal_id, gd=goal_data: s._handle_goal_request(gid, gd))
            return

        if op == 'action_cancel_request':
            goal_id = str(frame['goal_id'])
            cancel_id = str(frame['cancel_id'])
            with self._state_lock:
                servers = list(self._action_servers.values())
            target = next((s for s in servers if goal_id in s._active_handles), None)
            if target is None:
                self._send_action_cancel_response(goal_id, cancel_id, False)
                return
            self._enqueue_callback(lambda s=target, gid=goal_id, cid=cancel_id: s._handle_cancel_request(gid, cid))
            return

        if op == 'action_goal_response':
            goal_id = str(frame['goal_id'])
            accepted = bool(frame.get('accepted', False))
            error = str(frame.get('error', ''))
            with self._state_lock:
                clients = list(self._action_clients)
            for client in clients:
                if goal_id in client._goal_futures:
                    client._on_goal_response(goal_id, accepted, error)
            return

        if op == 'action_feedback':
            goal_id = str(frame['goal_id'])
            fb = frame.get('feedback', {})
            with self._state_lock:
                clients = list(self._action_clients)
            for client in clients:
                if goal_id in client._feedback_callbacks:
                    client._on_feedback(goal_id, fb)
            return

        if op == 'action_cancel_response':
            cancel_id = str(frame['cancel_id'])
            accepted = bool(frame.get('accepted', False))
            with self._state_lock:
                clients = list(self._action_clients)
            for client in clients:
                if cancel_id in client._cancel_futures:
                    client._on_cancel_response(cancel_id, accepted)
            return

        if op == 'action_result':
            goal_id = str(frame['goal_id'])
            status = int(frame.get('status', GoalStatus.STATUS_UNKNOWN))
            res = frame.get('result', {})
            with self._state_lock:
                clients = list(self._action_clients)
            for client in clients:
                if goal_id in client._result_futures:
                    client._on_result(goal_id, status, res)

    def get_clock(self) -> WsClock:
        return self._clock

    def get_logger(self) -> WsLogger:
        return self._logger

    def declare_parameter(
        self,
        name: str,
        default_value: Any,
        descriptor: ParameterDescriptor | None = None,
    ) -> Parameter:
        value = self._overrides.get(name, default_value)
        if not _param_type_matches(default_value, value):
            raise InvalidParameterTypeException(
                f'Invalid type for parameter {name}: expected {type(default_value).__name__}',
            )
        self._parameters[name] = value
        self._parameter_descriptors[name] = descriptor or ParameterDescriptor()
        return Parameter(name=name, value=value)

    def get_parameter(self, name: str) -> Parameter:
        if name not in self._parameters:
            raise KeyError(f'Unknown parameter: {name}')
        return Parameter(name=name, value=self._parameters[name])

    def describe_parameter(self, name: str) -> ParameterDescriptor:
        return self._parameter_descriptors.get(name, ParameterDescriptor())

    def add_on_set_parameters_callback(
        self,
        callback: Callable[[list[Parameter]], SetParametersResult],
    ) -> None:
        self._parameter_callbacks.append(callback)

    def set_parameters(self, parameters: Sequence[Parameter]) -> list[SetParametersResult]:
        results: list[SetParametersResult] = []
        for param in parameters:
            if param.name not in self._parameters:
                results.append(SetParametersResult(False, f'Unknown parameter: {param.name}'))
                continue
            if self.describe_parameter(param.name).read_only:
                results.append(SetParametersResult(False, f'Parameter {param.name} is read-only'))
                continue
            if not _param_type_matches(self._parameters[param.name], param.value):
                results.append(SetParametersResult(False, f'Invalid type for {param.name}'))
                continue
            outcome = SetParametersResult(True)
            for cb in self._parameter_callbacks:
                outcome = cb([param])
                if not outcome.successful:
                    break
            if outcome.successful:
                self._parameters[param.name] = param.value
            results.append(outcome)
        return results

    def create_publisher(
        self,
        msg_type: type[Any],
        topic: str,
        qos: QoSProfile | int = 10,
    ) -> WsPublisher:
        norm_qos = _normalize_qos(qos)
        pub = WsPublisher(self, msg_type, topic, norm_qos)
        with self._state_lock:
            self._publishers[pub._pub_id] = pub
        self._send_frame({
            'op': 'advertise',
            'pub_id': pub._pub_id,
            'topic': topic,
            'retain': pub._retain,
        }, wait_ack=True)
        return pub

    def create_subscription(
        self,
        msg_type: type[Any],
        topic: str,
        callback: Callable[[Any], None],
        qos: QoSProfile | int = 10,
    ) -> WsSubscription:
        _normalize_qos(qos)
        sub_id = uuid4().hex
        sub = WsSubscription(sub_id, msg_type, topic, callback)
        with self._state_lock:
            self._subscriptions[sub_id] = sub
        self._send_frame({
            'op': 'subscribe',
            'sub_id': sub_id,
            'topic': topic,
        }, wait_ack=True)
        return sub

    def destroy_subscription(self, subscription: WsSubscription) -> None:
        with self._state_lock:
            removed = self._subscriptions.pop(subscription.sub_id, None)
        if removed is not None:
            self._send_frame({
                'op': 'unsubscribe',
                'sub_id': subscription.sub_id,
            }, wait_ack=True)

    def count_publishers(self, topic: str) -> int:
        with self._state_lock:
            return self._topic_meta.get(topic, (0, 0))[0]

    def _ws_topic_subscriber_count(self, topic: str) -> int:
        with self._state_lock:
            return self._topic_meta.get(topic, (0, 0))[1]

    def _ws_publish(self, topic: str, data: dict[str, Any], *, retain: bool) -> None:
        self._send_frame({
            'op': 'publish',
            'topic': topic,
            'data': data,
            'retain': retain,
        })

    def create_timer(self, period_sec: float, callback: Callable[[], None]) -> WsTimer:
        timer = WsTimer(period_sec, callback)
        self._timers.append(timer)
        return timer

    def create_service(
        self,
        srv_type: type[Any],
        service_name: str,
        callback: Callable[[Any, Any], Any],
    ) -> str:
        with self._state_lock:
            self._services[service_name] = (srv_type, callback)
        self._send_frame({'op': 'register_service', 'service': service_name}, wait_ack=True)
        return service_name

    def _register_raw_service(self, service_name: str, callback: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        with self._state_lock:
            self._services[service_name] = (None, callback)
        self._send_frame({'op': 'register_service', 'service': service_name}, wait_ack=True)

    def create_client(self, srv_type: type[Any], service_name: str) -> WsServiceClient:
        return WsServiceClient(self, srv_type, service_name)

    def _is_service_ready(self, service_name: str) -> bool:
        with self._state_lock:
            return self._service_ready.get(service_name, False)

    def _call_service(self, service_name: str, request_dict: dict[str, Any], resp_cls: type[Any] | None) -> Future:
        call_id = uuid4().hex
        future: Future = Future()
        with self._state_lock:
            self._pending_rpc[call_id] = (future, resp_cls)
        self._send_frame({
            'op': 'call_service',
            'call_id': call_id,
            'service': service_name,
            'request': request_dict,
        })
        return future

    def _discard_service_call(self, future: Future) -> None:
        with self._state_lock:
            for call_id, (pending, _) in list(self._pending_rpc.items()):
                if pending is future:
                    self._pending_rpc.pop(call_id, None)

    def _register_action_client(self, client: WsActionClient) -> None:
        with self._state_lock:
            self._action_clients.append(client)

    def _unregister_action_client(self, client: WsActionClient) -> None:
        with self._state_lock:
            if client in self._action_clients:
                self._action_clients.remove(client)

    def _is_action_ready(self, action_name: str) -> bool:
        with self._state_lock:
            return self._action_ready.get(action_name, False)

    def _send_action_goal(self, action_name: str, goal_id: str, goal_dict: dict[str, Any]) -> None:
        self._send_frame({
            'op': 'action_send_goal',
            'goal_id': goal_id,
            'action': action_name,
            'goal': goal_dict,
        })

    def _send_action_cancel(self, goal_id: str, cancel_id: str) -> None:
        self._send_frame({
            'op': 'action_cancel_goal',
            'goal_id': goal_id,
            'cancel_id': cancel_id,
        })

    def _register_action_server(self, server: WsActionServer) -> None:
        with self._state_lock:
            self._action_servers[server.action_name] = server
        self._send_frame({'op': 'register_action', 'action': server.action_name}, wait_ack=True)

    def _unregister_action_server(self, server: WsActionServer) -> None:
        with self._state_lock:
            if self._action_servers.get(server.action_name) is server:
                del self._action_servers[server.action_name]
        self._send_frame({'op': 'unregister_action', 'action': server.action_name}, wait_ack=True)

    def _send_action_goal_response(self, goal_id: str, accepted: bool) -> None:
        self._send_frame({
            'op': 'action_goal_response',
            'goal_id': goal_id,
            'accepted': accepted,
        })

    def _send_action_cancel_response(self, goal_id: str, cancel_id: str, accepted: bool) -> None:
        self._send_frame({
            'op': 'action_cancel_response',
            'goal_id': goal_id,
            'cancel_id': cancel_id,
            'accepted': accepted,
        })

    def _send_action_feedback(self, goal_id: str, fb_dict: dict[str, Any]) -> None:
        self._send_frame({
            'op': 'action_feedback',
            'goal_id': goal_id,
            'feedback': fb_dict,
        })

    def _send_action_result(self, goal_id: str, status: int, res_dict: dict[str, Any]) -> None:
        self._send_frame({
            'op': 'action_result',
            'goal_id': goal_id,
            'status': status,
            'result': res_dict,
        })

    def destroy_node(self) -> None:
        """Cancel timers, unregister handlers, and close the WebSocket client."""
        if self._closed:
            return
        self._closed = True
        for timer in self._timers:
            timer.cancel()
        loop = self._loop
        if loop is not None and not loop.is_closed():
            ws = self._ws
            if ws is not None:
                try:
                    asyncio.run_coroutine_threadsafe(ws.close(), loop)
                except RuntimeError:
                    pass
            for task_cancel in ():
                pass
        self._ws_thread.join(timeout=2.0)


class SingleThreadedWsExecutor:
    """Execute timers and queued WebSocket callbacks serially on the calling thread."""

    def __init__(self, *, context: WsContext | None = None) -> None:
        self._context = context
        self._nodes: list[WsNode] = []
        self._wakeup = threading.Event()
        self._shutdown = False

    def add_node(self, node: WsNode) -> None:
        if node not in self._nodes:
            self._nodes.append(node)
            with node._state_lock:
                if self._wakeup not in node._executor_wakeups:
                    node._executor_wakeups.append(self._wakeup)

    def remove_node(self, node: WsNode) -> None:
        if node in self._nodes:
            self._nodes.remove(node)
            with node._state_lock:
                if self._wakeup in node._executor_wakeups:
                    node._executor_wakeups.remove(self._wakeup)

    def _step(self) -> bool:
        ran = False
        now = time.monotonic()
        for node in list(self._nodes):
            for timer in list(node._timers):
                if not timer.is_canceled() and now >= timer._next_run:
                    timer._next_run = now + timer._period_sec
                    timer.callback()
                    ran = True
            while True:
                try:
                    cb = node._callback_queue.get_nowait()
                except queue.Empty:
                    break
                cb()
                ran = True
        return ran

    def _next_timer_deadline(self) -> float | None:
        deadlines = [
            timer._next_run
            for node in self._nodes
            for timer in node._timers
            if not timer.is_canceled()
        ]
        return min(deadlines) if deadlines else None

    def spin_once(self, timeout_sec: float | None = 0.05) -> None:
        """Process ready timers/callbacks, waiting up to timeout_sec when idle."""
        if self._shutdown:
            return
        if self._step():
            return
        if timeout_sec is not None and timeout_sec <= 0:
            return
        wait_for = timeout_sec
        next_due = self._next_timer_deadline()
        if next_due is not None:
            until_timer = max(0.0, next_due - time.monotonic())
            wait_for = until_timer if wait_for is None else min(wait_for, until_timer)
        self._wakeup.wait(timeout=wait_for)
        self._wakeup.clear()
        self._step()

    def spin(self) -> None:
        """Spin until the context or executor shuts down."""
        while not self._shutdown:
            if self._context is not None and not self._context.ok():
                raise ExternalShutdownException()
            if self._context is None and not ok():
                raise ExternalShutdownException()
            self.spin_once(timeout_sec=0.05)

    def shutdown(self) -> None:
        self._shutdown = True
        self._wakeup.set()
        for node in list(self._nodes):
            self.remove_node(node)


def spin(node: WsNode) -> None:
    """Run a single node in a SingleThreadedWsExecutor until shutdown."""
    executor = SingleThreadedWsExecutor(context=node.context)
    executor.add_node(node)
    try:
        executor.spin()
    finally:
        executor.shutdown()


def spin_once(node: WsNode, timeout_sec: float | None = 0.05) -> None:
    """Process one cycle of timers and callbacks on node."""
    executor = SingleThreadedWsExecutor(context=node.context)
    executor.add_node(node)
    try:
        executor.spin_once(timeout_sec=timeout_sec)
    finally:
        executor.remove_node(node)


def spin_until_future_complete(node: WsNode, future: Future, timeout_sec: float = 5.0) -> None:
    """Spin node until future finishes or timeout_sec elapses."""
    executor = SingleThreadedWsExecutor(context=node.context)
    executor.add_node(node)
    deadline = time.monotonic() + timeout_sec
    try:
        while not future.done() and time.monotonic() < deadline:
            remaining = max(0.0, deadline - time.monotonic())
            executor.spin_once(timeout_sec=min(0.02, remaining))
    finally:
        executor.remove_node(node)
