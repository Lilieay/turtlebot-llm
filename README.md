# TurtleBot3 LLM workspace

รับข้อความจาก Backend แล้วใช้ Groq แปลเป็นคำสั่งนำทาง ส่ง ROS 2 Action ให้ Robot และสร้าง subtitle จากสถานะ Robot กับคำบรรยายภาพของ VLM

คู่มือนี้ใช้ Ubuntu 24.04, ROS 2 Jazzy, Python 3.12 และ Bash เปิด Backend จริงกับ mock Robot เพื่อทดสอบข้อความและเสียงจากเว็บ มีคำสั่งเปิด VLM เพิ่ม ส่วน VR และการเดินทางบน Robot จริงต้องทดสอบแยก

## สถาปัตยกรรม

```mermaid
flowchart LR
    User[ผู้ใช้บนหน้าเว็บ] --> Backend[Backend ภายนอก repo]
    Backend -->|/guide/user_request| Intent[intent_node + Groq]
    Intent -->|/guide/intent_result| Monitor[ROS subscriber หรือ topic echo]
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
| `src/ai_interfaces` | กำหนด `UserRequest`, `IntentResult`, `NavigationState`, `SceneObservation`, `Subtitle` และ Action `GuideToDestination` ที่ทุกส่วนใช้ร่วมกัน |
| `src/vlm_pkg` | รับภาพจากกล้อง เรียกโมเดลภาพบน Groq แล้วส่งคำบรรยายฉาก |

ภายใน `agent_pkg` แยกหน้าที่ดังนี้:

- `intent_node.py` เชื่อม ROS กับ `intent_logic/controller.py` ซึ่งดูแลงานและผล Action ส่วน `groq/` เรียกโมเดล และ `commands/` รับส่ง Action
- `intent_logic/policy.py` รวมกติกาการส่งงาน ค่าเริ่มต้นอนุญาตบูธถัดไปจาก `ARRIVED` หลัง Action เดิมจบ หากต้องรอ `HOME` ให้ตั้ง `DEFAULT_DISPATCH_POLICY` เป็น `DispatchPolicy(allow_next_goal_after_arrival=False)`
- `subtitle_node.py` รับข้อมูลผ่าน ROS แล้วให้ `subtitle_logic/` เลือกข้อมูลสด สร้างข้อความ กำหนด TTL และกันข้อความซ้ำ ไม่เรียก LLM เพิ่ม
- `testing/` มี mock Robot และตัวส่งข้อมูลทดลอง ส่วน `test/` เก็บชุดทดสอบอัตโนมัติ

intent รองรับจุด A/B/C โดยใช้ destination_id `A`, `B`, `C` ส่วน visitor "กลับจุดเริ่มต้น" ตีความเป็น A และคำสั่ง Staff/Auto-return ใช้ system ID `start`

`/guide/intent_result` รายงานผลการตีความจาก `intent_node` ให้ Backend แสดงบนเว็บและตรวจด้วย `ros2 topic echo` ได้ `NAVIGATE` แสดงปลายทางที่ตีความได้ แต่สถานะ Action กับตำแหน่ง Robot ยังคงมาจาก Robot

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
git clone --branch feature/destination-admission-subtitle https://github.com/Lilieay/turtlebot-llm.git
git clone --branch feat/robot-integration https://github.com/sirkrid10/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-.git
cd turtlebot-llm
```

Backend ต้องใช้ native `ai_interfaces` รุ่นเดียวกับ workspace ได้แก่ `/guide/user_request`, `/guide/intent_result`, `/robot/navigation_state`, `/vr/subtitle` และ Action `/guide/navigate` ให้ใช้ branch `feat/robot-integration` ที่มีการปรับหน้าเว็บและ STT ล่าสุด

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

เลือก profile ให้ตรงกับชุดที่จะรัน คำสั่งครบทุก terminal อยู่ในหัวข้อถัดไป:

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
```

สำหรับเชื่อมกับ Robot VM ให้ใช้สคริปต์ใหม่ `setup_demo_auto_ip.sh` พร้อม profile `robot` ในทุก terminal ที่เกี่ยวข้อง:

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
```

