# YOLO ตรวจวัตถุบนเครื่อง สำหรับ TurtleBot → Bridge → Unity

โฟลเดอร์นี้เป็นทางเลือกแทนการส่งภาพเข้า Groq ใน `src/vlm_pkg`
ใช้ **YOLOE-26n (`yoloe-26n-seg.pt`)** รันบนเครื่อง ไม่อ่าน `.env`
ไม่ใช้ API key และไม่เรียก Cloud inference การโหลดโมเดล/tokenizer ครั้งแรกต้องใช้อินเทอร์เน็ต
หลังโหลดครบ ทดสอบ offline ตามหัวข้อ QA ได้

## ทำไมเลือกโมเดลนี้

งานนี้ต้องการคน กล่องกระดาษ และกรวย โมเดล COCO ทั่วไปไม่มีสองประเภทหลัง
YOLOE รองรับการกำหนดประเภทด้วยข้อความ จึงเริ่มทดลองได้โดยไม่ต้องฝึกชุดข้อมูลใหม่ทันที
เลือกรุ่น nano เพื่อเริ่มวัดความเร็วบน Mac และ CPU ใน Ubuntu VM
ผลแบบ zero-shot ยังต้องตรวจด้วยภาพสนามจริง ไม่รับประกันว่าจะรู้จักทุกกล่อง/กรวย
หากคะแนนหรือการตรวจพบไม่ดี ค่อยทดลองรุ่น `yoloe-26s-seg.pt`
หรือฝึกโมเดลกับข้อมูลสนามที่ติดป้ายกำกับไว้

