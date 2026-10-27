# TurtleBot3 LLM workspace

รับข้อความจาก Backend แล้วใช้ Groq แปลเป็นคำสั่งนำทาง ส่ง ROS 2 Action ให้ Robot และสร้าง subtitle จากสถานะ Robot กับคำบรรยายภาพของ VLM

คู่มือนี้ใช้ Ubuntu 24.04, ROS 2 Jazzy, Python 3.12 และ Bash เดโมใช้ Backend จริงกับ mock Robot ส่งข้อความผ่านหน้าเว็บ ส่วนเสียง, VLM, VR และ Robot จริงต้องทดสอบแยก

## สถาปัตยกรรม

```mermaid
flowchart LR
    User[ผู้ใช้บนหน้าเว็บ] --> Backend[Backend ภายนอก repo]
    Backend -->|/guide/user_request| Intent[intent_node + Groq]
    Intent -->|Action /guide/navigate| Robot[Robot หรือ mock_robot]
    Robot -->|/robot/navigation_state| Backend
    Backend -->|WebSocket| User
    Robot -->|/robot/navigation_state| Subtitle[subtitle_node]
    VLM[vlm_node] -->|/vlm/scene| Subtitle
    Subtitle -->|/vr/subtitle| Display[VR หรือ terminal echo]
```

| ส่วน | หน้าที่ |
| --- | --- |
| Backend ใน repo แยก | รับข้อความ ตรวจ session ดูแล inactivity และส่งคำสั่งกลับ `start` เมื่อจบ session ตามเงื่อนไขของ Backend |
| `src/agent_pkg` | แปล intent ตรวจความพร้อม ส่ง Action ติดตามผล และสร้าง subtitle |
| `src/ai_interfaces` | กำหนด `UserRequest`, `NavigationState`, `SceneObservation`, `Subtitle` และ Action `GuideToDestination` ที่ทุกส่วนใช้ร่วมกัน |
| `src/vlm_pkg` | รับภาพจากกล้อง เรียกโมเดลภาพบน Groq แล้วส่งคำบรรยายฉาก |
| `YOLO` | ทางเลือกตรวจวัตถุด้วย YOLOE บนเครื่อง ไม่ใช้ Cloud token ดู [คู่มือ YOLO](YOLO/README_TH.md) |

ภายใน `agent_pkg` แยกหน้าที่ดังนี้:

- `intent_node.py` เชื่อม ROS กับ `intent_logic/controller.py` ซึ่งดูแลงานและผล Action ส่วน `groq/` เรียกโมเดล และ `commands/` รับส่ง Action
- `intent_logic/policy.py` รวมกติกาการส่งงาน ค่าเริ่มต้นอนุญาตบูธถัดไปจาก `ARRIVED` หลัง Action เดิมจบ หากต้องรอ `HOME` ให้ตั้ง `DEFAULT_DISPATCH_POLICY` เป็น `DispatchPolicy(allow_next_goal_after_arrival=False)`
- `subtitle_node.py` รับข้อมูลผ่าน ROS แล้วให้ `subtitle_logic/` เลือกข้อมูลสด สร้างข้อความ กำหนด TTL และกันข้อความซ้ำ ไม่เรียก LLM เพิ่ม
- `testing/` มี mock Robot และตัวส่งข้อมูลทดลอง ส่วน `test/` เก็บชุดทดสอบอัตโนมัติ

intent รองรับบูธคอม `booth_09` และบูธคณิต `booth_10` ส่วน `start` เป็นปลายทางสำหรับคำสั่งระบบ ไม่อยู่ในรายการปลายทางของ visitor intent

รายละเอียดเพิ่มเติมอยู่ใน [agent_pkg](src/agent_pkg/README.md), [ai_interfaces](src/ai_interfaces/README.md) และ [VLM](src/vlm_pkg/README.md)

## Setup สำหรับเครื่องใหม่

ทำส่วนนี้ครั้งแรกหลัง clone ส่วน build ให้ทำซ้ำเมื่อแก้โค้ดหรือชนิดข้อความ

### 1. ติดตั้ง ROS และเครื่องมือ

ติดตั้ง ROS 2 Jazzy ตาม [คู่มือติดตั้งบน Ubuntu ของ ROS](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html) ให้ใช้คำสั่ง `source /opt/ros/jazzy/setup.bash` ได้ก่อน แล้วติดตั้งเครื่องมือ:

```bash
sudo apt update
sudo apt install -y git build-essential python3-dev python3-venv python3-pip \
	ros-dev-tools ros-jazzy-rmw-fastrtps-cpp
```

### 2. Clone workspace และ Backend

ถ้า clone repo ใดไว้แล้ว ให้ข้ามคำสั่ง clone ของ repo นั้น คู่มือนี้วางทั้งสอง repo ไว้ข้างกัน:

```bash
mkdir -p ~/ros2_ws
cd ~/ros2_ws
git clone https://github.com/Lilieay/turtlebot-llm.git
git clone https://github.com/sirkrid10/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-.git
cd turtlebot-llm
```

Backend ต้องใช้ native `ai_interfaces` ได้แก่ `/guide/user_request`, `/robot/navigation_state` และ `/guide/navigate` รุ่นที่ใช้ทดสอบบนเครื่องนี้คือ commit `e1fa65b` ของ repo Backend

### 3. ติดตั้ง dependencies

รัน `sudo rosdep init` เฉพาะเครื่องที่ยังไม่เคยตั้งค่า rosdep:

```bash
sudo rosdep init
```

จากนั้นติดตั้ง dependencies สำหรับแพ็กเกจที่ใช้ในเดโม:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
rosdep update
rosdep install --from-paths src/ai_interfaces src/agent_pkg \
	--ignore-src --rosdistro jazzy -y
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install groq 'anyio<4' python-dotenv pytest \
	'fastapi>=0.110' 'uvicorn>=0.28' 'python-multipart>=0.0.9' \
	'pydantic-settings>=2.2' 'websockets>=12'
```

`--system-site-packages` ให้ Python ใน `.venv` ใช้ไลบรารี ROS ที่ติดตั้งผ่าน apt ได้ รายการ pip นี้ใช้สำหรับเดโมข้อความ ไม่รวม dependencies ของเสียงและกล้อง

### 4. ตั้งค่า Groq API key

```bash
cd ~/ros2_ws/turtlebot-llm
cp -n .env.example .env
nano .env
```

ใส่ key ของตัวเองใน `GROQ_API_KEY` แล้วบันทึก `intent_node` อ่าน `.env` จาก workspace เมื่อเริ่มทำงาน การส่งข้อความในเดโมจะเรียก Groq จริง

### 5. Build

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source .venv/bin/activate
python -m colcon --log-base log-colcon build --base-paths src \
	--build-base build-colcon --install-base install-colcon \
	--packages-up-to agent_pkg
```

คำสั่งนี้ build `ai_interfaces` และ `agent_pkg` สำหรับเดโม หากเปลี่ยน interface ต้อง rebuild ทุกเครื่องที่ใช้ message หรือ Action นั้น ส่วนการติดตั้งและเปิด VLM ดู [คู่มือ VLM](src/vlm_pkg/README.md)

## รันเดโมกับ Backend

### ตั้งค่าในทุก terminal