สคริปต์ใช้ domain `30`, discovery range `SUBNET` และ Fast DDS แบบ `SUPER_CLIENT` โดยอ่าน XML จาก `config/super_client_configuration_file.xml` สคริปต์หา IPv4 ของ `gold-VMware-Virtual-Platform.local` แล้วตั้ง `ROS_DISCOVERY_SERVER=IP:11811` และอัปเดต IP ใน XML ให้ตรงกัน ก่อนแก้ XML ครั้งแรกจะสำรองเป็นไฟล์ `.autoip.bak`

หากชื่อเครื่อง Robot ต่างจากนี้ ให้ตั้ง `TURTLEBOT_ROBOT_HOST` ก่อน source หากเครือข่ายหา hostname ไม่ได้ ให้ระบุ IP ปัจจุบันของ Robot VM:

```bash
export TURTLEBOT_ROBOT_IP=10.208.101.194  # เปลี่ยนเป็น IP ปัจจุบันของ Robot VM
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
```

`TURTLEBOT_ROBOT_IP` มีลำดับก่อนการหา hostname หากต้องการกลับไปหา IP อัตโนมัติ ให้ `unset TURTLEBOT_ROBOT_IP` แล้ว source ใหม่ หากต้องใช้ XML อื่น ให้ตั้ง `TURTLEBOT_FASTDDS_PROFILE` เป็น absolute path สคริปต์ตรวจว่า XML มี `SUPER_CLIENT`, RemoteServer เดียว, port `11811` และ GUID prefix `44.53.00.5f.45.50.52.4f.53.49.4d.41` ให้ยืนยันค่ากับทีม Robot เมื่อเปลี่ยน Discovery Server

เมื่อเปลี่ยน profile หรือ IP ให้เริ่ม node ใหม่ด้วย environment ชุดเดียวกัน การ source ใน terminal หนึ่งไม่เปลี่ยนค่าของ process ที่เปิดอยู่แล้ว สคริปต์จะเริ่ม ROS CLI daemon หากยังไม่มี และ reuse daemon เมื่อ ROS/DDS environment และเนื้อหา XML ตรงกัน หาก config เปลี่ยน สคริปต์จะสั่งปิดเฉพาะ ROS CLI daemon อย่างสุภาพแล้วเริ่มใหม่ คำสั่ง list ปกติจึงใช้ daemon ได้ทันที:

```bash
ros2 topic list -t
```

ใช้ `--no-daemon` เมื่อต้องการตรวจแยกการทำงานของ daemon:

```bash
timeout 12s ros2 topic list --no-daemon --spin-time 5 -t
```

หากไม่ต้องการให้สคริปต์จัดการ ROS CLI daemon ให้ตั้ง `TURTLEBOT_START_ROS_DAEMON=0` ก่อน source หากมี service อื่นใช้พอร์ต daemon หรือ daemon ตอบสนองไม่ได้ สคริปต์จะแจ้งข้อผิดพลาดและไม่ฆ่า process ที่ไม่รู้จัก

การทดสอบที่ source สคริปต์เพียงเพื่อโหลด ROS environment ควรตั้ง `TURTLEBOT_START_ROS_DAEMON=0` ก่อน source แล้วจัดการ daemon ใน domain ทดสอบแยกต่างหาก เพื่อไม่ให้เริ่ม daemon ของ profile `local` บน domain `83` โดยไม่ตั้งใจ

ใช้ `source` เพื่อให้ค่าตั้งค่าอยู่ใน shell ปัจจุบัน สคริปต์จะเข้า workspace โหลด ROS และเปิด `.venv` ให้ การตั้งค่าใน terminal หนึ่งไม่ส่งต่อไปยังหน้าต่างอื่น

ใช้ `setup_demo_auto_ip.sh` เป็นสคริปต์ setup ตัวเดียว ทั้งเดโมบนเครื่องเดียวด้วย `local` และเชื่อม Robot VM ด้วย `robot` สคริปต์ใช้ `local` เป็นค่าเริ่มต้นหากไม่ใส่ argument จึงต้องระบุ `robot` ทุกครั้งที่เชื่อม Robot VM

