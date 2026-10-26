#!/usr/bin/env bash
set -eo pipefail

source /opt/ros/jazzy/setup.bash
set -u
test_domain=179

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
runtime_dir="$(mktemp -d)"
export XDG_RUNTIME_DIR="$runtime_dir"
export ROS_DOMAIN_ID="$test_domain"
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export FASTDDS_BUILTIN_TRANSPORTS=UDPv4
unset ROS_LOCALHOST_ONLY ROS_STATIC_PEERS ROS_DISCOVERY_SERVER
unset FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_DEFAULT_PROFILES_FILE

if ! python3 - "$repo_root/ros_daemon_lifecycle.py" <<'PY'
import importlib.util
import sys
spec = importlib.util.spec_from_file_location('daemon_lifecycle', sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
if module.daemon_port_occupied():
    raise SystemExit('Refusing to touch an already occupied test domain daemon port')
PY
then
    exit 2
fi

python3 "$repo_root/ros_daemon_lifecycle.py"
cleanup() {
    timeout 8s ros2 daemon stop >/dev/null 2>&1 || true
    rm -rf -- "$runtime_dir"
}
trap cleanup EXIT

timeout 8s ros2 topic list >/dev/null
timeout 8s ros2 action list >/dev/null
second_run="$(python3 "$repo_root/ros_daemon_lifecycle.py")"
[[ "$second_run" == *'[DAEMON] Reusing ROS CLI daemon'* ]]
printf '%s\n' 'Isolated-domain daemon start, CLI probes, and reuse passed.'
