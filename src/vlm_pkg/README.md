# Qwen Cloud scene publisher

ROS 2 Jazzy node: Groq Qwen image input → `ai_interfaces/msg/SceneObservation`
on `/vlm/scene`. Descriptions are for subtitles; this node does not control motion.
Default model: `qwen/qwen3.8-27b` (Groq's replacement for retired Qwen3.6).

คู่มือภาษาไทยสำหรับทีมกล้อง/VLM/VR พร้อม flow, message contract, การตั้งค่า
และคำสั่งทดสอบ: [คู่มือเชื่อมกล้อง → VLM → VR](docs/VLM_INTEGRATION_TH.md)

On Ubuntu 24.04 with ROS 2 Jazzy, from the turtlebot-llm workspace:

```bash
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths src --ignore-src -r -y
colcon build --packages-select ai_interfaces vlm_pkg
source install/setup.bash
cp -n src/vlm_pkg/.env.example src/vlm_pkg/.env
# Edit src/vlm_pkg/.env and set GROQ_API_KEY to your own key.
```

Receive robot camera images (change the topic to the actual camera topic):

```bash
ros2 run vlm_pkg vlm_node --ros-args -p image_topic:=/camera/image_raw
```

Or use a USB/laptop webcam on the machine running the node:

```bash
ros2 run vlm_pkg vlm_node --ros-args -p use_webcam:=true -p camera_index:=0
```

In another terminal, after sourcing ROS and the built workspace:

```bash
ros2 topic echo /vlm/scene ai_interfaces/msg/SceneObservation
```

Both computers must build the same ai_interfaces package, use the same
ROS_DOMAIN_ID, and have network connectivity that permits ROS 2 discovery/data.
Use the ROS 2 environment on Ubuntu for these commands; the standalone Python
camera script on macOS does not provide rclpy or the built custom messages.

Parameters: image_topic, scene_topic, use_webcam, camera_index, camera_frame,
model, interval_sec (default 5 seconds after each completed analysis).
For ROS camera messages, the original image header is preserved. For a webcam,
the capture timestamp and configured camera_frame are used. generated_at is the
completion timestamp. Each published observation has a unique observation_id.

Only one cloud request runs at a time. New frames replace older waiting frames.
Failed requests publish no observation. Retry policy is detailed below.
Cloud requests have a 10-second connect timeout and 60-second read timeout;
shutdown waits for an in-flight request. Synchronize clocks across machines.

The node loads `src/vlm_pkg/.env` when launched from the workspace, or `.env`
from the current directory. Existing environment variables take precedence.
For another working directory, specify the file explicitly:

```bash
ros2 run vlm_pkg vlm_node --ros-args -p use_webcam:=true -p env_file:=/absolute/path/to/vlm_pkg/.env
```

`.env` is ignored by Git and is not included in package installation.
Only the placeholder `.env.example` is shared with teammates.

## Freshness and errors

`max_frame_age_sec` defaults to 30 seconds, measured from this node receiving or
capturing a frame. Frames waiting too long and results that age out during cloud
inference are discarded. Original ROS capture timestamps remain unchanged;
remote cameras must supply accurate timestamps and receivers should also check
source age. A camera that repeatedly republishes old pixels with new headers
cannot be detected by this check.

After a successful result, the node waits `interval_sec` (default 5 seconds).
HTTP 429 and server failures wait at least 60 seconds and honor a longer
`Retry-After` value. Invalid credentials/model/request errors stop new cloud
requests until configuration is fixed and the node is restarted. Failed or
incomplete responses never produce an observation. Camera read failures are
logged at most once per 10 seconds.

## Testing

From this package directory, with pytest, python-dotenv, requests, OpenCV and
NumPy installed, run the tests that can execute without ROS:

```bash
PYTHONPATH=. python3 -m pytest -q test/test_cloud.py test/test_config.py test/test_node_unit.py test/test_ros_integration.py
```

The ROS integration test skips when rclpy is absent. On a built and sourced
Jazzy workspace it uses real ROS pub/sub with a synthetic image and a mocked
cloud response; it does not consume API quota. Unit tests replace ROS APIs
with isolated test doubles and never load the user's key.

On Ubuntu, run the full ROS package test suite from the workspace:

```bash
colcon test --packages-select vlm_pkg --event-handlers console_direct+
colcon test-result --verbose
```

To make one real Groq request with a synthetic red rectangle and blue circle
(no camera image uploaded), run from the workspace:

```bash
python3 src/vlm_pkg/scripts/smoke_cloud.py
```

See [QA.md](QA.md) for the actual checks performed and remaining limitations.

## Webcam demo without ROS (macOS)

From the workspace root, with OpenCV, requests and python-dotenv installed:

```bash
python3 src/vlm_pkg/scripts/webcam_cloud.py
```

Uses `src/vlm_pkg/.env`, previews camera 0 and prints Thai descriptions.
Press q, Esc or Control+C to stop. Allow camera access for the terminal/IDE
in macOS settings. This demo sends camera frames to Groq and does not publish
ROS messages. Use `--camera-index 1` to select another camera.

## ROS environment in the VLM VM

Install on Ubuntu 24.04 using the packaged system Python:

```bash
bash src/vlm_pkg/scripts/install_jazzy_vlm.sh --desktop
```

In each new Bash terminal, from the workspace root, choose a profile:

```bash
# Local camera/pub-sub testing, domain 83, same machine only.
source src/vlm_pkg/scripts/setup_vlm.sh local
ros2 run vlm_pkg vlm_node --ros-args -p use_webcam:=true
```

```bash
# Robot network: domain 30 and the repository's default discovery server.
source src/vlm_pkg/scripts/setup_vlm.sh robot
ros2 topic list
ros2 run vlm_pkg vlm_node --ros-args -p image_topic:=/camera/image_raw
```

These domain values and the default server `192.168.1.17:11811` match the
workspace's `setup_demo.sh`. Override the server before sourcing if it changes:

```bash
export TURTLEBOT_DISCOVERY_SERVER='192.168.1.17:11811'
source src/vlm_pkg/scripts/setup_vlm.sh robot
```

The VLM helper uses Fast DDS `ROS_SUPER_CLIENT=TRUE` together with
`ROS_DISCOVERY_SERVER`. If the team provides a SUPER_CLIENT XML file, set
`TURTLEBOT_FASTDDS_PROFILE` to that file; the helper validates and loads it.
The root `setup_demo.sh robot` still requires that explicit XML and the full
LLM demo environment; its behavior is unchanged.

Network configuration must allow direct ROS data traffic between the VM and
peers, in addition to reaching the discovery server. Source the same profile
in the receiving terminal. If switching profiles with an existing ROS CLI
daemon, run `ros2 daemon stop` before inspecting the new graph.