| ค่าของ profile `local` | เหตุผล |
| --- | --- |
| ROS Jazzy และ `install-colcon` | ให้คำสั่ง ROS หาแพ็กเกจและชนิดข้อความของ workspace เจอ |
| `.venv` และ `PYTHONPATH` | ใช้ dependencies ของ intent และ Backend พร้อมไลบรารี ROS |
| `ROS_DOMAIN_ID=83` | ให้ node อยู่ในกลุ่ม ROS เดียวกันและค้นพบกันได้ |
| `RMW_IMPLEMENTATION=rmw_fastrtps_cpp` | ใช้ Fast DDS เหมือนกันทุกโปรเซส |
| `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` | ค้นหา node อัตโนมัติเฉพาะบนเครื่องนี้ |
| `FASTDDS_BUILTIN_TRANSPORTS=UDPv4` | ใช้ transport ที่เคยทดสอบว่าส่งข้อมูลข้ามโปรเซสได้ในเดโมนี้ |
| ล้าง `ROS_LOCALHOST_ONLY` และ `ROS_STATIC_PEERS` | ไม่ให้ค่า discovery เดิมขัดกับชุดนี้ |

profile `local` คือค่าเริ่มต้นและล้าง Discovery Server กับ XML overrides ก่อนใช้งาน การกลับจาก robot ใช้ `source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local` แล้วเริ่ม node ใหม่

## เปิดระบบครบทุก terminal

ชุดนี้ใช้หน้าเว็บและ Backend จริง เชื่อม intent/subtitle ผ่าน ROS ส่วนการเดินทางใช้ `mock_robot` บนเครื่องเดียวกัน เปิด Terminal 1–4 ค้างไว้ คนละหน้าต่าง ไม่ต้องเปิด `text_input_node`

ก่อนเริ่ม ต้อง build `ai_interfaces`/`agent_pkg` และติดตั้ง dependencies ของ Backend ตาม `booth_web_controller/requirements.txt` ใน venv ที่ launcher ใช้ เช่น `~/booth_web_venv` แล้ว ตั้ง `GROQ_API_KEY` ใน `.env` ของ TurtleBot workspace และ Backend แยกกัน ห้ามใส่ key ใน README หรือ commit `.env`

คำสั่งแต่ละ terminal source setup ให้ครบ และเติม source package ลง `PYTHONPATH` เพื่อใช้โค้ดล่าสุดแทนสำเนาเก่าใน `install-colcon`

### Terminal 1: mock Robot

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
export PYTHONPATH="$PWD/src/agent_pkg:$PWD/src/vlm_pkg${PYTHONPATH:+:$PYTHONPATH}"
ros2 run agent_pkg mock_robot --ros-args -p trip_duration_sec:=20.0
```

### Terminal 2: intent

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
export PYTHONPATH="$PWD/src/agent_pkg:$PWD/src/vlm_pkg${PYTHONPATH:+:$PYTHONPATH}"
ros2 run agent_pkg intent_node
```

### Terminal 3: subtitle

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
export PYTHONPATH="$PWD/src/agent_pkg:$PWD/src/vlm_pkg${PYTHONPATH:+:$PYTHONPATH}"
ros2 run agent_pkg subtitle_node
```

### Terminal 4: Backend และหน้าเว็บ

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
export PYTHONPATH="$PWD/src/agent_pkg:$PWD/src/vlm_pkg${PYTHONPATH:+:$PYTHONPATH}"
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-/booth_web_controller
ROS_PROFILE=local USE_MOCK_ROS2=false HOST=0.0.0.0 PORT=8000 bash ./run_booth.sh
```

`USE_MOCK_ROS2=false` ให้ Backend ใช้ ROS bridge จริง ส่วน Robot จำลองรันแยกใน Terminal 1 ถ้าตั้ง `true` จะเป็น standalone Backend mock และไม่ใช้ intent/subtitle ใน terminal อื่น

รอ `Uvicorn running` แล้วเปิด <http://localhost:8000> สำหรับผู้ใช้ หรือ <http://localhost:8000/staff> สำหรับเจ้าหน้าที่ ใช้ PIN ที่ตั้งใน `.env` ของ Backend

