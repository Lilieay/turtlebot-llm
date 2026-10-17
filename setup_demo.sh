#!/usr/bin/env bash
# Source this file so the demo environment stays in the calling shell.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    echo 'Use: source /path/to/turtlebot-llm/setup_demo.sh' >&2
    exit 1
fi

_turtlebot_demo_setup() {
    local demo_root setup_file demo_packages profile fastdds_profile discovery_server
    profile="${1:-local}"
    if [[ "$profile" != local && "$profile" != robot ]]; then
        echo "Unknown ROS profile '$profile'. Use 'local' or 'robot'." >&2
        return 2
    fi
    if [[ "$profile" == robot ]]; then
        fastdds_profile="${TURTLEBOT_FASTDDS_PROFILE:-}"
        discovery_server="${TURTLEBOT_DISCOVERY_SERVER:-192.168.1.17:11811}"
        if [[ -z "$fastdds_profile" || ! -r "$fastdds_profile" ]]; then
            echo 'Set TURTLEBOT_FASTDDS_PROFILE to a readable SUPER_CLIENT XML file.' >&2
            return 1
        fi
        if ! python3 -c 'import sys, xml.etree.ElementTree as ET; root = ET.parse(sys.argv[1]).getroot(); sys.exit(0 if "SUPER_CLIENT" in " ".join(root.itertext()) else 1)' "$fastdds_profile"; then
            echo "Invalid Fast DDS XML or SUPER_CLIENT profile: $fastdds_profile" >&2
            return 1
        fi
    fi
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
    export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
    unset ROS_LOCALHOST_ONLY ROS_STATIC_PEERS ROS_DISCOVERY_SERVER
    unset FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_DEFAULT_PROFILES_FILE
    if [[ "$profile" == local ]]; then
        export ROS_DOMAIN_ID=83
        export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
        export FASTDDS_BUILTIN_TRANSPORTS=UDPv4
    else
        export ROS_DOMAIN_ID=30
        export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
        export ROS_DISCOVERY_SERVER="$discovery_server"
        export FASTRTPS_DEFAULT_PROFILES_FILE="$fastdds_profile"
        export FASTDDS_DEFAULT_PROFILES_FILE="$fastdds_profile"
        unset FASTDDS_BUILTIN_TRANSPORTS
    fi

    # Start by binding the port before CLI probes a closed localhost port on WSL.
    if [[ "${TURTLEBOT_START_ROS_DAEMON:-1}" != 0 ]]; then
        if ! timeout 12s ros2 daemon start >/dev/null; then
            echo "Could not start ROS CLI daemon for domain $ROS_DOMAIN_ID." >&2
            return 1
        fi
    fi
}

if _turtlebot_demo_setup "${1:-local}"; then
    unset -f _turtlebot_demo_setup
else
    unset -f _turtlebot_demo_setup
    return 1
fi
