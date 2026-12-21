# คู่มือการติดตั้งและใช้งาน (ROS 2 Jazzy)

เอกสารนี้รวมขั้นตอนติดตั้ง, build, เลือก ROS profile, คำสั่งรันจริง (LAN / Tailscale), รันเดโมกับ Backend และรันชุดทดสอบอัตโนมัติ สำหรับภาพรวมระบบดูที่ [README หลัก](../README.md) และกรณีพบปัญหาดูที่ [คู่มือแก้ไขปัญหา](troubleshooting.md)

## สารบัญ

- [ติดตั้งและ build](#ติดตั้งและ-build)
- [ตั้งค่า .env และบัญชี API](#ตั้งค่า-env-และบัญชี-api)
- [เลือก ROS profile](#เลือก-ros-profile)
- [รันกับ Robot จริงผ่าน LAN (ค่าที่ใช้ล่าสุด)](#รันกับ-robot-จริงผ่าน-lan-ค่าที่ใช้ล่าสุด)
- [รันกับ Robot จริงผ่าน Tailscale](#รันกับ-robot-จริงผ่าน-tailscale)
- [เลือกโหมด subtitle (standard / friendly)](#เลือกโหมด-subtitle-standard--friendly)
- [คำสั่ง echo ตรวจ topic และ link probe](#คำสั่ง-echo-ตรวจ-topic-และ-link-probe)
- [รันเดโมกับ Backend ด้วย mock Robot](#รันเดโมกับ-backend-ด้วย-mock-robot)
- [ทดสอบอัตโนมัติ](#ทดสอบอัตโนมัติ)

---

## ติดตั้งและ build

ระบบใช้ **Ubuntu 24.04**, **ROS 2 Jazzy**, **Python 3.12** และ **Bash**

### 1. เตรียม ROS 2 และ clone

ติดตั้ง [ROS 2 Jazzy บน Ubuntu](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html) ก่อน แล้วรัน:

```bash
sudo apt update
sudo apt install -y git build-essential python3-dev python3-venv python3-pip \
  ros-dev-tools ros-jazzy-rmw-fastrtps-cpp
mkdir -p ~/ros2_ws
cd ~/ros2_ws
git clone https://github.com/Lilieay/turtlebot-llm.git
git clone https://github.com/sirkrid10/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-.git
```

วางทั้งสอง repository ไว้ข้างกันตามตัวอย่าง

### 2. ติดตั้ง dependencies ฝั่ง LLM

รัน `sudo rosdep init` เฉพาะเครื่องที่ยังไม่เคยตั้งค่า rosdep จากนั้นรัน:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
rosdep update
rosdep install --from-paths src/ai_interfaces src/agent_pkg \
  --ignore-src --rosdistro jazzy -y
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install groq 'anyio<4' python-dotenv pytest
cp -n .env.example .env
nano .env
```

ส่วน dependencies กล้องและ VLM ดูที่ [คู่มือ VLM](../src/vlm_pkg/README.md)

### 3. Build ลง `install-colcon`

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source .venv/bin/activate
colcon --log-base log-colcon build --build-base build-colcon \
  --install-base install-colcon --packages-select ai_interfaces agent_pkg \
  --cmake-args -DAMENT_CMAKE_SYMLINK_INSTALL=OFF
```

- หากแก้เฉพาะ `agent_pkg` (ไม่เปลี่ยน ROS message/action) สามารถ build เฉพาะ `--packages-select agent_pkg` ได้
- หลัง build ต้องปิดและเปิด node ใหม่เพื่อโหลดโค้ดล่าสุด หากเปลี่ยน `ai_interfaces` ต้อง rebuild ทุกเครื่องที่ใช้ชนิดข้อความนั้นด้วย

### 4. เตรียม Backend (repo ข้างเคียง)

```bash
python3 -m venv --system-site-packages ~/booth_web_venv
source ~/booth_web_venv/bin/activate
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-/booth_web_controller
python -m pip install -r requirements.txt
cp -n .env.example .env
nano .env
```

ตั้ง API key ของ Backend, Staff PIN และ `START_BOOTH_ID=D` ใน `.env` ของ Backend แยกจาก `.env` ฝั่ง LLM

---

## ตั้งค่า `.env` และบัญชี API

ใน `.env` ของ `turtlebot-llm` แยกบัญชี Groq ระหว่าง Intent และ Subtitle เพื่อไม่ให้แย่งโควตากัน:

```dotenv
GROQ_API_KEY=คีย์บัญชีสำหรับ_intent
GROQ_SUBTITLE_API_KEY=คีย์อีกบัญชีสำหรับ_subtitle
```

- `intent_node` ใช้ `GROQ_API_KEY` เท่านั้น
- `subtitle_node` ใช้ `GROQ_SUBTITLE_API_KEY` เท่านั้น (ไม่ย้อนใช้ `GROQ_API_KEY` หากปล่อยว่างจะไม่เรียก subtitle API และใช้ข้อความจาก catalog แทน)
- **Google Gemini fallback (ปิดเป็นค่าเริ่มต้น):** สำรองเฉพาะเมื่อ Groq ตอบ HTTP 429 โดยตั้ง `GOOGLE_API_KEY` และ `GOOGLE_FALLBACK_ENABLED=true` ดูรายละเอียดทั้งหมดใน [คู่มือ Google fallback](google_fallback.md)

---

## เลือก ROS profile

| Profile | Domain | Discovery | ใช้กับ |
| --- | --- | --- | --- |
| LAN (`setup_demo_auto_ip.sh robot`) | 30 | SUBNET, Fast DDS SUPER_CLIENT, Discovery Server `IP:11811` | Robot จริงบนวง LAN เดียวกัน |
| Tailscale (`setup_tailscale_ros.sh`) | 30 | SUPER_CLIENT ผ่าน Tailscale IP | Robot จริงผ่าน Tailscale |
| `local` (`setup_demo_auto_ip.sh local`) | 83 | LOCALHOST, UDPv4 | mock Robot บนเครื่องเดียวกัน |

ทุก process ที่ต้องสื่อสารกันต้องใช้ profile, Discovery Server และเวอร์ชันของ `ai_interfaces` เดียวกัน การ `source` ใน terminal หนึ่งไม่เปลี่ยน environment ของ process ที่เปิดค้างไว้

---

## รันกับ Robot จริงผ่าน LAN (ค่าที่ใช้ล่าสุด)

ฝั่ง Robot ต้องเปิด Discovery Server (`172.16.15.12:11811`, domain 30 — เปลี่ยน IP ตามหน้างานจริง), Robot Bridge และ Nav2 พร้อม map จุด `A/B/C/D` ก่อน และห้ามเปิด `mock_robot` บน domain ของหุ่นจริง

### วิธีที่ 1: ให้ Backend จัดการ Intent/Subtitle อัตโนมัติ

เปิดเพียง Backend ไม่เปิด node ซ้อน:

```bash
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-
unset TURTLEBOT_SETUP_SCRIPT TURTLEBOT_FASTDDS_PROFILE ROBOT_SUPER_CLIENT_XML
MANAGE_AGENT_NODES=true bash booth_web_controller/run_robot.sh 172.16.15.12
```

### วิธีที่ 2: เปิดแยก Terminal (หรือใช้ `run_robot.sh`)

เปิด Intent และ Subtitle พร้อมกันด้วยสคริปต์เดียว:

```bash
bash ~/ros2_ws/turtlebot-llm/run_robot.sh 172.16.15.12
```

หรือเปิดแยกแต่ละ terminal (เปลี่ยน IP ให้ตรงหน้างาน):

```bash
# Terminal 1: intent_node
export TURTLEBOT_ROBOT_IP=172.16.15.12
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
ros2 run agent_pkg intent_node

# Terminal 2: subtitle_node
export TURTLEBOT_ROBOT_IP=172.16.15.12
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
ros2 run agent_pkg subtitle_node

# Terminal 3: Backend
export TURTLEBOT_ROBOT_IP=172.16.15.12
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-/booth_web_controller
ROS_PROFILE=robot USE_MOCK_ROS2=false HOST=0.0.0.0 PORT=8000 bash ./run_booth.sh
```

เปิด VLM จากกล้อง Robot (ตัวเลือกเสริม การนำทางทำงานต่อได้แม้ไม่เปิด VLM):

```bash
export TURTLEBOT_ROBOT_IP=172.16.15.12
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
ros2 run vlm_pkg vlm_node --ros-args \
  -p use_webcam:=false -p image_topic:=/camera/image_raw -p interval_sec:=30.0
```

เปิดหน้าเว็บที่ <http://localhost:8000> หรือหน้า Staff ที่ <http://localhost:8000/staff> และเชื่อม VR ที่ `ws://<Backend-IP>:8000/ws/vr/subtitle`

---

## รันกับ Robot จริงผ่าน Tailscale

ใช้เมื่อฝั่ง Robot เปิด Tailscale profile (Discovery Server `100.127.193.83:11811`, domain 30) โดยใช้ Tailscale **ภายใน Ubuntu WSL** และ disconnect Tailscale ฝั่ง Windows ดูรายละเอียดเพิ่มเติมใน [คู่มือ Tailscale](../tools/tailscale/README_LLM_TH.md)

### เตรียม Tailscale ใน WSL

```bash
tailscale status
tailscale ip -4
tailscale ping 100.127.193.83
```

หากยังไม่เชื่อมต่อ:

```bash
sudo systemctl start tailscaled
sudo tailscale up
```

### เปิดระบบ 3 Terminal

```bash
# Terminal 1: Intent (ใช้ clock_skew_sec=0.6 ตามค่า launcher)
cd ~/ros2_ws/turtlebot-llm
bash ./run_tailscale.sh intent

# Terminal 2: Subtitle
cd ~/ros2_ws/turtlebot-llm
bash ./run_tailscale.sh subtitle

# Terminal 3: Backend
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-
bash booth_web_controller/run_tailscale.sh
```

- หาก Discovery VM เปลี่ยน Tailscale IP ให้ส่ง IP ใหม่เป็น argument สุดท้ายของทั้งสามคำสั่ง หรือ export `TURTLEBOT_TAILSCALE_SERVER_IP` ค่าเดียวกันทุก terminal
- ห้าม `source setup_demo_auto_ip.sh` ทับหลัง setup Tailscale หากต้องสลับกลับ LAN ให้หยุดชุดเดิมเมื่อไม่มี Goal ค้างก่อน

---

## เลือกโหมด subtitle (`standard` / `friendly`)

ค่าเริ่มต้นตอนเปิด `subtitle_node` คือ `standard` (ข้อความจาก catalog) หากต้องการเปิดโหมด `friendly` (ตอบคำคุยทั่วไปอย่างเป็นมิตร แต่ยังใช้ข้อความจาก catalog สำหรับสถานะนำทางและข้อผิดพลาด) สามารถสลับระหว่างรันได้โดยไม่แก้สคริปต์ (หรือกดเลือกจากหน้า Staff):

```bash
# กรณีใช้ LAN ให้ source ./setup_demo_auto_ip.sh robot แทน
cd ~/ros2_ws/turtlebot-llm
source ./setup_tailscale_ros.sh
ros2 param set /subtitle_node subtitle_mode friendly
ros2 param get /subtitle_node subtitle_mode --no-daemon --spin-time 3
```

สลับกลับด้วย `ros2 param set /subtitle_node subtitle_mode standard` ค่านี้ไม่เก็บข้ามการ restart node จึงต้องเลือกใหม่ทุกครั้งหลัง restart Subtitle

---

## คำสั่ง echo ตรวจ topic และ link probe

### ตรวจการเชื่อมต่อแบบไม่ส่ง Goal (Read-only Probe)

**ผ่าน LAN:**

```bash
cd ~/ros2_ws/turtlebot-llm
unset TURTLEBOT_FASTDDS_PROFILE ROBOT_SUPER_CLIENT_XML
export TURTLEBOT_ROBOT_IP=172.16.15.12
source ./setup_demo_auto_ip.sh robot
python3 tools/robot_vm_link_probe.py --samples 10 --timeout 5 --warmup-sec 2
```

**ผ่าน Tailscale:**

```bash
cd ~/ros2_ws/turtlebot-llm
source ./setup_tailscale_ros.sh
python3 tools/tailscale/robot_vm_link_probe.py \
  --samples 10 --timeout 5 --warmup-sec 2 \
  --output /tmp/llm_vm_tailscale_link.json
ros2 param get /intent_node clock_skew_sec --no-daemon --spin-time 10
```

ตรวจปลายทางที่ฝั่งหุ่นรองรับ (ต้องมี `A B C D`):

```bash
ros2 param get /robot_bridge_node valid_destinations
```

### ดูข้อความบน ROS topics (Echo)

`source` profile ที่ใช้อยู่ (`./setup_demo_auto_ip.sh robot` หรือ `./setup_tailscale_ros.sh`) ก่อนรันแต่ละคำสั่งใน terminal แยก:

```bash
# คำขอจาก Frontend
ros2 topic echo /guide/user_request ai_interfaces/msg/UserRequest --no-daemon

# ผลตีความ intent
ros2 topic echo /guide/intent_result ai_interfaces/msg/IntentResult --no-daemon

# สถานะ Robot
ros2 topic echo /robot/navigation_state ai_interfaces/msg/NavigationState \
  --no-daemon --qos-reliability reliable --qos-durability volatile

# Subtitle ที่ส่งไป Backend / VR
ros2 topic echo /vr/subtitle ai_interfaces/msg/Subtitle --no-daemon
```

ใช้ `request_id` จับคู่คำขอ ผล intent และสถานะ Robot ผล `NAVIGATE` ยืนยันเฉพาะการตีความ ต้องดู `NavigationState` และ Action terminal result ร่วมกัน

---

## รันเดโมกับ Backend ด้วย mock Robot

ใช้ profile `local` (domain 83) ทั้งชุดบนเครื่องเดียวกัน ห้ามเปิดร่วมกับ domain ของหุ่นจริง:

```bash
# Terminal 1: mock Robot
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
ros2 run agent_pkg mock_robot --ros-args -p trip_duration_sec:=20.0

# Terminal 2: intent
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
ros2 run agent_pkg intent_node

# Terminal 3: subtitle
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
ros2 run agent_pkg subtitle_node

# Terminal 4: Backend
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-/booth_web_controller
ROS_PROFILE=local USE_MOCK_ROS2=false HOST=0.0.0.0 PORT=8000 bash ./run_booth.sh
```

---

## ทดสอบอัตโนมัติ

### ทดสอบชุด offline (ไม่เรียก API จริง)

```bash
TURTLEBOT_START_ROS_DAEMON=0 source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
export PYTHONPATH="$PWD/src/agent_pkg${PYTHONPATH:+:$PYTHONPATH}"
export ROS_LOG_DIR=/tmp/turtlebot-tests
python -m pytest -q -p no:cacheprovider -m 'not linter' src/agent_pkg/test
```

### ประเมิน prompt กับโมเดลจริง (inference-only ไม่ส่ง ROS Goal)

คำสั่งนี้เรียก Groq API จริงและใช้โควตา:

```bash
python -m agent_pkg.testing.intent_evaluation --split stations_abcd
```

รายละเอียดการทดสอบ VLM ดูใน [src/vlm_pkg/README.md](../src/vlm_pkg/README.md) และ [src/vlm_pkg/QA.md](../src/vlm_pkg/QA.md)