บน iPhone/iPad ให้เปิดผ่าน HTTPS URL ที่เข้าถึง Backend นี้ได้และส่งต่อ WebSocket `/ws/status` ด้วย ไมค์ต้องใช้ secure context; HTTP บน IP ของเครื่องอื่นอาจใช้ไมค์ไม่ได้ `0.0.0.0` เป็น bind address ไม่ใช่ URL สำหรับเปิดบนมือถือ ใช้ HTTPS URL เดิมที่ตั้งไว้กับระบบ

หน้าแรกกด "ขอสิทธิ์ควบคุม" ก่อน แล้วลองพูดหรือพิมพ์ `ไปจุด A`, `ไปจุด B`, `ไปจุด C` ข้อความขึ้นที่ "หุ่นยนต์ได้ยินว่า:" ส่วนใต้ไมค์แสดงสถานะการรับ/ส่งเสียง ผล intent แยกจากสถานะการเดินของ Robot

แตะไมค์หนึ่งครั้งเพื่อเริ่ม แตะอีกครั้งเพื่อหยุดและส่ง หรือกดค้างแล้วปล่อยเพื่อส่ง หากต้องฟังไฟล์เสียงที่ส่งจริง ใช้ `?debug_audio=1` เช่น <http://localhost:8000/?debug_audio=1>

visitor "กลับจุดเริ่มต้น" หรือ "กลับ start" ตีความเป็น A ส่วน Staff/Auto-return ส่ง system destination `start` พิกัด A/B/C ให้ทีม Robot map จริง

### Terminal 5: VLM พร้อมกล้อง (เลือกเปิด)

ต้องติดตั้ง dependencies และ build `vlm_pkg` ก่อน ไม่จำเป็นสำหรับทดสอบเสียง/ข้อความ/intent ดู `src/vlm_pkg/README.md` ใน TurtleBot workspace สำหรับการตั้งค่า API key และกล้อง

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
export PYTHONPATH="$PWD/src/agent_pkg:$PWD/src/vlm_pkg${PYTHONPATH:+:$PYTHONPATH}"
ros2 run vlm_pkg vlm_node --ros-args -p use_webcam:=true -p camera_index:=0
```

หากกล้องอยู่ที่ Robot และส่ง ROS image topic ให้ใช้ `-p use_webcam:=false -p image_topic:=/camera/image_raw` แทนพารามิเตอร์ webcam และเลือก profile `robot` ตามหัวข้อด้านล่าง VLM จะส่ง `/vlm/scene` ให้ subtitle ซึ่ง Backend รับจาก `/vr/subtitle` อีกทอดหนึ่ง

### Terminal 6–8: ดูข้อความ ROS (เลือกเปิด)

เปิดแต่ละคำสั่งใน terminal แยกกัน source profile เดียวกับ node ก่อนทุกครั้ง:

```bash
# Terminal 6: คำสั่งจากเว็บ
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
ros2 topic echo /guide/user_request ai_interfaces/msg/UserRequest --no-daemon --qos-reliability reliable
```

```bash
# Terminal 7: ผล intent
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
ros2 topic echo /guide/intent_result ai_interfaces/msg/IntentResult --no-daemon --qos-reliability reliable
```

```bash
# Terminal 8: subtitle
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
ros2 topic echo /vr/subtitle ai_interfaces/msg/Subtitle --no-daemon --qos-reliability reliable
```

### เปลี่ยนไปใช้ Robot จริง

ไม่เปิด Terminal 1 (`mock_robot`) เปลี่ยน `source ... local` เป็น `source ... robot` ใน terminal ของ intent, subtitle, VLM และ ROS echo และเปลี่ยน Backend เป็น:

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
export PYTHONPATH="$PWD/src/agent_pkg:$PWD/src/vlm_pkg${PYTHONPATH:+:$PYTHONPATH}"
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-/booth_web_controller
ROS_PROFILE=robot USE_MOCK_ROS2=false HOST=0.0.0.0 PORT=8000 bash ./run_booth.sh
```

ทุก process ต้องใช้ profile เดียวกัน `local` ใช้ domain 83/LOCALHOST ส่วน `robot` ใช้ domain 30/SUBNET และ Discovery Server จาก setup เดิม หาก hostname หาไม่เจอ ตั้ง `TURTLEBOT_ROBOT_IP` เป็น IP ปัจจุบันก่อน source ในทุก terminal ที่เกี่ยวข้อง ไม่ใช้ IP เก่าจากตัวอย่างโดยไม่ตรวจ

