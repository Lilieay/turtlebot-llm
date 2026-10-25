#!/usr/bin/env bash
# TurtleBot LLM: source this file to configure the current shell.
# Usage:
#   source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
#   source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
# Auto IP requires the Robot VM's .local hostname to resolve from WSL.
# If name resolution is unavailable, explicitly set TURTLEBOT_ROBOT_IP first.

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    echo 'Please source this script: source /path/to/turtlebot-llm/setup_demo_auto_ip.sh robot' >&2
    exit 1
fi

_turtlebot_demo_setup() {
    local mode demo_root setup_file demo_packages robot_host robot_ip profile_file
    local discovery_server resolved_from requested_mode

    requested_mode="${1:-local}"
    mode="$requested_mode"
    if [[ "$mode" != local && "$mode" != robot ]]; then
        echo "[ERROR] Unknown profile: $mode (use local or robot)" >&2
        return 2
    fi

    demo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || return 1
    for setup_file in /opt/ros/jazzy/setup.bash \
        "$demo_root/install-colcon/setup.bash" \
        "$demo_root/.venv/bin/activate"; do
        if [[ ! -f "$setup_file" ]]; then
            echo "[ERROR] Missing setup file: $setup_file" >&2
            return 1
        fi
    done

    if [[ "$mode" == robot ]]; then
        robot_host="${TURTLEBOT_ROBOT_HOST:-gold-VMware-Virtual-Platform.local}"
        profile_file="${TURTLEBOT_FASTDDS_PROFILE:-$demo_root/config/super_client_configuration_file.xml}"
        if [[ ! -r "$profile_file" ]]; then
            echo "[ERROR] Cannot read Fast DDS XML: $profile_file" >&2
            return 1
        fi

        # An explicit IP is for networks without hostname/mDNS resolution.
        # Do NOT fall back to an old ROS_DISCOVERY_SERVER environment variable.
        if [[ -n "${TURTLEBOT_ROBOT_IP:-}" ]]; then
            robot_ip="$TURTLEBOT_ROBOT_IP"
            resolved_from='TURTLEBOT_ROBOT_IP (manual override)'
        else
            robot_ip="$(timeout 6s getent ahostsv4 "$robot_host" 2>/dev/null | awk '$2 == "STREAM" {print $1; exit}')"
            resolved_from="$robot_host (DNS/mDNS)"
        fi
        if [[ -z "$robot_ip" ]]; then
            echo "[ERROR] Could not resolve Robot VM hostname: $robot_host" >&2
            echo '[INFO] Auto IP needs hostname/mDNS resolution on this network.' >&2
            echo '[INFO] Temporary manual alternative:' >&2
            echo '       export TURTLEBOT_ROBOT_IP=10.208.101.194   # replace with CURRENT VM IP' >&2
            echo '       source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot' >&2
            return 1
        fi
        if ! python3 - "$robot_ip" <<'PY'
import ipaddress
import sys
try:
    ipaddress.IPv4Address(sys.argv[1])
except ipaddress.AddressValueError:
    sys.exit(1)
PY
        then
            echo "[ERROR] Invalid Robot VM IPv4 address: $robot_ip" >&2
            return 1
        fi

        # Validate known XML settings. Edit only the RemoteServer address.
        # Keep the original XML as a one-time .autoip.bak backup.
        if ! python3 - "$profile_file" "$robot_ip" <<'PY'
import os
import pathlib
import re
import shutil
import stat
import sys
import tempfile
import xml.etree.ElementTree as ET

profile = pathlib.Path(sys.argv[1]).expanduser()
ip = sys.argv[2]
raw = profile.read_text(encoding='utf-8')
root = ET.fromstring(raw)
local = lambda element: element.tag.split('}')[-1]
protos = [el.text.strip() for el in root.iter() if local(el) == 'discoveryProtocol' and el.text]
servers = [el for el in root.iter() if local(el) == 'RemoteServer']
if 'SUPER_CLIENT' not in protos or len(servers) != 1:
    raise SystemExit('[ERROR] XML requires SUPER_CLIENT and exactly one RemoteServer')
server = servers[0]
expected = '44.53.00.5f.45.50.52.4f.53.49.4d.41'
if server.get('prefix', '').lower() != expected.lower():
    raise SystemExit('[ERROR] XML RemoteServer GUID prefix differs from VM server ID 0')
addresses = [el for el in server.iter() if local(el) == 'address']
ports = [el for el in server.iter() if local(el) == 'port']
if len(addresses) != 1 or len(ports) != 1 or (ports[0].text or '').strip() != '11811':
    raise SystemExit('[ERROR] XML RemoteServer must have one address and port 11811')
old = (addresses[0].text or '').strip()
if old != ip:
    pattern = r'(<RemoteServer\b[^>]*>.*?<address>\s*)([^<]*?)(\s*</address>)'
    updated, count = re.subn(pattern, lambda m: m.group(1) + ip + m.group(3), raw,
                             count=1, flags=re.DOTALL)
    if count != 1:
        raise SystemExit('[ERROR] Could not safely locate RemoteServer <address> in XML')
    backup = profile.with_name(profile.name + '.autoip.bak')
    if not backup.exists():
        shutil.copy2(profile, backup)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                     dir=str(profile.parent), delete=False) as handle:
        temp_path = handle.name
        handle.write(updated)
    try:
        os.chmod(temp_path, stat.S_IMODE(profile.stat().st_mode))
        os.replace(temp_path, profile)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
    print(f'[XML] Updated RemoteServer IP: {old} -> {ip}')
else:
    print(f'[XML] RemoteServer IP already current: {ip}')
PY
        then
            echo '[ERROR] Failed to validate/update Fast DDS XML. ROS environment unchanged.' >&2
            return 1
        fi
        discovery_server="${robot_ip}:11811"
        echo "[NETWORK] Robot VM IP: $robot_ip (via $resolved_from)"
    fi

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

    if [[ "$mode" == local ]]; then
        export ROS_DOMAIN_ID=83
        export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
        export FASTDDS_BUILTIN_TRANSPORTS=UDPv4
        echo '[OK] Profile: local | ROS_DOMAIN_ID=83 | LOCALHOST'
    else
        export ROS_DOMAIN_ID=30
        export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
        export ROS_DISCOVERY_SERVER="$discovery_server"
        export FASTRTPS_DEFAULT_PROFILES_FILE="$profile_file"
        export FASTDDS_DEFAULT_PROFILES_FILE="$profile_file"
        unset FASTDDS_BUILTIN_TRANSPORTS
        echo "[OK] Profile: robot | ROS_DOMAIN_ID=30 | Server=$ROS_DISCOVERY_SERVER"
        echo "[OK] Fast DDS XML: $FASTRTPS_DEFAULT_PROFILES_FILE"
    fi

    # CLI daemon is disabled by default: use --no-daemon for topic checks.
    # Python rclpy ActionClient does not require ROS CLI daemon.
    # Explicit opt-in: TURTLEBOT_START_ROS_DAEMON=1
    if [[ "${TURTLEBOT_START_ROS_DAEMON:-0}" == 1 ]]; then
        timeout 6s ros2 daemon stop >/dev/null 2>&1 || true
        if ! timeout 12s ros2 daemon start >/dev/null 2>&1; then
            echo '[WARN] ROS CLI daemon did not start; use --no-daemon for topic checks.' >&2
        fi
    fi
    return 0
}

if _turtlebot_demo_setup "${1:-local}"; then
    unset -f _turtlebot_demo_setup
else
    unset -f _turtlebot_demo_setup
    return 1
fi