อ้างอิงความสามารถและไฟล์โมเดลจาก
[Ultralytics YOLOE](https://docs.ultralytics.com/models/yoloe)
โค้ดนี้ใช้เฉพาะกรอบวัตถุ ไม่ส่ง segmentation masks

## Flow และสิ่งที่ส่ง

```mermaid
flowchart LR
    Camera[กล้องของหุ่น] -->|sensor_msgs/Image| YOLO[YOLOE บนเครื่อง VLM]
    Webcam[เว็บแคมโดยตรง] -. โหมดทดลอง .-> YOLO
    YOLO -->|/vlm/scene: SceneObservation| Bridge[Robot + Bridge]
    YOLO -->|/yolo/detections: String containing JSON| Bridge
    Robot[Robot/Nav2: สถานะจริง] --> Bridge
    Bridge -->|WebSocket ที่ทีมใช้อยู่| Unity[Unity ของเพื่อน]
```

ลำดับทำงาน:

1. รับ `sensor_msgs/msg/Image` หรืออ่านเว็บแคมตามโหมดที่เลือก
2. เก็บภาพล่าสุดเท่านั้น ระหว่างประมวลผล ภาพใหม่แทนภาพที่รออยู่ได้
3. วิเคราะห์บนเครื่องทีละงานด้วย YOLOE และกรองคะแนนต่ำกว่า `confidence`
4. สร้างข้อความไทยด้วย template ไม่เรียก LLM เช่น `ในภาพ: พบคน 1 รายการ`
5. ส่ง SceneObservation และ JSON จากผลเดียวกัน ใช้ `observation_id` เดียวกัน
6. เมื่อประมวลผลเสร็จ เริ่มภาพล่าสุดต่อทันที ค่าเริ่มต้น `interval_sec=0.0`
7. ข้ามภาพ/ผลที่เก่าเกิน `max_frame_age_sec` เมื่อกล้องหยุดจะไม่สร้างผลใหม่จากภาพเดิมซ้ำ

YOLO ทำงานต่อเนื่องตามความเร็วกล้อง/เครื่อง ไม่สะสมคิวภาพเก่าเพื่อพยายามตรวจให้ครบทุก frame
มีงาน inference ครั้งละหนึ่งงาน จึงอาจข้ามบาง frame เพื่อให้ผลใกล้ภาพปัจจุบัน
ถ้าต้องการจำกัดภาระเครื่อง ตั้ง `--interval` / `interval_sec` ให้มากกว่า 0 ได้
VLM Cloud ใน `src/vlm_pkg` ยังพัก 5 วินาทีตามเดิม ไม่ได้รับผลจากค่าของ YOLO

**เครื่องคุณไม่ต้องติดตั้ง Unity** เพื่อนรัน Unity และ Bridge ตามระบบของทีม
โค้ดนี้ส่ง ROS topic ไม่ได้เปิด WebSocket ไป Unity เอง ต้องให้ Bridge subscribe ก่อน
หาก Bridge รองรับ `/vlm/scene` อยู่แล้ว ใช้ข้อความเดิมต่อได้
หากต้องการกรอบวัตถุ ต้องเพิ่มการอ่าน `/yolo/detections` ใน Bridge

## ไฟล์สำคัญ

| ไฟล์ | หน้าที่ |
| --- | --- |
| `yolo_pkg/settings.py` | ค่าเริ่มต้น รายการวัตถุ และกติกา inference ต่อเนื่อง/พักตามที่ตั้ง |
| `yolo_pkg/detector.py` | โหลด YOLOE แปลงผลเป็นข้อความไทย/JSON และวาดกรอบ |
| `yolo_pkg/cli.py` | รันทดสอบภาพและเว็บแคมบน Mac ได้โดยไม่ใช้ ROS |
| `yolo_pkg/node.py` | ROS node รับภาพแล้วส่งผลให้ระบบเดิม |
| `config/labels.example.json` | ตัวอย่าง prompt ภาษาอังกฤษและชื่อแสดงผลภาษาไทย |
| `test/` | ทดสอบ logic และการรับส่ง ROS แยกกัน |
| `QA.md` | ผลทดสอบจริงและสิ่งที่ยังต้องทดสอบกับสนาม |

## 1. ทดลองบน Mac เครื่องนี้

พิมพ์ใน **Terminal ของ Mac** หรือ VS Code terminal ที่เป็น Mac
คำสั่งนี้ใช้ได้กับตำแหน่ง repo ปัจจุบัน:

```bash
cd /Users/mac/Documents/code/project/tonkit-lab/openhouse-robot/turtlebot-llm/YOLO
source .venv/bin/activate
python -m yolo_pkg.cli --camera-index 0 --show
```

ได้ติดตั้ง virtual environment แยกใน `.venv` แล้ว
เมื่อ macOS ขอสิทธิ์กล้อง ให้สิทธิ์กับแอป Terminal/VS Code ที่ใช้รัน
หากไม่ใช่กล้องหมายเลข 0 ให้ลอง `--camera-index 1`
กด `q`, Esc หรือ Ctrl+C เพื่อหยุด

ตอนเริ่มจะแสดง `[1/3] Loading local YOLOE model`, ตามด้วยเวลาที่โหลดเสร็จ,
`[2/3] Opening webcam` และ `[3/3] Webcam opened`
เมื่อได้ภาพแรกจะขึ้น `Camera streaming` เพื่อแยกการรอโหลดโมเดลออกจากการเปิดกล้อง
ข้อความเหล่านี้อยู่ stderr และ flush ทันที จึงไม่ต้องรอ JSON รอบแรกก่อนเห็นสถานะ
หากยังอยู่ที่ Opening webcam ให้ตรวจหน้าต่างขอสิทธิ์กล้องของ macOS
ตัวเลือก camera-timeout ใช้กับการอ่าน frame ที่คืนผลว่าล้มเหลว
ไม่ได้บังคับหยุด native driver ที่ค้างอยู่ภายในคำสั่งเปิด/อ่านกล้อง

ถ้าอ่าน frame พลาดชั่วคราว โปรแกรมจะลองอ่านใหม่และเปิดกล้องหมายเลขเดิมใหม่
ทุก 2 วินาทีที่ยังอ่านไม่ได้ หากอ่านไม่ได้ต่อเนื่องครบ 10 วินาทีจึงหยุดพร้อมข้อความ
ระหว่างรอ กด q/Esc/Ctrl+C ได้ตามเดิม และไม่ส่ง frame ที่อ่านพลาดให้ detector
หากอุปกรณ์ต้องใช้เวลาฟื้นตัวนานขึ้น ปรับได้ เช่น:

```bash
python -m yolo_pkg.cli --camera-index 0 --show --camera-timeout 20
```

ถ้ายังอ่านไม่ได้ ให้ปิดแอปอื่นที่กำลังใช้กล้อง ตรวจการเชื่อมต่อ/สิทธิ์กล้อง
แล้วลองใหม่ หรือเลือกหมายเลขกล้องที่ถูกต้องด้วย `--camera-index`

หน้าต่าง `YOLOE realtime detection` อัปเดตภาพพร้อมกรอบวัตถุและคะแนนต่อเนื่อง
ก่อนผลแรกจะแสดงภาพกล้องเพื่อให้เห็นว่ากล้องเปิดแล้ว
กรอบแต่ละชุดวาดบนภาพที่ใช้ตรวจจริง ไม่เอากรอบจากภาพเก่ามาทับภาพใหม่
อัตราอัปเดตขึ้นกับเวลา inference และกล้อง ไม่รับประกันว่าจะเท่ากับ FPS ของกล้อง
ชื่อบนกรอบเป็นภาษาอังกฤษ เพราะ font มาตรฐานของ OpenCV ไม่รองรับภาษาไทย
คำบรรยายใน Terminal/JSON เป็นภาษาไทย

ทดลองกับภาพโดยไม่เปิดกล้อง:

```bash
python -m yolo_pkg.cli --image /absolute/path/to/field.jpg --is-demo
```

บันทึกผลโดยไม่ส่งผ่าน ROS:

```bash
mkdir -p outputs
python -m yolo_pkg.cli --image /absolute/path/to/field.jpg \
  --is-demo --output outputs/result.jsonl --annotated outputs/result.jpg
```

ไฟล์ `.jsonl` มี JSON หนึ่งผลต่อบรรทัด และเปิดซ้ำจะเขียนต่อท้าย
ใช้ไฟล์นี้สำหรับโปรแกรมที่อ่านผลอัตโนมัติ เพราะ SDK อาจเขียน log ปะปนใน stdout
ในโหมดภาพนิ่ง `header.stamp` เป็น `null` หากไม่ทราบเวลาถ่ายจริง
ใส่ `--capture-time 1792994400` ได้เมื่อทราบ Unix timestamp ที่ถูกต้อง
ไม่ใช้เวลาที่เปิดไฟล์หรือ mtime แอบอ้างว่าเป็นเวลาถ่าย
โหมดเว็บแคมใช้เวลาที่อ่าน frame ได้เป็นเวลาของภาพ

โหมดนี้ **ไม่ publish ROS** ใช้ทดสอบภาพและความแม่นยำเท่านั้น

## 2. ติดตั้งบนเครื่องใหม่

รองรับ Python 3.9–3.13; ฝั่ง ROS ใช้ Ubuntu 24.04 + Jazzy + Python 3.12
ตัวอย่างนี้ให้เริ่มจาก root ของ repo:

### Mac แบบไม่ใช้ ROS

```bash
cd YOLO
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m yolo_pkg.cli --help
```

### Ubuntu 24.04 / ROS 2 Jazzy

พิมพ์ใน **Terminal ภายใน Ubuntu VM / เครื่อง Ubuntu ของเพื่อน**
ไม่ใช่ Terminal ของ Mac ที่ยังไม่ได้ SSH เข้า VM
เปลี่ยนตำแหน่ง workspace หาก clone ไว้ที่อื่น:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
sudo apt update
sudo apt install -y python3-venv python3-pip python3-colcon-common-extensions \
  ros-jazzy-cv-bridge ros-jazzy-sensor-msgs ros-jazzy-std-msgs libgl1
python3 -m venv --system-site-packages YOLO/.venv
source YOLO/.venv/bin/activate
python -m pip install --upgrade pip
python -m pip install torch==2.8.0 torchvision==0.23.0 \
  --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r YOLO/requirements-dev.txt
```

ใช้ CPU wheels สำหรับ VM/เครื่อง CPU เพื่อลดการดาวน์โหลด CUDA ที่ไม่ได้ใช้งาน
requirements คุม NumPy ต่ำกว่า 2 เพื่อเข้ากับ `cv_bridge` ของ Jazzy ที่ติดตั้งจาก apt
ไม่ติดตั้ง dependencies ลง system Python ด้วย `sudo pip`

ตรวจโมเดลกับภาพตัวอย่างที่มากับ Ultralytics ครั้งแรกขณะต่ออินเทอร์เน็ต:

```bash
cd ~/ros2_ws/turtlebot-llm/YOLO
python -m yolo_pkg.cli \
  --image .venv/lib/python3.12/site-packages/ultralytics/assets/bus.jpg --is-demo
```

ไฟล์โมเดลและ encoder อยู่ `YOLO/weights/` และ cache อยู่ `YOLO/.cache/`
หากจะทำงาน offline ต้องติดตั้ง dependencies และรันคำสั่งนี้สำเร็จก่อน

## 3. Build ROS package

โฟลเดอร์ `YOLO/` เป็น ROS package ชื่อ `yolo_pkg`
colcon ค้นพบได้แม้อยู่ที่ root ของ workspace แทนที่จะอยู่ใต้ `src/`

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source YOLO/.venv/bin/activate
python -m colcon build --symlink-install --packages-select ai_interfaces yolo_pkg
source install/setup.bash
ros2 pkg executables yolo_pkg
```

ใช้ `python -m colcon` หลัง activate เพื่อให้ executable ของ yolo_node ใช้ Python ใน venv
`--symlink-install` ให้โค้ดและที่เก็บโมเดลอ้างกลับมาที่โฟลเดอร์ YOLO ต้นทาง
หาก `python -m colcon` หาโมดูลไม่เจอ ให้ตรวจว่าติดตั้ง colcon จาก apt แล้ว
และสร้าง venv ด้วย `--system-site-packages`

## 4. รันร่วมกับเพื่อน/หุ่น

ทุก Terminal ของ ROS ต้อง source ROS และ workspace
ใช้ ROS_DOMAIN_ID และ discovery configuration ที่ทีมตกลงเหมือนกัน
รายละเอียดเครือข่ายอยู่ใน
[คู่มือ VLM เดิม](../src/vlm_pkg/docs/VLM_INTEGRATION_TH.md)
และ [VM_SETUP](../src/vlm_pkg/docs/VM_SETUP.md)
โค้ดนี้ไม่เปลี่ยนค่าการเชื่อมเครือข่ายของเครื่องให้เอง

ตัวอย่างทีมที่ใช้ domain 30:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source YOLO/.venv/bin/activate
source install/setup.bash
export ROS_DOMAIN_ID=30
ros2 topic list -t
ros2 topic info /camera/image_raw --verbose
```

ให้เพื่อนเปิด camera driver ที่ publish ภาพ `sensor_msgs/msg/Image`
ตรวจชื่อ topic จริงก่อน ถ้าเป็นภาพ compressed อย่างเดียว ต้องมีตัวแปลง image_transport
หรือให้ driver ส่ง raw Image; node นี้ยังไม่รับ `CompressedImage` โดยตรง

**หยุด `vlm_node` เดิมก่อน** หากใช้ผลบน `/vlm/scene` เส้นเดียวกัน
จากนั้นรัน YOLO:

```bash
ros2 run yolo_pkg yolo_node --ros-args \
  -p image_topic:=/camera/image_raw -p interval_sec:=0.0
```

ถ้าอยากเปิดคู่กันเพื่อเปรียบเทียบ ให้แยก output ของ YOLO:

```bash
ros2 run yolo_pkg yolo_node --ros-args -p scene_topic:=/yolo/scene
```

เปิด Terminal Ubuntu อีกหน้าต่าง ตั้ง environment เดียวกัน แล้วตรวจผล:

```bash
ros2 topic echo /vlm/scene ai_interfaces/msg/SceneObservation
```

หรือดูข้อมูลวัตถุ:

```bash
ros2 topic echo /yolo/detections std_msgs/msg/String
```

ทดลองเว็บแคมใน Ubuntu แทนการรับ topic:

```bash
ros2 run yolo_pkg yolo_node --ros-args \
  -p use_webcam:=true -p camera_index:=0 -p is_demo:=true
```

VM ต้องมองเห็นอุปกรณ์กล้องจริง เช่น `/dev/video0` ก่อน
กล้อง Mac ไม่ได้เข้ามาใน Ubuntu VM โดยอัตโนมัติ ใช้ CLI บน Mac ทดลองได้สะดวกกว่า

## 5. ข้อมูลเข้าและออก

### ภาพเข้า

| รายการ | ค่า |
| --- | --- |
| topic เริ่มต้น | `/camera/image_raw` |
| type | `sensor_msgs/msg/Image` |
| encoding | แปลงเป็น `bgr8` ด้วย cv_bridge ต้องเป็น encoding ที่ bridge รองรับ |
| QoS subscriber | Sensor data: Best effort, volatile |
| `header.stamp` | เวลาภาพจากกล้อง ส่งต่อโดยไม่เขียนทับ |
| `header.frame_id` | กรอบอ้างอิงของกล้อง ไม่ใช่รหัสภาพที่ไม่ซ้ำ |

ให้เครื่องต้นทางและปลายทางตั้งเวลาให้ตรงกัน หรือใช้ ROS simulation clock เดียวกัน
เวลาภาพที่เป็นศูนย์หมายถึงไม่ทราบเวลาเดิม; กรณีนั้นตรวจอายุจากเวลารับอย่างเดียว
ผลที่ใช้ timestamp คนละ clock อาจถูกข้ามว่าเก่าหรือมาจากอนาคต

### คำบรรยายสำหรับระบบเดิม

`/vlm/scene` ใช้ `ai_interfaces/msg/SceneObservation` เดิม:

```text
std_msgs/Header header
string observation_id
builtin_interfaces/Time generated_at
string description
```

ยังใช้ `subtitle_node` เดิมมารวมกับสถานะ Robot ได้
message เดิมไม่มีช่องวัตถุหรือ demo flag ถ้าฝั่งเพื่อนต้องการช่องเหล่านั้นให้อ่าน JSON topic เพิ่ม

### JSON สำหรับ Bridge/Unity

`/yolo/detections` ใช้ `std_msgs/msg/String` โดย `data` เป็น JSON:

```json
{
  "schema_version": 1,
  "source": "yolo_local",
  "model": "yoloe-26n-seg.pt",
  "observation_id": "obs-example",
  "header": {
    "stamp": {"sec": 1792994400, "nanosec": 123000000},
    "frame_id": "camera_optical_frame"
  },
  "generated_at": {"sec": 1792994401, "nanosec": 0},
  "is_demo": true,
  "description": "ในภาพ: พบคน 1 รายการ",
  "image": {"width": 640, "height": 480},
  "inference_ms": 150.0,
  "objects": [
    {
      "label": "person",
      "label_th": "คน",
      "confidence": 0.83,
      "bbox_xyxyn": [0.1, 0.2, 0.4, 0.9],
      "image_region": "left",
      "uncertain": false
    }
  ]
}
```

ตัวเลขนี้เป็น **ตัวอย่าง schema** ไม่ใช่ผล benchmark หรือผลกล้องจริง

- `bbox_xyxyn`: `[x1, y1, x2, y2]` หารด้วยความกว้าง/สูงของภาพแล้ว อยู่ในช่วง 0–1
  จุดกำเนิดอยู่มุมซ้ายบนของภาพ ใช้กับภาพต้นฉบับ ไม่ใช่ภาพหลัง resize ภายในโมเดล
- `image_region`: left/center/right จากจุดกึ่งกลางกรอบในภาพ ไม่ใช่ตำแหน่งโลกหรือระยะหุ่น
- `confidence`: คะแนนที่โมเดลคืนจริง ไม่ใช่ความถูกต้องที่รับประกันเป็นเปอร์เซ็นต์
- `uncertain`: คะแนนต่ำกว่า `uncertain_below` จึงขึ้นคำว่า “อาจเป็น” ใน caption
- `is_demo`: ตั้งโดยผู้รัน ไม่ได้เดาจากภาพ ค่าเริ่มต้น false
- `observation_id`: สร้างต่อผลลัพธ์ ใช้จับคู่สอง topic ได้ แต่ไม่ใช่รหัสคำสั่ง Nav2
- `generated_at`: เวลาสร้างผล ส่วน `header.stamp` เป็นเวลาภาพเดิม
- `inference_ms`: เวลาเรียก prediction รวม preprocessing/postprocessing ไม่รวมโหลดโมเดล

สอง topic ไม่ได้รับพร้อมกันแบบ atomic ให้ Bridge จับคู่ด้วย `observation_id`
เมื่อไม่มี detections จะส่ง `objects: []` พร้อมข้อความว่า
“ยังตรวจไม่พบวัตถุในรายการที่ตั้งไว้จากภาพนี้” ไม่สรุปว่าทางโล่งหรือไม่มีสิ่งกีดขวาง

Unity วาดกรอบบนภาพได้ด้วยพิกัดเหล่านี้ แต่หากต้องวางวัตถุบนแผนที่ 3D
ต้องมี depth, camera calibration และ TF/ตำแหน่งหุ่นเพิ่ม
การหยุด เดิน เปลี่ยนเส้นทาง หรือถึงเป้าหมาย ต้องอ้างสถานะ Robot/Nav2 ผ่าน Bridge
YOLO node ไม่ออกคำสั่งเคลื่อนที่และไม่ตัดสินอันตราย

## 6. ตั้งค่ารายการวัตถุและความเร็ว

รายการเริ่มต้น: person, cardboard box, traffic cone, chair, bottle, backpack, suitcase
แก้ mapping ในสำเนาของ `config/labels.example.json` ให้เหลือเฉพาะสิ่งที่งานต้องตรวจ
prompt เป็นภาษาอังกฤษ ส่วนข้อความแสดงผลเป็นภาษาไทย
เพิ่มชื่อในไฟล์เป็นการตั้งเป้าให้โมเดลค้นหา ไม่ใช่ฝึกให้แม่นกับวัตถุใหม่แล้ว

CLI:

```bash
python -m yolo_pkg.cli --camera-index 0 --show \
  --labels config/labels.example.json --conf 0.4 --uncertain-below 0.6
```

ROS (จาก root workspace):

```bash
ros2 run yolo_pkg yolo_node --ros-args \
  -p labels_file:="$PWD/YOLO/config/labels.example.json" \
  -p confidence:=0.4 -p uncertain_below:=0.6 -p interval_sec:=0.0
```

| parameter ROS | ค่าเริ่มต้น | ความหมาย |
| --- | --- | --- |
| `model` | `yoloe-26n-seg.pt` | text-prompt checkpoint; ไม่ใช้รุ่น `-pf` |
| `device` | `cpu` | เริ่มจาก CPU ทุกเครื่อง; Mac อาจลอง `mps` แล้ววัดเอง |
| `image_size` | 640 | ขนาด inference ต้องหาร 32 ลงตัว |
| `confidence` | 0.35 | คะแนนขั้นต่ำที่ยอมรับ |
| `uncertain_below` | 0.55 | ต่ำกว่านี้ขึ้น “อาจเป็น” ต้องไม่น้อยกว่า confidence |
| `interval_sec` | 0.0 | 0 ตรวจต่อเนื่อง; ค่าบวกคือเวลาพักหลัง inference |
| `max_frame_age_sec` | 30.0 | ไม่ส่งผลจากภาพที่เกินอายุ |
| `max_detections` | 30 | จำนวนกรอบสูงสุดต่อภาพ |
| `labels_file` | ว่าง | ใช้รายการเริ่มต้น หากไม่ระบุไฟล์ JSON |
| `use_webcam` | false | false รับ topic; true อ่านเว็บแคมในเครื่องที่รัน |
| `camera_index` | 0 | หมายเลขกล้อง |
| `camera_frame` | `camera_optical_frame` | ใช้เฉพาะโหมดเว็บแคม |
| `image_topic` | `/camera/image_raw` | topic ภาพเข้า |
| `scene_topic` | `/vlm/scene` | คำบรรยายแบบเดิม |
| `detections_topic` | `/yolo/detections` | JSON object observations |
| `is_demo` | false | ผู้รันกำหนดว่าเป็นข้อมูลเดโม |

## 7. ทดสอบและสิ่งที่ต้องตรวจหน้างาน

บน Mac จากโฟลเดอร์ YOLO:

```bash
python -m pytest test -q
```

หลังดาวน์โหลดโมเดลครบ ทดสอบ inference จริงโดยบล็อก Python TCP connections:

```bash
python scripts/smoke_local.py
```

ตรวจภาพตัวอย่างที่มากับแพ็กเกจและภาพดำ พร้อมรายงานจำนวนวัตถุและเวลา
ตัวเลขนี้เป็น smoke test ไม่ใช่คะแนนความแม่นยำของสนามจริง

ทดสอบ ROS middleware จริงใน Ubuntu หลัง build/source:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source YOLO/.venv/bin/activate
source install/setup.bash
env -u ROS_DISCOVERY_SERVER -u ROS_SUPER_CLIENT \
  -u FASTRTPS_DEFAULT_PROFILES_FILE -u FASTDDS_DEFAULT_PROFILES_FILE \
  ROS_DOMAIN_ID=91 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  python -m pytest YOLO/test -q
```

ROS test ใช้ detector จำลองที่ให้ผลแน่นอน เพื่อตรวจ message, metadata และช่วงพัก
จึงไม่ใช้ผล test นี้อ้างความแม่นยำของโมเดล การตรวจโมเดลจริงแยกอยู่ใน QA.md
ทดสอบภาพตัวอย่างผ่าน ROS และโมเดลจริงโดยไม่ต้องมีกล้อง:

```bash
cd ~/ros2_ws/turtlebot-llm/YOLO
env -u ROS_DISCOVERY_SERVER -u ROS_SUPER_CLIENT \
  -u FASTRTPS_DEFAULT_PROFILES_FILE -u FASTDDS_DEFAULT_PROFILES_FILE \
  ROS_DOMAIN_ID=91 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  python scripts/smoke_ros.py
```

ก่อนเดโมต้องเก็บภาพกล่อง/กรวยในแสงและมุมจริง ตรวจทั้งที่มีวัตถุและไม่มีวัตถุ
วัด false positives, วัตถุที่พลาด และเวลา inference บนเครื่องที่จะใช้จริง
ยังต้องทดสอบข้ามเครื่องกล้อง → YOLO → Bridge → Unity กับทีม

## Git และ dependencies

ไม่เพิ่ม API key ในโฟลเดอร์นี้ ไม่คัดลอก `.env` จาก VLM
`.venv`, weights, encoder, cache และ outputs ถูก ignore ไว้
เพื่อนที่ pull ต้องติดตั้ง dependencies/โหลดโมเดลของตัวเอง หรือคัดลอก weights แยกกัน

Ultralytics และ weights ใช้เงื่อนไข [AGPL-3.0/Enterprise ของผู้พัฒนา](https://www.ultralytics.com/license)
ให้ทีมพิจารณาเงื่อนไขของ dependency เมื่อนำไปเผยแพร่หรือใช้งานต่อ