ให้ทีม Robot เปิด bridge/navigation และ map จุด A/B/C ก่อนทดสอบการเดินจริง ไม่รัน mock Action server ซ้อนกับ Robot จริง ส่วน Unity/VR เปิดจากโปรเจกต์ของทีม VR แยกต่างหาก

หยุดระบบด้วย `Ctrl+C` ในแต่ละ terminal เมื่อเปลี่ยน profile หรือ environment ให้เริ่ม process ใหม่

## ทดสอบอัตโนมัติ

หลัง setup และ build แล้ว รันชุดทดสอบโดยไม่เรียก Groq:

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider \
	-m 'not linter' src/agent_pkg/test
```

ชุดทดสอบครอบคลุม intent controller, ROS message, mock Action และ subtitle ผลนี้ไม่ยืนยันการเดินทางบน Robot จริงหรือการแสดงบน VR

## ตรวจการเชื่อม Robot หลายเครื่อง

### ชุดตั้งค่าที่เชื่อมสำเร็จ

วันที่ 19 ตุลาคม 2026 ผู้ใช้ยืนยันว่าเชื่อมกับหุ่นได้หลังใช้ `setup_demo_auto_ip.sh robot` และปิด firewall ระหว่างการ debug ด้วย จึงบันทึก firewall เป็นหนึ่งในปัจจัยที่อาจทำให้เชื่อมไม่ได้ ยังไม่ได้ทดสอบแยกว่าการปิด firewall หรือการเปลี่ยน setup เป็นสาเหตุใดโดยเฉพาะ และยังไม่ได้ระบุว่าปิด firewall ฝั่งใด

หลักฐานที่รายงานคือคำสั่งนี้รับเนื้อหา NavigationState ได้:

```bash
timeout 12s ros2 topic echo /robot/navigation_state ai_interfaces/msg/NavigationState \
	--once --qos-reliability reliable --qos-durability transient_local
```

คงชุดตั้งค่าที่เชื่อมสำเร็จนี้ไว้ตามคำขอผู้ใช้ การจัดให้เหลือสคริปต์ setup ตัวเดียวเปลี่ยนเฉพาะชื่อไฟล์ในคำแนะนำและเอกสาร ไม่เปลี่ยน logic ของสคริปต์ใหม่, XML, domain, Discovery Server, transport, QoS หรือ daemon และไม่เปลี่ยนสถานะ firewall การปรับค่าการเชื่อมต่อเพิ่มเติมให้รอคำขอจากผู้ใช้

### ตรวจสถานะและ Action

ก่อนเริ่ม ตรวจว่า WSL ติดต่อ IP ของ Robot VM ได้, firewall อนุญาต Discovery Server และ DDS endpoint traffic ทั้งสองทิศทาง, และเวลา system ของทั้งสองเครื่องตรงกัน Discovery Server ช่วยค้นหา participant; หลังพบกันแล้วข้อมูล topic/action ยังวิ่งระหว่าง endpoint โดยตรง ตรวจ heartbeat ว่า `stamp` อัปเดตต่อเนื่อง เพราะ intent ปฏิเสธ NavigationState ที่เก่ากว่า 2 วินาที

source `setup_demo_auto_ip.sh robot` แยกใน terminal ของ intent, subtitle และ ROS CLI ปิด `mock_robot` ใน domain นี้เพื่อไม่ให้มี Action server ชื่อเดียวกันซ้ำ

Backend ที่เปิด ROS node ต้องใช้ domain, Discovery Server และ interface version เดียวกันด้วย `setup_demo_auto_ip.sh` โหลด overlay ของ workspace นี้เท่านั้น จึงให้ source workspace/overlay ของ Backend ตามปกติ แล้วตั้งค่า ROS network ให้ตรงกับ profile `robot`

ตรวจรับสถานะหนึ่งข้อความโดยข้าม daemon:

```bash
timeout 12s ros2 topic echo /robot/navigation_state \
	ai_interfaces/msg/NavigationState --no-daemon --once \
	--qos-reliability reliable --qos-durability transient_local
