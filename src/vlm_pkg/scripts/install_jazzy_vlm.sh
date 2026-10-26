#!/usr/bin/env bash
# Install from official Ubuntu/ROS repositories and build only the VLM workspace.
set -euo pipefail

CHECK_ONLY=false
ROS_META_PACKAGE=ros-jazzy-ros-base
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_DIR="$(cd -- "$SCRIPT_DIR/../../.." && pwd)"
while (($#)); do
    case "$1" in
        --check-only) CHECK_ONLY=true; shift ;;
        --desktop) ROS_META_PACKAGE=ros-jazzy-desktop; shift ;;
        --workspace)
            if (($# < 2)); then echo '--workspace requires a directory' >&2; exit 2; fi
            WORKSPACE_DIR="$2"; shift 2 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done

if [[ "$(uname -s)" != Linux || ! -f /etc/os-release ]]; then
    echo 'Run this script INSIDE Ubuntu 24.04, not in macOS Terminal.' >&2
    exit 1
fi
# Standard OS metadata, not a downloaded shell script.
source /etc/os-release
if [[ "${ID:-}" != ubuntu || "${VERSION_ID:-}" != 24.04 ]]; then
    echo "ROS 2 Jazzy requires Ubuntu 24.04 for this setup; found ${PRETTY_NAME:-unknown}." >&2
    echo 'No packages or repositories have been changed.' >&2
    exit 1
fi
ARCH="$(dpkg --print-architecture)"
if [[ "$ARCH" != arm64 && "$ARCH" != amd64 ]]; then
    echo "Unsupported architecture: $ARCH" >&2
    exit 1
fi
for PACKAGE in ai_interfaces vlm_pkg; do
    if [[ ! -f "$WORKSPACE_DIR/src/$PACKAGE/package.xml" ]]; then
        echo "Missing source package: $WORKSPACE_DIR/src/$PACKAGE" >&2
        exit 1
    fi
done
printf 'OS: %s\nArchitecture: %s\nWorkspace: %s\n' "$PRETTY_NAME" "$ARCH" "$WORKSPACE_DIR"
if "$CHECK_ONLY"; then
    if [[ -f /opt/ros/jazzy/setup.bash ]]; then
        echo 'ROS 2 Jazzy is already present.'
    else
        echo 'ROS 2 Jazzy needs to be installed.'
    fi
    exit 0
fi

# Authentication is performed interactively in the guest, without storing a password.
SUDO=()
if [[ "$(id -u)" != 0 ]]; then
    sudo -v
    SUDO=(sudo)
fi
export LANG=C.UTF-8
# Keep guest-agent connections alive; reboot after setup if packages require it.
export NEEDRESTART_SUSPEND=1
"${SUDO[@]}" apt-get update
"${SUDO[@]}" apt-get install -y ca-certificates curl python3 software-properties-common
"${SUDO[@]}" add-apt-repository -y universe
if ! dpkg-query -W -f='${Status}' ros2-apt-source 2>/dev/null | grep -q 'install ok installed'; then
    ROS_SETUP_TMP="$(mktemp -d)"
    trap 'if [[ -n "${ROS_SETUP_TMP:-}" ]]; then rm -rf -- "$ROS_SETUP_TMP"; fi' EXIT
    curl --fail --location --silent --show-error --proto '=https' \
        https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest \
        --output "$ROS_SETUP_TMP/release.json"
    ROS_SOURCE_VERSION="$(python3 - "$ROS_SETUP_TMP/release.json" <<'PY'
import json
import re
import sys
with open(sys.argv[1], encoding='utf-8') as handle:
    version = json.load(handle)['tag_name']
if not re.fullmatch(r'[A-Za-z0-9._-]+', version):
    raise SystemExit('Unexpected ROS repository package version')
print(version)
PY
)"
    curl --fail --location --silent --show-error --proto '=https' \
        "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${ROS_SOURCE_VERSION}/ros2-apt-source_${ROS_SOURCE_VERSION}.noble_all.deb" \
        --output "$ROS_SETUP_TMP/ros2-apt-source.deb"
    "${SUDO[@]}" dpkg -i "$ROS_SETUP_TMP/ros2-apt-source.deb"
fi
"${SUDO[@]}" apt-get update
"${SUDO[@]}" apt-get install -y \
    "$ROS_META_PACKAGE" ros-dev-tools ros-jazzy-cv-bridge \
    python3-opencv python3-requests python3-dotenv python3-numpy python3-pytest
if [[ ! -f /etc/ros/rosdep/sources.list.d/20-default.list ]]; then
    "${SUDO[@]}" rosdep init
fi
rosdep update --rosdistro jazzy
# ROS setup files can refer to unset environment variables.
set +u
source /opt/ros/jazzy/setup.bash
set -u
rosdep install --from-paths "$WORKSPACE_DIR/src/ai_interfaces" \
    "$WORKSPACE_DIR/src/vlm_pkg" --ignore-src --rosdistro jazzy -r -y
cd -- "$WORKSPACE_DIR"
colcon build --packages-select ai_interfaces vlm_pkg --event-handlers console_direct+
set +u
source install/setup.bash
set -u
# Run transport checks on this VM only, even if a robot profile was sourced.
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID=83
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export FASTDDS_BUILTIN_TRANSPORTS=UDPv4
export ROS_LOG_DIR="$WORKSPACE_DIR/log/ros"
mkdir -p -- "$ROS_LOG_DIR"
unset ROS_DISCOVERY_SERVER ROS_SUPER_CLIENT ROS_LOCALHOST_ONLY ROS_STATIC_PEERS
unset FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_DEFAULT_PROFILES_FILE
colcon test --packages-select vlm_pkg --event-handlers console_direct+
colcon test-result --verbose
printf '\nROS 2 Jazzy and VLM built. Configure the private .env in this guest.\n'
printf 'Source /opt/ros/jazzy/setup.bash and install/setup.bash in each new terminal.\n'
printf 'Network discovery and the team ROS_DOMAIN_ID must be configured separately.\n'
