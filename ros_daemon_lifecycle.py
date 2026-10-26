#!/usr/bin/env python3
"""Start or reuse the ROS CLI daemon for this shell's ROS/DDS configuration."""

import fcntl
import errno
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from xmlrpc.client import Error as XMLRPCError
from xmlrpc.client import ServerProxy, Transport


RPC_TIMEOUT = 1.0
START_TIMEOUT = 12
SHUTDOWN_TIMEOUT = 5
LOCK_TIMEOUT = 5


class BoundedTransport(Transport):
    def make_connection(self, host):
        return http.client.HTTPConnection(host, timeout=RPC_TIMEOUT)


class UnresponsiveDaemonError(RuntimeError):
    pass


def state_directory():
    runtime_dir = os.environ.get('XDG_RUNTIME_DIR')
    base = Path(runtime_dir) if runtime_dir else Path.home() / '.cache'
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    base_info = base.stat()
    if (base_info.st_uid != os.getuid() or
            (base_info.st_mode & 0o022 and not base_info.st_mode & 0o1000)):
        raise RuntimeError(f'Unsafe daemon state parent directory: {base}')
    path = base / 'turtlebot-llm-ros-daemon'
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    if info.st_uid != os.getuid() or not path.is_dir():
        raise RuntimeError(f'Unsafe daemon state directory ownership: {path}')
    path.chmod(0o700)
    return path


def config_fingerprint():
    network_variables = {
        'ROS_DOMAIN_ID', 'ROS_AUTOMATIC_DISCOVERY_RANGE', 'ROS_LOCALHOST_ONLY',
        'ROS_STATIC_PEERS', 'ROS_DISCOVERY_SERVER', 'ROS_SUPER_CLIENT',
    }
    values = {
        key: value for key, value in os.environ.items()
        if key in network_variables or key.startswith(
            ('ROS_SECURITY_', 'RMW_', 'FASTDDS_', 'FASTRTPS_'))
    }
    profile_hashes = {}
    for key in ('FASTRTPS_DEFAULT_PROFILES_FILE', 'FASTDDS_DEFAULT_PROFILES_FILE'):
        profile = values.get(key)
        if profile and Path(profile).is_file():
            profile_hashes[key] = hashlib.sha256(Path(profile).read_bytes()).hexdigest()
    payload = json.dumps(
        {'environment': values, 'profiles': profile_hashes}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def daemon_url():
    domain = int(os.environ.get('ROS_DOMAIN_ID', '0'))
    return f'http://127.0.0.1:{11511 + domain}/ros2cli/', domain


def daemon_port_occupied():
    _, domain = daemon_url()
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind(('127.0.0.1', 11511 + domain))
        return False
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            return True
        raise RuntimeError(f'Cannot check ROS daemon port: {error}') from error
    finally:
        listener.close()


def probe_daemon():
    url, domain = daemon_url()
    try:
        with ServerProxy(url, allow_none=True, transport=BoundedTransport()) as proxy:
            methods = set(proxy.system.listMethods())
            name = proxy.get_name()
    except ConnectionRefusedError:
        return None
    except (OSError, TimeoutError) as error:
        raise UnresponsiveDaemonError(
            f'ROS daemon endpoint did not respond within {RPC_TIMEOUT:g}s') from error
    except XMLRPCError as error:
        raise RuntimeError('ROS daemon endpoint returned an invalid XML-RPC response; leaving it untouched') from error
    expected_name = rf'^_ros2cli_daemon_{domain}_[0-9a-f]{{32}}$'
    required = {'get_name', 'get_namespace', 'get_node_names_and_namespaces',
                'get_topic_names_and_types', 'get_action_names_and_types',
                'system.shutdown'}
    if not re.fullmatch(expected_name, name) or not required <= methods:
        raise RuntimeError(
            f'Port for ROS domain {domain} is occupied by an unknown or incompatible service; '
            'leaving it untouched')
    return name


def wait_for_absent():
    deadline = time.monotonic() + SHUTDOWN_TIMEOUT
    while time.monotonic() < deadline:
        if not daemon_port_occupied():
            return
        time.sleep(0.1)
    raise RuntimeError('Timed out waiting for the previous ROS CLI daemon to stop')


def save_state(directory, state_file, name, fingerprint):
    with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', dir=directory, delete=False) as handle:
        json.dump({'daemon_name': name, 'fingerprint': fingerprint}, handle)
        handle.write('\n')
        temp_path = Path(handle.name)
    temp_path.chmod(0o600)
    temp_path.replace(state_file)


def start_daemon():
    try:
        result = subprocess.run(
            ['timeout', f'{START_TIMEOUT}s', 'ros2', 'daemon', 'start'],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=START_TIMEOUT + 1)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        detail = getattr(error, 'stderr', '') or str(error)
        raise RuntimeError(f'Could not start ROS CLI daemon: {detail.strip()}') from error

    started = 'The daemon has been started' in result.stdout
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            name = probe_daemon()
        except UnresponsiveDaemonError:
            if not started:
                raise
            time.sleep(0.1)
            continue
        if name is not None:
            return name, started
        time.sleep(0.1)
    raise RuntimeError('ROS CLI daemon start returned, but its XML-RPC endpoint did not become ready')


def ensure_daemon():
    domain = int(os.environ.get('ROS_DOMAIN_ID', '0'))
    fingerprint = config_fingerprint()
    directory = state_directory()
    state_file = directory / f'daemon-{domain}.json'
    lock_file = directory / f'daemon-{domain}.lock'
    with lock_file.open('a') as lock:
        deadline = time.monotonic() + LOCK_TIMEOUT
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise RuntimeError(f'Timed out waiting for daemon lifecycle lock: {lock_file}')
                time.sleep(0.05)

        try:
            name = None
            if not daemon_port_occupied():
                print(f'[DAEMON] Starting ROS CLI daemon for domain {domain}')
                name, started = start_daemon()
                if not started:
                    print(f'[DAEMON] A ROS CLI daemon appeared during startup: {name}')
                else:
                    save_state(directory, state_file, name, fingerprint)
                    print(f'[DAEMON] Ready: {name}')
                    return
            else:
                name = probe_daemon()
                if name is None:
                    raise RuntimeError('ROS daemon port became unavailable during lifecycle check')
            try:
                state = json.loads(state_file.read_text())
            except (FileNotFoundError, json.JSONDecodeError):
                state = {}
            if state.get('daemon_name') == name and state.get('fingerprint') == fingerprint:
                print(f'[DAEMON] Reusing ROS CLI daemon {name}')
                return
            print(f'[DAEMON] Reconfiguring ROS CLI daemon {name}')
            url, _ = daemon_url()
            with ServerProxy(url, allow_none=True, transport=BoundedTransport()) as proxy:
                proxy.system.shutdown()
            wait_for_absent()
            name, started = start_daemon()
            if not started:
                raise RuntimeError('A ROS CLI daemon took the port during reconfiguration; leaving it untouched')

            save_state(directory, state_file, name, fingerprint)
            print(f'[DAEMON] Ready: {name}')
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


if __name__ == '__main__':
    try:
        ensure_daemon()
    except (OSError, RuntimeError, ValueError) as error:
        print(f'[ERROR] {error}', file=sys.stderr)
        sys.exit(1)
