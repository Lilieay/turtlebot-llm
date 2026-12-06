# คู่มือเชื่อมกล้อง -> VLM -> VR (WebSocket)

อัปเดต: 6 ธันวาคม 2026 · อ้างอิงโค้ดบน branch `feat/websocket-transport` ใน `turtlebot-llm`

เอกสารนี้ใช้ตกลงงานระหว่างคนดูแลกล้อง คนรัน VLM และคนทำ VR โดยใช้ WebSocket แทน ROS 2 (รันได้ทั้งบน Windows, macOS และ Linux โดยไม่ต้องใช้ Ubuntu VM หรือ ROS 2) ค่าเว้นการเรียก Cloud ใช้ **5 วินาทีหลังวิเคราะห์สำเร็จ**

## 1. แต่ละฝั่งทำอะไร

| ฝั่ง | รับอะไร | ทำอะไร | ส่งอะไร |
| --- | --- | --- | --- |
| กล้อง / หุ่น | ภาพจากอุปกรณ์กล้อง | อ่านเฟรมจากกล้องแล้วเข้ารหัสเป็น `Image` (JPEG/PNG/bgr8 base64) | WS `publish` ไป `/camera/image_raw` |
| `vlm_node` | `Image` จาก `/camera/image_raw` หรือ webcam ในเครื่อง | เลือกเฟรมล่าสุด แปลงเป็น BGR ส่งให้ Qwen Cloud แล้วส่งต่อ | WS `publish` `SceneObservation` ไป `/vlm/scene` |
| Qwen บน Groq Cloud | ภาพ JPEG และ prompt ผ่าน HTTPS | สร้างคำบรรยายภาษาไทยสั้นๆ ว่าเห็นคนหรือวัตถุอะไร | คำบรรยายกลับมายัง `vlm_node` |
| `subtitle_node` หรือ VR | `SceneObservation` (หรือ `Subtitle` จาก `/vr/subtitle`) | แสดงข้อความบนจอและจัดการอายุข้อความ | ข้อความบนหน้าจอ / VR |

คนดูแลกล้องและคนทำ VR ไม่ต้องใช้ API key ของ Groq คีย์อยู่เฉพาะเครื่องที่รัน `vlm_node`

โค้ดปัจจุบันสร้าง **คำบรรยายภาพ** ไม่ได้ส่งรายการ `objects`, bounding boxes, confidence หรือระยะห่างของวัตถุ และไม่ได้สั่งให้หุ่นหยุดหรือเปลี่ยนเส้นทาง

## 2. Flow ของข้อมูล

### 2.1 เส้นทางส่งตรงไป VR

```mermaid
flowchart LR
    CAM["กล้องด้านหน้าหุ่น"] --> HUB["WebSocket Hub (tb3-ws-hub)"]
    HUB -->|"/camera/image_raw (Image)"| VLM["vlm_node"]
    VLM -->|"JPEG + prompt ผ่าน HTTPS"| CLOUD["Qwen บน Groq Cloud"]
    CLOUD -->|"คำบรรยายภาษาไทย"| VLM
    VLM -->|"/vlm/scene (SceneObservation)"| HUB
    HUB -->|"/vlm/scene"| VR["VR / ตัวรับของทีม"]
```

### 2.2 เส้นทางผ่าน `subtitle_node` (มี TTL)

```mermaid
flowchart LR
    VLM["vlm_node"] -->|"/vlm/scene (SceneObservation)"| HUB["WebSocket Hub"]
    NAV["Robot Bridge"] -->|"/robot/navigation_state"| HUB
    HUB --> SUB["subtitle_node"]
    SUB -->|"/vr/subtitle (Subtitle)"| HUB
    HUB --> VR["Backend / Unity VR"]
```

- เส้นทางส่งตรงรับ `SceneObservation` บน `/vlm/scene` (อ่านจาก `description` และจัดการล้างข้อความเอง)
- เส้นทางผ่าน `subtitle_node` รับ `Subtitle` บน `/vr/subtitle` (อ่านจาก `text` พร้อมฟิลด์ `ttl`)

## 3. รูปแบบข้อมูลที่ต้องการจากฝั่งกล้อง

ฝั่งกล้องเชื่อมต่อ WebSocket ไปที่ `ws://<hub-ip>:8765`, ส่ง `{"op": "hello", "client_id": "camera-1", "node_name": "camera"}` แล้วส่งเฟรมด้วย `op: "publish"` บน `/camera/image_raw`:

```json
{
  "op": "publish",
  "topic": "/camera/image_raw",
  "retain": false,
  "data": {
    "header": {
      "stamp": {"sec": 1792778000, "nanosec": 100000000},
      "frame_id": "camera_optical_frame"
    },
    "height": 480,
    "width": 640,
    "encoding": "jpeg",
    "data_b64": "<base64-encoded-bytes>"
  }
}
```

| ฟิลด์ | ค่าที่รองรับ | ความหมาย |
| --- | --- | --- |
| `header.stamp` | `sec`, `nanosec` | เวลาถ่ายภาพจริง ใช้ตรวจความสดของเฟรม |
| `header.frame_id` | string เช่น `camera_optical_frame` | ชื่อเฟรมกล้อง |
| `height`, `width` | integer | ขนาดภาพจริง (จำเป็นเมื่อใช้ `bgr8`) |
| `encoding` | `jpeg`, `jpg`, `png`, หรือ `bgr8` | แนะนำ `jpeg` เพื่อลด bandwidth บน WebSocket |
| `data_b64` | ASCII base64 string | ไบต์ของภาพที่เข้ารหัสแล้ว |

