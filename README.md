# TurtleBot3 LLM workspace

รับข้อความจาก Backend แล้วใช้ Groq แปลเป็นคำสั่งนำทาง ส่ง ROS 2 Action ให้ Robot และสร้าง subtitle จากสถานะ Robot กับคำบรรยายภาพของ VLM

คู่มือนี้ใช้ Ubuntu 24.04, ROS 2 Jazzy, Python 3.12 และ Bash เดโมใช้ Backend จริงกับ mock Robot ส่งข้อความผ่านหน้าเว็บ ส่วนเสียง, VLM, VR และ Robot จริงต้องทดสอบแยก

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

intent รองรับบูธคอม `booth_09` และบูธคณิต `booth_10` ส่วน `start` เป็นปลายทางสำหรับคำสั่งระบบ ไม่อยู่ในรายการปลายทางของ visitor intent

`/guide/intent_result` รายงานผลการตีความจาก `intent_node` สำหรับ ROS subscriber และการตรวจด้วย `ros2 topic echo` เท่านั้น `NAVIGATE` แสดงปลายทางที่ตีความได้ แต่สถานะ Action กับตำแหน่ง Robot ยังคงมาจาก Robot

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

เมื่อเปลี่ยน profile หรือ IP ให้เริ่ม node ใหม่ด้วย environment ชุดเดียวกัน การ source ใน terminal หนึ่งไม่เปลี่ยนค่าของ process ที่เปิดอยู่แล้ว สคริปต์ใหม่ไม่เริ่ม ROS CLI daemon โดยค่าเริ่มต้น ให้ตรวจ topic โดยข้าม daemon:

```bash
timeout 12s ros2 topic list --no-daemon --spin-time 5 -t
```

หากต้องใช้คำสั่งที่อาศัย daemon เช่น `ros2 action info` ให้เปิด daemon ด้วย config ปัจจุบัน:

```bash
export TURTLEBOT_START_ROS_DAEMON=1
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
```

สคริปต์จะพยายามหยุด daemon เดิมภายใน 6 วินาทีและเริ่มใหม่ภายใน 12 วินาที หากแสดง `[WARN]` ให้ใช้คำสั่งตรวจ topic แบบ `--no-daemon` ต่อ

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

เปิดงานตามลำดับและค้างทุก terminal ไว้ เปิด echo ก่อนส่งข้อความจากเว็บ

### Terminal 1: mock Robot

```bash
ros2 run agent_pkg mock_robot
```

### Terminal 2: intent_node

```bash
ros2 run agent_pkg intent_node
```

เปิด Terminal แยกเพื่อดูผลการตีความก่อนส่งคำขอ:

```bash
ros2 topic echo /guide/intent_result ai_interfaces/msg/IntentResult --no-daemon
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

`--no-daemon` ใช้ environment ของ terminal ปัจจุบัน ส่วน `reliable` ใช้ QoS ตรงกับ publisher ของเดโม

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
  "{request_id: integration-$(date +%s), destination_id: booth_09, valid_until: {sec: $goal_sec, nanosec: $goal_nanosec}}" --feedback
```

Backend ปัจจุบันเติม `valid_until` ให้ Action ที่ส่งตรง เช่นกลับ `start` แล้ว โดยใช้ ROS clock ณ เวลาส่ง บวก `DIRECT_ACTION_VALIDITY_SEC` ซึ่งมีค่าเริ่มต้น 30 วินาที ตรวจว่า Backend ที่นำไปรันมีการตั้งค่านี้และใช้ `ai_interfaces` รุ่นเดียวกับ Robot หากเปลี่ยน interface ให้ rebuild workspace ที่เกี่ยวข้อง แล้วหยุดและเริ่ม process ที่โหลด interface เก่าขึ้นใหม่

intent ยังยอมรับบูธถัดไปหลัง `ARRIVED` แต่คู่มือ Robot กำหนดให้กลับ `start` ก่อน จึงควรทดสอบหนึ่ง goal ต่อรอบ ส่งกลับ `start` และรอ `HOME` พร้อม `ready_for_goal: true` ก่อนเริ่มรอบถัดไป หากต้องการให้ intent ใช้กติกาเดียวกับ Robot ให้ตั้ง `DEFAULT_DISPATCH_POLICY` เป็น `DispatchPolicy(allow_next_goal_after_arrival=False)` ใน `src/agent_pkg/agent_pkg/intent_logic/policy.py`
