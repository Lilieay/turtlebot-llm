# Qwen Cloud scene publisher (`vlm_pkg`)

WebSocket node ที่รับภาพจาก `/camera/image_raw` (`ai_interfaces.msg.Image` แบบ base64 JPEG/PNG/bgr8) หรือ webcam ในเครื่อง ส่งไปยัง Groq Qwen Vision (`qwen/qwen3.8-27b`) แล้วส่ง `ai_interfaces.msg.SceneObservation` ออกทาง `/vlm/scene` เพื่อให้ `subtitle_node` นำไปแสดงผล

ดูรายละเอียดเพิ่มใน [คู่มือเชื่อมกล้อง -> VLM -> VR](docs/VLM_INTEGRATION_TH.md)

## ติดตั้งและรัน (Windows / macOS / Linux)

```bash
uv pip install -e src/ai_interfaces -e src/vlm_pkg
cp -n src/vlm_pkg/.env.example src/vlm_pkg/.env
# ตั้งค่า GROQ_API_KEY ใน src/vlm_pkg/.env หรือใน .env ที่ workspace root
```

รันร่วมกับ WebSocket hub:

```bash
tb3-ws-hub --host 0.0.0.0 --port 8765
vlm_node --ws-url ws://127.0.0.1:8765
tb3-ws echo /vlm/scene --ws-url ws://127.0.0.1:8765
```

หรือเปิดผ่าน `run_stack.py`:

```bash
python run_stack.py --components hub,vlm,subtitle
```

## พารามิเตอร์

- `image_topic` (`/camera/image_raw`)
- `scene_topic` (`/vlm/scene`)
- `use_webcam` (`false`), `camera_index` (`0`), `camera_frame` (`camera_optical_frame`)
- `model` (`qwen/qwen3.8-27b`)
- `interval_sec` (`5.0`), `max_frame_age_sec` (`30.0`), `env_file` (`""`)

## ทดสอบ

```bash
pytest src/vlm_pkg/test -v
```
