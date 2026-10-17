#!/usr/bin/env bash
# Source this file so the demo environment stays in the calling shell.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    echo 'Use: source /path/to/turtlebot-llm/setup_demo.sh' >&2
    exit 1
fi

_turtlebot_demo_setup() {
    local demo_root setup_file demo_packages
    demo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || return 1
    for setup_file in /opt/ros/jazzy/setup.bash \
        "$demo_root/install-colcon/setup.bash" "$demo_root/.venv/bin/activate"; do
        if [[ ! -f "$setup_file" ]]; then
            echo "Missing setup file: $setup_file. See README.md." >&2
            return 1
        fi
    done

    cd -- "$demo_root" || return 1
    source /opt/ros/jazzy/setup.bash || return 1
    source "$demo_root/install-colcon/setup.bash" || return 1
    source "$demo_root/.venv/bin/activate" || return 1
    demo_packages="$demo_root/.venv/lib/python3.12/site-packages"
    case ":${PYTHONPATH:-}:" in
        *":$demo_packages:"*) ;;
        *) export PYTHONPATH="$demo_packages${PYTHONPATH:+:$PYTHONPATH}" ;;
    esac
    export ROS_DOMAIN_ID=83
    export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
    export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
    export FASTDDS_BUILTIN_TRANSPORTS=UDPv4
    unset ROS_LOCALHOST_ONLY ROS_STATIC_PEERS
}

if _turtlebot_demo_setup; then
    unset -f _turtlebot_demo_setup
else
    unset -f _turtlebot_demo_setup
    return 1
fi
