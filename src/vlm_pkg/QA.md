# ผลตรวจ VLM

## Windows / Pure-Python WebSocket (branch `feat/websocket-transport`) — 6 ธันวาคม 2026

ทดสอบบน Windows (Python 3.12.14, `.venv`) หลังย้ายจาก ROS 2 / `cv_bridge` มาใช้ `ai_interfaces` WebSocket transport

| การตรวจ | ผล |
| --- | --- |
| `pytest src/vlm_pkg/test -v` (unit tests + WebSocket pub/sub integration) | 81 ผ่าน, 0 ข้าม, 0 ล้มเหลว (0.95s) |
| `test_ws_image_to_scene` ผ่าน `WsHubServer` จริงด้วย `Image.from_bgr` (JPEG base64) | ผ่าน ยืนยัน `description`, `header` เดิม และ `observation_id` |
| Structural gate (`tests/test_no_ros2_or_linux_deps.py`) | ผ่าน ไม่พบ import ของ `rclpy`, `cv_bridge`, `sensor_msgs` หรือ Linux-only API |
| กล้องจริง / Groq API สด | ยังไม่ได้ทดสอบในรอบนี้ (integration ใช้ mock cloud response เพื่อไม่ใช้ quota) |

## บันทึกประวัติเดิม: Ubuntu VM / ROS 2 Jazzy — 24 ตุลาคม 2026

ส่วนด้านล่างเป็นบันทึกผลตรวจเดิมก่อนย้ายออกจาก ROS 2 และ Ubuntu (เก็บไว้เป็นประวัติอ้างอิงเท่านั้น)

- ทดสอบใน UTM `Ubuntu 24.04 ROS2 VLM` ด้วย `colcon build` / `colcon test` ผ่าน 83 ข้อ, ข้าม 1 ข้อ (copyright) และทดสอบส่งภาพจำลองผ่าน Groq จริง 1 ครั้ง
- ทดสอบเดิมบน macOS (16 ตุลาคม 2026) ผ่าน unit tests 80 กรณี, OpenCV JPEG encode/decode และ Groq smoke test 1 คำขอ

## สิ่งที่ยังต้องตรวจเมื่อเชื่อมระบบจริง

1. เปิด `tb3-ws-hub` และตรวจการเชื่อมต่อ TCP port `8765` ข้ามเครื่องระหว่างกล้อง, `vlm_node` และ VR
2. ส่งเฟรมกล้องจริงเข้า `/camera/image_raw` หรือเปิด `use_webcam=true` บนเครื่องที่มีกล้อง
3. ตรวจ `/vlm/scene` ด้วย `tb3-ws echo /vlm/scene` และทดสอบกับฉากจริงหลายสภาพแสง
4. ซิงก์นาฬิกาของทุกเครื่องให้ตรงกันเพื่อให้การตรวจ `header.stamp` ถูกต้อง

เอกสารอ้างอิง API: https://console.groq.com/docs/model/qwen/qwen3.8-27b
