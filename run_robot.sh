#!/usr/bin/env bash
# Start intent and subtitles on the real Robot ROS profile.
set -eo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ "${1:-}" == --help || "${1:-}" == -h || $# -gt 1 ]]; then
    echo "Usage: bash $0 [current-robot-vm-ip]"
    echo 'Starts intent_node and subtitle_node. Ctrl+C stops both.'
    echo 'Optional: TURTLEBOT_CLOCK_SKEW_SEC=0.6 (default 0.15).'
    [[ $# -le 1 ]]
    exit
fi
if [[ $# == 1 ]]; then
    export TURTLEBOT_ROBOT_IP="$1"
fi
# Node startup does not need the ROS CLI daemon.
export TURTLEBOT_START_ROS_DAEMON=0
source "${SCRIPT_DIR}/setup_demo_auto_ip.sh" robot
echo "[Robot LLM] Domain=${ROS_DOMAIN_ID}, Server=${ROS_DISCOVERY_SERVER}"

pids=()
cleanup() {
    local pid
    for pid in "${pids[@]}"; do
        kill -TERM -- "-${pid}" 2>/dev/null || true
    done
    wait 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Each ros2 CLI and its node share a process group for cleanup.
setsid ros2 run agent_pkg intent_node --ros-args \
    -p "clock_skew_sec:=${TURTLEBOT_CLOCK_SKEW_SEC:-0.15}" &
pids+=("$!")
setsid ros2 run agent_pkg subtitle_node &
pids+=("$!")

status=0
wait -n "${pids[@]}" || status=$?
echo "[Robot LLM] A node stopped (status ${status}); stopping the other node."
exit "${status}"