```

จากนั้นรันซ้ำโดยเอา `--once` ออก ตรวจว่า `stamp` เปลี่ยนต่อเนื่องและใกล้เวลาปัจจุบัน `transient_local` อาจรับสถานะที่ publisher เก็บไว้ จึงต้องตรวจ heartbeat เพิ่มก่อนทดสอบ intent เมื่อครบ 12 วินาที `timeout` จะจบคำสั่งและอาจคืน exit code `124` แม้รับข้อมูลได้แล้ว

หาก echo รับข้อมูลได้แต่ `ros2 topic list` ไม่เห็น ให้รัน `timeout 12s ros2 topic list --no-daemon --spin-time 5 -t` ใน terminal เดียวกัน การระบุชื่อ topic และชนิด message ทำให้ echo สร้าง subscription ได้โดยตรง ส่วน list ต้องใช้ข้อมูล ROS graph หาก list แบบข้าม daemon เห็น topic ให้ตรวจ daemon เดิมว่ารันด้วย config เก่าหรือไม่

เมื่อรับสถานะสดได้แล้ว ให้เปิด `intent_node` และ `subtitle_node` ตามคำสั่งเดโมด้านบน การรับสถานะสำเร็จยังไม่ยืนยันการส่ง Action หรือการเดินทาง ตรวจ Action server แยกหลังเปิด daemon ด้วย config ปัจจุบันตามหัวข้อ setup:

```bash
timeout 12s ros2 action info /guide/navigate
```

เอกสาร Robot ระบุ Action goal เป็น `request_id`, `destination_id`, `valid_until` และคง result/feedback ตาม interface ใน repo แต่ยังไม่ได้เทียบไฟล์ interface จริงจาก peer จึงยังยืนยัน wire schema กับ Robot ไม่ได้ ใช้ `ros2 action send_goal` กับ integration mock ของ Robot โดยสร้าง request ID ใหม่และ deadline จาก system time ปัจจุบัน (อย่าส่ง goal จริงระหว่าง setup/local test) รับ `ABORTED`/error 15 จาก Robot ที่ยัง `NOT_READY` ถือเป็นหลักฐาน Action transport เท่านั้น ไม่ได้แปลว่าเดินสำเร็จ

ตัวอย่างสร้าง deadline 30 วินาทีและส่ง goal ในรอบ integration ที่ได้รับอนุญาตแล้ว:

```bash
read -r goal_sec goal_nanosec < <(python -c 'import time; n=time.time_ns()+30_000_000_000; print(*divmod(n, 1_000_000_000))')
ros2 action send_goal /guide/navigate ai_interfaces/action/GuideToDestination \
  "{request_id: integration-$(date +%s), destination_id: A, valid_until: {sec: $goal_sec, nanosec: $goal_nanosec}}" --feedback
```

Backend ปัจจุบันเติม `valid_until` ให้ Action ที่ส่งตรง เช่นกลับ `start` แล้ว โดยใช้ ROS clock ณ เวลาส่ง บวก `DIRECT_ACTION_VALIDITY_SEC` ซึ่งมีค่าเริ่มต้น 30 วินาที ตรวจว่า Backend ที่นำไปรันมีการตั้งค่านี้และใช้ `ai_interfaces` รุ่นเดียวกับ Robot หากเปลี่ยน interface ให้ rebuild workspace ที่เกี่ยวข้อง แล้วหยุดและเริ่ม process ที่โหลด interface เก่าขึ้นใหม่

intent ยังยอมรับบูธถัดไปหลัง `ARRIVED` แต่คู่มือ Robot กำหนดให้กลับ `start` ก่อน จึงควรทดสอบหนึ่ง goal ต่อรอบ ส่งกลับ `start` และรอ `HOME` พร้อม `ready_for_goal: true` ก่อนเริ่มรอบถัดไป หากต้องการให้ intent ใช้กติกาเดียวกับ Robot ให้ตั้ง `DEFAULT_DISPATCH_POLICY` เป็น `DispatchPolicy(allow_next_goal_after_arrival=False)` ใน `src/agent_pkg/agent_pkg/intent_logic/policy.py`
