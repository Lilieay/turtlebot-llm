#!/usr/bin/env bash
# Source this file in every ROS terminal. Does not start nodes or a daemon.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    echo 'Use: source ./setup_tailscale_ros.sh [VM_TAILSCALE_IP]' >&2
    exit 1
fi
_turtlebot_tailscale_setup() {
    local root server environment required
    root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
    # run_booth.sh passes its robot profile name to the shared setup.
    server="${1:-${TURTLEBOT_TAILSCALE_SERVER_IP:-100.127.193.83}}"
    if [[ "$server" == robot ]]; then
        server="${TURTLEBOT_TAILSCALE_SERVER_IP:-100.127.193.83}"
    fi
    for required in /opt/ros/jazzy/setup.bash "$root/install-colcon/setup.bash" "$root/.venv/bin/activate"; do
        if [[ ! -r "$required" ]]; then
            echo "[ERROR] Missing setup: $required" >&2
            return 1
        fi
    done
    environment="$(python3 "$root/tools/tailscale/tb3_network.py" llm --server "$server")" || return 1
    source /opt/ros/jazzy/setup.bash || return 1
    source "$root/install-colcon/setup.bash" || return 1
    source "$root/.venv/bin/activate" || return 1
    export PYTHONPATH="$root/.venv/lib/python3.12/site-packages${PYTHONPATH:+:$PYTHONPATH}"
    eval "$environment"
    unset ROS_STATIC_PEERS
    export TURTLEBOT_TAILSCALE_SERVER_IP="$server"
    export TURTLEBOT_ROBOT_IP="$server"
    export TURTLEBOT_FASTDDS_PROFILE="$FASTRTPS_DEFAULT_PROFILES_FILE"
    echo "[OK] Tailscale ROS: domain=$ROS_DOMAIN_ID server=$ROS_DISCOVERY_SERVER"
    echo "[OK] DDS profile: $FASTRTPS_DEFAULT_PROFILES_FILE"
}
if _turtlebot_tailscale_setup "$@"; then
    unset -f _turtlebot_tailscale_setup
else
    unset -f _turtlebot_tailscale_setup
    return 1
fi
