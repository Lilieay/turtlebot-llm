# Qwen Cloud scene publisher

ROS 2 Jazzy node: Groq Qwen image input → `ai_interfaces/msg/SceneObservation`
on `/vlm/scene`. Descriptions are for subtitles; this node does not control motion.
Default model: `qwen/qwen3.8-27b` (Groq's replacement for retired Qwen3.6).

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
Failed requests publish no observation and wait 60 seconds before retrying.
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
