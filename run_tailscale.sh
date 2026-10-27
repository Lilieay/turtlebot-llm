#!/usr/bin/env bash
set -eo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ $# -lt 1 || $# -gt 2 || "$1" != intent && "$1" != subtitle ]]; then
    echo "Usage: bash $0 {intent|subtitle} [VM_TAILSCALE_IP]" >&2
    exit 1
fi
component="$1"
source "$SCRIPT_DIR/setup_tailscale_ros.sh" "${2:-${TURTLEBOT_TAILSCALE_SERVER_IP:-100.127.193.83}}"
if [[ "$component" == intent ]]; then
    exec ros2 run agent_pkg intent_node --ros-args \
        -p "clock_skew_sec:=${TURTLEBOT_CLOCK_SKEW_SEC:-0.6}"
fi
exec ros2 run agent_pkg subtitle_node