ฝั่งกล้องสามารถ publish ต่อเนื่องได้ตามปกติ `vlm_node` จะเก็บเฉพาะเฟรมล่าสุดและไม่ส่งทุกเฟรมขึ้น Cloud

## 4. ข้อมูลขาออก (`SceneObservation`)

`vlm_node` ส่ง `SceneObservation` บน `/vlm/scene` (เปลี่ยน topic ได้ด้วย parameter `scene_topic`):

```json
{
  "op": "message",
  "topic": "/vlm/scene",
  "data": {
    "header": {
      "stamp": {"sec": 1792778000, "nanosec": 100000000},
      "frame_id": "camera_optical_frame"
    },
    "observation_id": "obs-example",
    "generated_at": {"sec": 1792778002, "nanosec": 200000000},
    "description": "เห็นคนยืนอยู่ด้านหน้าและมีเก้าอี้อยู่ทางซ้าย"
  }
}
```

รายละเอียด WebSocket wire protocol ฉบับเต็มดูได้ที่ [src/ai_interfaces/README.md](../../ai_interfaces/README.md)

## 5. การติดตั้งและรัน (Windows / macOS / Linux)

ติดตั้งแพ็กเกจครั้งเดียวจาก root ของ `turtlebot-llm`:

```powershell
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -e src/ai_interfaces -e src/vlm_pkg pytest
Copy-Item src/vlm_pkg/.env.example src/vlm_pkg/.env -ErrorAction SilentlyContinue
```

ตั้ง `GROQ_API_KEY` ใน `src/vlm_pkg/.env` (หรือ `.env` ที่ root ของ repo) จากนั้นรัน hub และ `vlm_node`:

```bash
python run_stack.py --components hub,vlm,subtitle
```

หรือเปิดแยกเครื่องโดยชี้ `--ws-url` ไปยังเครื่องที่รัน `tb3-ws-hub`:

```bash
tb3-ws-hub --host 0.0.0.0 --port 8765
vlm_node --ws-url ws://<hub-ip>:8765
tb3-ws echo /vlm/scene --ws-url ws://<hub-ip>:8765
```

หากต้องการทดลองกับ webcam ในเครื่อง (ไม่ต้องมี camera publisher ภายนอก) สามารถรันสคริปต์ preview ได้โดยตรง:

```bash
python src/vlm_pkg/scripts/webcam_cloud.py --interval 5
```

## 6. ความสดของข้อมูลและกรณีผิดพลาด

| เหตุการณ์ | พฤติกรรมโค้ดปัจจุบัน |
| --- | --- |
| ยังไม่ได้ภาพ / กล้องหยุดส่ง | ไม่เรียก Cloud |
| มีคำขอ Cloud ค้างอยู่ | เก็บเฟรมล่าสุดแทนเฟรมรอเดิม (รันทีละ 1 คำขอ) |
| เฟรมรอหรือผลเก่าเกิน `max_frame_age_sec=30.0` | ทิ้ง ไม่ publish |
| คำตอบว่าง ผิดโครงสร้าง หรือไม่จบสมบูรณ์ | ไม่ publish และพักตามรอบ |
| HTTP 429 หรือ 5xx | พักอย่างน้อย 60 วินาที หรือตาม `Retry-After` |
| HTTP 400/401/403/404/413/422 | หยุดเรียก Cloud เพิ่มจนกว่าจะแก้ config และเปิด node ใหม่ |

## 7. ทดสอบและตรวจปัญหา

รันชุดทดสอบทั้งหมดของ `vlm_pkg` (รวม WebSocket pub/sub จริงโดยไม่ใช้ API quota):

```bash
pytest src/vlm_pkg/test -v
```

ทดสอบเรียก Groq จริง 1 ครั้งด้วยภาพรูปทรงจำลอง:

```bash
python src/vlm_pkg/scripts/smoke_cloud.py
```

| อาการ | ตรวจอะไร |
| --- | --- |
| เชื่อม hub ไม่ได้ | ตรวจว่า `tb3-ws-hub` หรือ `run_stack.py` เปิดอยู่ และ firewall อนุญาต TCP port `8765` |
| `vlm_node` พร้อมแต่ไม่มี `description` | ตรวจว่ามีภาพส่งเข้า `/camera/image_raw` ด้วย `tb3-ws echo /camera/image_raw`, ตรวจ `GROQ_API_KEY` ใน `.env` และ log HTTP error |
| ภาพ decode ไม่ได้ | ตรวจว่า `encoding` เป็น `jpeg`, `png` หรือ `bgr8` และ `data_b64` เป็น base64 ที่สมบูรณ์ |
| ข้อความเก่าค้างฝั่ง VR | ฝั่ง VR ต้องตรวจ `header.stamp` และตั้ง timeout ล้างข้อความเอง หรือใช้ `/vr/subtitle` จาก `subtitle_node` แทน |
