"""End-to-end WebSocket stack verification across processes and tools."""

import json
from pathlib import Path
import signal
import socket
import subprocess
import sys
import threading
import time

from agent_pkg.intent_node import IntentNode
from agent_pkg.subtitle_node import SubtitleNode
from agent_pkg.testing.mock_robot import MockRobot
from ai_interfaces import cli, ws_node
from ai_interfaces.msg import NavigationState, SceneObservation, Subtitle, UserRequest
from ai_interfaces.types import Header, Parameter
from ai_interfaces.ws_hub import WsHubServer
from ai_interfaces.ws_node import SingleThreadedWsExecutor, WsContext, WsNode

REPO_ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def _wait_for_port(port: int, timeout_sec: float = 8.0) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise TimeoutError(f'Port {port} did not become ready')


class _StubModel:
    def complete(self, prompt: str) -> str:
        return '{"kind":"navigate","destination":"A"}'

    def close(self) -> None:
        pass


def test_e2e_ws_stack_probe_param_switch_navigation_and_scene():
    """Verify probe, param CLI, navigation, cancel, and scene captions over real TCP."""
    hub = WsHubServer(host='127.0.0.1', port=0)
    ws_url = hub.start_background()
    ctx = WsContext(ws_url=ws_url)
    ws_node.init(context=ctx)
    executor = SingleThreadedWsExecutor(context=ctx)

    intent = IntentNode(model=_StubModel(), context=ctx)
    robot = MockRobot(context=ctx, parameter_overrides=[Parameter('trip_duration_sec', 0.25)])
    subtitle = SubtitleNode(context=ctx)
    client_node = WsNode('e2e_client', context=ctx)

    captions: list[Subtitle] = []
    states: list[NavigationState] = []
    client_node.create_subscription(Subtitle, '/vr/subtitle', captions.append, 10)
    client_node.create_subscription(NavigationState, '/robot/navigation_state', states.append, 10)
    req_pub = client_node.create_publisher(UserRequest, '/guide/user_request', 10)
    scene_pub = client_node.create_publisher(SceneObservation, '/vlm/scene', 10)

    for node in (intent, robot, subtitle, client_node):
        executor.add_node(node)

    stop_spin = threading.Event()

    def spin_loop() -> None:
        while not stop_spin.is_set():
            executor.spin_once(timeout_sec=0.02)

    spinner = threading.Thread(target=spin_loop, daemon=True)
    spinner.start()

    try:
        deadline = time.monotonic() + 5.0
        while not (intent.controller._robot_ready() and intent.navigation.server_is_ready()):
            assert time.monotonic() < deadline, 'Stack failed to become ready'
            time.sleep(0.02)

        probe_proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / 'tools' / 'robot_vm_link_probe.py'),
                '--ws-url', ws_url,
                '--samples', '3',
                '--warmup-sec', '0.1',
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert probe_proc.returncode == 0, probe_proc.stderr or probe_proc.stdout
        probe_report = json.loads(probe_proc.stdout)
        assert probe_report['status'] == 'OK'
        assert probe_report['samples_completed'] == 3
        assert probe_report['navigation_state_publishers'] >= 1

        assert cli.main(['param', 'set', '/subtitle_node', 'subtitle_mode', 'friendly', '--ws-url', ws_url]) == 0
        deadline = time.monotonic() + 3.0
        while subtitle._subtitle_mode != 'friendly' and time.monotonic() < deadline:
            time.sleep(0.02)
        assert subtitle._subtitle_mode == 'friendly'

        req_pub.publish(UserRequest(request_id='e2e-req-1', session_id='s1', text='ไปจุด A'))
        deadline = time.monotonic() + 5.0
        while not any(s.request_id == 'e2e-req-1' and s.phase == 'ARRIVED' for s in states):
            assert time.monotonic() < deadline, 'Navigation did not arrive'
            time.sleep(0.02)
        assert any('จุด A' in c.text for c in captions)

        now_msg = client_node.get_clock().now().to_msg()
        scene_pub.publish(SceneObservation(
            header=Header(stamp=now_msg, frame_id='cam'),
            observation_id='obs-e2e-1',
            generated_at=now_msg,
            description='มีคนยืนด้านหน้า',
        ))
        deadline = time.monotonic() + 5.0
        while not any(c.text == 'มีคนยืนด้านหน้า' for c in captions):
            assert time.monotonic() < deadline, 'Scene subtitle did not appear'
            time.sleep(0.02)
    finally:
        stop_spin.set()
        spinner.join(timeout=2.0)
        intent.close()
        robot.close()
        for node in (intent, robot, subtitle, client_node):
            executor.remove_node(node)
            node.destroy_node()
        executor.shutdown()
        ctx.shutdown()
        hub.stop()


def test_run_stack_subprocess_starts_hub_mock_robot_and_probe(tmp_path):
    """Verify run_stack.py boots cross-platform child processes and shuts down cleanly."""
    port = _free_port()
    ws_url = f'ws://127.0.0.1:{port}'
    log_path = tmp_path / 'run_stack.log'
    popen_kwargs = {}
    if sys.platform == 'win32':
        popen_kwargs['creationflags'] = subprocess.CREATE_NEW_PROCESS_GROUP
    with log_path.open('w', encoding='utf-8') as log_file:
        stack = subprocess.Popen(
            [
                sys.executable,
                str(REPO_ROOT / 'run_stack.py'),
                '--host', '127.0.0.1',
                '--port', str(port),
                '--components', 'hub,mock_robot,subtitle',
                '--subtitle-mode', 'friendly',
            ],
            stdout=log_file,
            stderr=subprocess.STDOUT,
            **popen_kwargs,
        )
        try:
            _wait_for_port(port)
            deadline = time.monotonic() + 12.0
            probe = None
            while time.monotonic() < deadline:
                probe = subprocess.run(
                    [
                        sys.executable,
                        str(REPO_ROOT / 'tools' / 'robot_vm_link_probe.py'),
                        '--ws-url', ws_url,
                        '--samples', '2',
                        '--warmup-sec', '0.1',
                        '--timeout', '2.0',
                    ],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                if probe.returncode == 0:
                    break
                time.sleep(0.1)
            assert probe is not None and probe.returncode == 0, (
                f'probe={probe.stdout if probe else None}\n'
                f'err={probe.stderr if probe else None}\n'
                f'stack_log={log_path.read_text(encoding="utf-8")}'
            )
            assert json.loads(probe.stdout)['status'] == 'OK'
        finally:
            if sys.platform == 'win32':
                stack.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                stack.terminate()
            try:
                stack.wait(timeout=5)
            except subprocess.TimeoutExpired:
                stack.kill()
                stack.wait(timeout=3)
