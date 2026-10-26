import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'ros_daemon_lifecycle', ROOT / 'ros_daemon_lifecycle.py')
daemon = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(daemon)


class DaemonLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.tempdir.name)
        self.domain = 179
        self.env_patcher = patch.dict('os.environ', {'ROS_DOMAIN_ID': str(self.domain)})
        self.env_patcher.start()
        self.addCleanup(self.env_patcher.stop)
        self.patcher = patch.multiple(
            daemon,
            state_directory=lambda: self.state_dir,
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.addCleanup(self.tempdir.cleanup)
        self.fingerprint = daemon.config_fingerprint()
        self.state_file = self.state_dir / f'daemon-{self.domain}.json'
        self.daemon_name = f'_ros2cli_daemon_{self.domain}_' + 'a' * 32

    def test_absent_port_starts_without_rpc_and_persists_identity(self):
        with patch.object(daemon, 'daemon_port_occupied', return_value=False), \
                patch.object(daemon, 'probe_daemon') as probe, \
                patch.object(daemon, 'start_daemon', return_value=(self.daemon_name, True)) as start:
            daemon.ensure_daemon()

        start.assert_called_once_with()
        probe.assert_not_called()
        self.assertEqual(json.loads(self.state_file.read_text()), {
            'daemon_name': self.daemon_name, 'fingerprint': self.fingerprint})

    def test_matching_daemon_is_reused_without_restart(self):
        self.state_file.write_text(json.dumps({
            'daemon_name': self.daemon_name, 'fingerprint': self.fingerprint}))
        with patch.object(daemon, 'daemon_port_occupied', return_value=True), \
                patch.object(daemon, 'probe_daemon', return_value=self.daemon_name), \
                patch.object(daemon, 'start_daemon') as start:
            daemon.ensure_daemon()
        start.assert_not_called()

    def test_changed_config_shuts_down_recognized_daemon_then_restarts(self):
        self.state_file.write_text(json.dumps({
            'daemon_name': self.daemon_name, 'fingerprint': 'old-config'}))

        class FakeSystem:
            shutdown = unittest.mock.Mock()

        class FakeProxy:
            system = FakeSystem()
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

        with patch.object(daemon, 'daemon_port_occupied', side_effect=[True, False]), \
                patch.object(daemon, 'probe_daemon', return_value=self.daemon_name), \
                patch.object(daemon, 'daemon_url', return_value=('url', self.domain)), \
                patch.object(daemon, 'ServerProxy', return_value=FakeProxy()), \
                patch.object(daemon, 'start_daemon', return_value=(self.daemon_name, True)) as start:
            daemon.ensure_daemon()

        FakeSystem.shutdown.assert_called_once_with()
        start.assert_called_once_with()
        self.assertEqual(json.loads(self.state_file.read_text())['fingerprint'], self.fingerprint)

    def test_unrecognized_endpoint_fails_without_shutdown_or_start(self):
        with patch.object(daemon, 'daemon_port_occupied', return_value=True), \
                patch.object(daemon, 'probe_daemon', side_effect=RuntimeError('unknown endpoint')), \
                patch.object(daemon, 'start_daemon') as start:
            with self.assertRaisesRegex(RuntimeError, 'unknown endpoint'):
                daemon.ensure_daemon()
        start.assert_not_called()

    def test_daemon_transport_has_finite_socket_timeout(self):
        connection = daemon.BoundedTransport().make_connection('127.0.0.1')
        self.assertEqual(connection.timeout, daemon.RPC_TIMEOUT)

    def test_profile_contents_change_configuration_fingerprint(self):
        profile = self.state_dir / 'profile.xml'
        profile.write_text('<profiles>one</profiles>')
        with patch.dict('os.environ', {
                'ROS_DOMAIN_ID': str(self.domain),
                'FASTDDS_DEFAULT_PROFILES_FILE': str(profile),
                'ROS_LOG_DIR': '/tmp/log-a',
                'ROS_DISCOVERY_SERVER': '192.0.2.1:11811',
                'ROS_PROFILE': 'one'}):
            original = daemon.config_fingerprint()
            with patch.dict('os.environ', {'ROS_PROFILE': 'two'}):
                alias_changed = daemon.config_fingerprint()
            profile.write_text('<profiles>two</profiles>')
            changed = daemon.config_fingerprint()
            with patch.dict('os.environ', {'ROS_DISCOVERY_SERVER': '192.0.2.2:11811'}):
                server_changed = daemon.config_fingerprint()
        self.assertEqual(original, alias_changed)
        self.assertNotEqual(original, changed)
        self.assertNotEqual(original, server_changed)


class SetupScriptTests(unittest.TestCase):
    def test_network_setup_prefix_is_unchanged(self):
        script = (ROOT / 'setup_demo_auto_ip.sh').read_bytes()
        prefix = script.split(b'    # Reuse a daemon with the same effective ROS/DDS configuration', 1)[0]
        self.assertEqual(
            hashlib.sha256(prefix).hexdigest(),
            '374e71301c9d640cb9dae7aabc7ef9082cfde4c49778604c17348654293f4231')

    def test_daemon_starts_by_default_and_zero_is_escape(self):
        script = (ROOT / 'setup_demo_auto_ip.sh').read_text()
        self.assertIn('TURTLEBOT_START_ROS_DAEMON:-1', script)
        self.assertIn('!= 0', script)
        self.assertNotIn('ros2 daemon stop', script)


if __name__ == '__main__':
    unittest.main()
