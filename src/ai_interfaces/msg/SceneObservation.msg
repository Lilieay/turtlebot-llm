# Preserve the source image header: capture timestamp and camera frame.
std_msgs/Header header
string observation_id
# Time the VLM finished its description, not the image capture time.
builtin_interfaces/Time generated_at
string description