เปิด Terminal 1–6 แล้วรันคำสั่งนี้ในแต่ละหน้าต่างก่อนเปิดงาน:

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo.sh
```

ใช้ `source` เพื่อให้ค่าตั้งค่าอยู่ใน shell ปัจจุบัน สคริปต์จะเข้า workspace โหลด ROS และเปิด `.venv` ให้ การตั้งค่าใน terminal หนึ่งไม่ส่งต่อไปยังหน้าต่างอื่น

| ค่าที่สคริปต์ตั้ง | เหตุผล |
| --- | --- |
| ROS Jazzy และ `install-colcon` | ให้คำสั่ง ROS หาแพ็กเกจและชนิดข้อความของ workspace เจอ |
| `.venv` และ `PYTHONPATH` | ใช้ dependencies ของ intent และ Backend พร้อมไลบรารี ROS |
| `ROS_DOMAIN_ID=83` | ให้ node อยู่ในกลุ่ม ROS เดียวกันและค้นพบกันได้ |
| `RMW_IMPLEMENTATION=rmw_fastrtps_cpp` | ใช้ Fast DDS เหมือนกันทุกโปรเซส |
| `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` | ค้นหา node อัตโนมัติเฉพาะบนเครื่องนี้ |
| `FASTDDS_BUILTIN_TRANSPORTS=UDPv4` | ใช้ transport ที่เคยทดสอบว่าส่งข้อมูลข้ามโปรเซสได้ในเดโมนี้ |
| ล้าง `ROS_LOCALHOST_ONLY` และ `ROS_STATIC_PEERS` | ไม่ให้ค่า discovery เดิมขัดกับชุดนี้ |

เปิดงานตามลำดับและค้างทุก terminal ไว้ เปิด echo ก่อนส่งข้อความจากเว็บ

### Terminal 1: mock Robot

```bash
ros2 run agent_pkg mock_robot
```

### Terminal 2: intent_node

```bash
ros2 run agent_pkg intent_node
```

### Terminal 3: Backend

`USE_MOCK_ROS2=false` ให้ Backend เชื่อม ROS ไปยัง intent จริง ส่วนการเดินทางใช้ mock Robot จาก Terminal 1

```bash
export USE_MOCK_ROS2=false
.venv/bin/python -u -m uvicorn app.main:app \
	--app-dir "$PWD/../Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-/booth_web_controller" \
	--host 127.0.0.1 --port 8000
```

รอ `Uvicorn running` แล้วเปิด <http://localhost:8000> ถ้าพอร์ตถูกใช้ ให้เปลี่ยน `--port` และ URL ให้ตรงกัน

### Terminal 4: echo ข้อความจาก Backend

```bash
ros2 topic echo /guide/user_request ai_interfaces/msg/UserRequest \
	--no-daemon --qos-reliability reliable
```

### Terminal 5: subtitle_node

```bash
ros2 run agent_pkg subtitle_node
```

### Terminal 6: echo คำบรรยาย

```bash
ros2 topic echo /vr/subtitle ai_interfaces/msg/Subtitle \
	--no-daemon --qos-reliability reliable
```

`--no-daemon` ข้าม ROS CLI daemon ที่เคย timeout ในเครื่องนี้ ส่วน `reliable` ใช้ QoS ตรงกับ publisher ของเดโม

### ส่งข้อความและตรวจผล

กดปุ่มเริ่มสั่งงานบนหน้าเว็บ ใช้ช่องข้อความส่ง `พาไปบูธคอม` รอให้ถึงบูธ แล้วส่ง `พาไปบูธคณิต` ใน session เดิม

| ดูที่ไหน | ผลที่ต้องเห็น |
| --- | --- |
| Terminal 3 | `Published native UserRequest` พร้อมข้อความที่ Backend ส่ง |
| Terminal 4 | `request_id`, `session_id` และ `text` ที่ออกบน ROS |
| Terminal 2 | `Received request`, `Intent outcome: Navigate(...)` และ `Action terminal status=4 error_code=0` |
| Terminal 6 | ซับสถานะกำลังนำทางและถึงบูธบน `/vr/subtitle` |
| หน้าเว็บ | สถานะกำลังนำทาง ตามด้วยถึงจุดหมาย พร้อมปลายทาง |

ROS ใช้ชื่อสถานะ `ARRIVED` ส่วน Backend แสดง `REACHED` คำสั่งที่สองต้องไปบูธคณิตได้โดยไม่เริ่ม session ใหม่หรือสั่งกลับ `HOME` ก่อน

mock Robot พิมพ์ข้อความตอนเริ่ม แต่ไม่ได้พิมพ์ทุกสถานะระหว่างเดินทาง ดูผลจาก intent และ echo แทน ส่วนซับสร้างจากสถานะ mock Robot และแสดงใน terminal ยังไม่มีข้อมูลภาพ VLM หรือการแสดงซับบนหน้าเว็บในเดโมนี้

กด `Ctrl+C` ในแต่ละ terminal เพื่อหยุดเดโม

## ทดสอบอัตโนมัติ

หลัง setup และ build แล้ว รันชุดทดสอบโดยไม่เรียก Groq:

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo.sh
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider \
	-m 'not linter' src/agent_pkg/test
```

ชุดทดสอบครอบคลุม intent controller, ROS message, mock Action และ subtitle ผลนี้ไม่ยืนยันการเดินทางบน Robot จริงหรือการแสดงบน VR
