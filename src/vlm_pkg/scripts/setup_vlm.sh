#!/usr/bin/env bash
# Source this helper; defaults match the workspace's setup_demo.sh profiles.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    echo 'Use: source src/vlm_pkg/scripts/setup_vlm.sh [local|robot]' >&2
    exit 1
fi

_vlm_setup() {
    local profile workspace domain setup_file
    profile="${1:-local}"
    case "$profile" in
        local) domain="${VLM_ROS_DOMAIN_ID:-83}" ;;
        robot) domain="${VLM_ROS_DOMAIN_ID:-30}" ;;
        *) echo 'Choose local or robot.' >&2; return 2 ;;
    esac
    if [[ ! "$domain" =~ ^[0-9]+$ ]] || (( 10#$domain > 232 )); then
        echo 'VLM_ROS_DOMAIN_ID must be an integer from 0 to 232.' >&2
        return 2
    fi
    if [[ "$profile" == robot && -n "${TURTLEBOT_FASTDDS_PROFILE:-}" ]]; then
        if [[ ! -r "$TURTLEBOT_FASTDDS_PROFILE" ]]; then
            echo 'TURTLEBOT_FASTDDS_PROFILE is not readable.' >&2
            return 1
        fi
        if ! python3 -c 'import sys, xml.etree.ElementTree as ET; root = ET.parse(sys.argv[1]).getroot(); sys.exit(0 if "SUPER_CLIENT" in " ".join(root.itertext()) else 1)' "$TURTLEBOT_FASTDDS_PROFILE"; then
            echo 'The optional Fast DDS profile must configure SUPER_CLIENT.' >&2
            return 1
        fi
    fi
    workspace="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)" || return 1
    for setup_file in /opt/ros/jazzy/setup.bash "$workspace/install/setup.bash"; do
        if [[ ! -f "$setup_file" ]]; then
            echo "Missing $setup_file; install ROS and build VLM first." >&2
            return 1
        fi
    done
    source /opt/ros/jazzy/setup.bash || return 1
    source "$workspace/install/setup.bash" || return 1
    export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
    export ROS_DOMAIN_ID="$domain"
    unset ROS_LOCALHOST_ONLY ROS_STATIC_PEERS ROS_DISCOVERY_SERVER ROS_SUPER_CLIENT
    unset FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_DEFAULT_PROFILES_FILE
    if [[ "$profile" == local ]]; then
        export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
        export FASTDDS_BUILTIN_TRANSPORTS=UDPv4
    else
        export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
        export ROS_DISCOVERY_SERVER="${TURTLEBOT_DISCOVERY_SERVER:-192.168.1.17:11811}"
        # Fast DDS supports promoting the SIMPLE default participant via these
        # two variables; unlike setup_demo.sh this does not require a custom XML.
        export ROS_SUPER_CLIENT=TRUE
        unset FASTDDS_BUILTIN_TRANSPORTS
        if [[ -n "${TURTLEBOT_FASTDDS_PROFILE:-}" ]]; then
            export FASTRTPS_DEFAULT_PROFILES_FILE="$TURTLEBOT_FASTDDS_PROFILE"
            export FASTDDS_DEFAULT_PROFILES_FILE="$TURTLEBOT_FASTDDS_PROFILE"
        fi
    fi
    cd -- "$workspace" || return 1
    printf 'VLM profile=%s domain=%s middleware=%s\n' \
        "$profile" "$ROS_DOMAIN_ID" "$RMW_IMPLEMENTATION"
    if [[ "$profile" == robot ]]; then
        printf 'Discovery server: %s (network reachability must be verified)\n' \
            "$ROS_DISCOVERY_SERVER"
    fi
}

if _vlm_setup "${1:-local}"; then
    unset -f _vlm_setup
else
    unset -f _vlm_setup
    return 1
fi
