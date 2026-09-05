# TurtleBot LLM Workspace

ROS 2 workspace สำหรับทดลองรับคำสั่งภาษาธรรมชาติ แล้วใช้ LLM แปลงเป็นคำสั่งระดับสูงสำหรับหุ่นยนต์

สถานะปัจจุบันของโปรเจกต์รองรับคำสั่ง `GO_TO`, `STOP` และ `WAIT` ผ่าน Groq โดยรับข้อความจาก ROS topic และส่งผลลัพธ์เป็น custom message `HighLevel.msg`

## การทำงานปัจจุบัน

```mermaid
flowchart LR
    terminal["input_node<br/>Terminal input"]
    future["Input node อื่นในอนาคต<br/>เช่น Speech-to-Text"]
    agent["agent_node<br/>Validate + publish"]
    groq["GroqModel<br/>groq/compound"]
    output["Output consumer<br/>input_node / Robot controller"]

    terminal -->|"/agent/input<br/>std_msgs/String"| agent
    future -->|"/agent/input<br/>std_msgs/String"| agent
    agent -->|"ข้อความผู้ใช้"| groq
    groq -->|"JSON action"| agent
    agent -->|"/agent/output<br/>ai_interfaces/HighLevel"| output
```

ตัวอย่างผลลัพธ์:

```yaml
command: GO_TO
destination: ห้องครัว
```

สำหรับ `STOP` และ `WAIT` ค่า `destination` จะเป็น string ว่าง

## Packages

| Package | หน้าที่ |
| --- | --- |
| `agent_pkg` | รับข้อความ เรียก Groq ตรวจผลลัพธ์ และ publish คำสั่งระดับสูง |
| `ai_interfaces` | เก็บ ROS custom message `HighLevel.msg` |
| `vlm_pkg` | โครง package สำหรับงาน Vision-Language Model ในอนาคต ปัจจุบันยังไม่มี node ที่ใช้งาน |

โครงสร้างส่วนหลักของ `agent_pkg`:

```text
agent_pkg/
├── agent_node.py   # ROS subscriptions, publisher และ validation
├── groq_model.py   # Groq client, model และ system prompt
└── input_node.py   # รับคำสั่งจาก terminal และแสดงผลลัพธ์
```

## Requirements

- Ubuntu 22.04
- ROS 2 Humble
- Python 3.10
- Groq API key
- `colcon` และ `rosdep`

## ติดตั้ง

Clone repository และเข้า workspace:

```bash
git clone https://github.com/Lilieay/turtlebot-llm.git turtlebot_llm_ws
cd turtlebot_llm_ws
```

ติดตั้ง ROS dependencies:

```bash
source /opt/ros/humble/setup.bash
rosdep install --from-paths src --ignore-src -r -y
```

ติดตั้ง Python dependencies:

```bash
python3 -m pip install --user groq 'anyio<4' python-dotenv
```

สร้างไฟล์ environment:

```bash
cp .env.example .env
```

แก้ `.env` แล้วใส่ API key:

```dotenv
GROQ_API_KEY=YOUR_API_KEY_HERE
```

ห้าม commit ไฟล์ `.env` หรือ API key ขึ้น repository โดย `.env` ถูกกำหนดไว้ใน `.gitignore` แล้ว

## Build

รันจาก workspace root:

```bash
source /opt/ros/humble/setup.bash
colcon build --symlink-install
source install/setup.bash
```

เมื่อแก้ `HighLevel.msg` ต้อง build `ai_interfaces` และ package ที่ใช้งานใหม่:

```bash
colcon build --packages-select ai_interfaces agent_pkg --symlink-install
source install/setup.bash
```

## วิธีใช้งาน

เปิด terminal ที่ 1 จาก workspace root แล้วรัน agent:

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 run agent_pkg agent_node
```

เปิด terminal ที่ 2 จาก workspace root แล้วรัน terminal input:

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
stty iutf8
ros2 run agent_pkg input_node
```

ลองพิมพ์คำสั่ง:

```text
ไปห้องครัว
หยุด
รอก่อน
```

พิมพ์ `/quit` เพื่อปิด `input_node` หรือกด `Ctrl+C` เพื่อหยุดแต่ละ node

## ROS interfaces

| Topic | Message type | Publisher | Subscriber |
| --- | --- | --- | --- |
| `/agent/input` | `std_msgs/msg/String` | `input_node` หรือ node ภายนอก | `agent_node` |
| `/agent/output` | `ai_interfaces/msg/HighLevel` | `agent_node` | `input_node` หรือ robot controller ในอนาคต |

ตรวจ definition ของ `HighLevel.msg`:

```bash
ros2 interface show ai_interfaces/msg/HighLevel
```

ผลลัพธ์:

```text
string command
string destination
```

ส่งคำสั่งโดยไม่ใช้ `input_node`:

```bash
ros2 topic pub --once /agent/input std_msgs/msg/String "{data: 'ไปห้องครัว'}"
```

ดูผลลัพธ์โดยตรง:

```bash
ros2 topic echo /agent/output ai_interfaces/msg/HighLevel
```

ดู topic และชนิด message ที่กำลังทำงาน:

```bash
ros2 topic list
ros2 topic info /agent/input
ros2 topic info /agent/output
```

## Tests

```bash
colcon test --packages-select ai_interfaces agent_pkg
colcon test-result --verbose
```

## Troubleshooting

### ไม่พบ `agent_pkg` หรือ `HighLevel.msg`

ตรวจว่า build และ source workspace ล่าสุดแล้ว:

```bash
source /opt/ros/humble/setup.bash
colcon build --packages-select ai_interfaces agent_pkg --symlink-install
source install/setup.bash
```

### ไม่พบ Groq API key

ตรวจว่า `.env` อยู่ที่ workspace root และรัน node จาก workspace นี้ หรือกำหนดค่าใน terminal โดยตรง:

```bash
export GROQ_API_KEY='YOUR_API_KEY_HERE'
```

### พิมพ์ภาษาไทยแล้วเกิด `UnicodeDecodeError`

ตรวจ locale:

```bash
locale charmap
```

ค่าที่คาดหวังคือ `UTF-8` จากนั้นเปิด UTF-8-aware erase handling ก่อนรัน `input_node`:

```bash
stty iutf8
ros2 run agent_pkg input_node
```

คำสั่งนี้ช่วยป้องกัน Backspace ลบอักษรไทยเพียงบาง byte แล้วทิ้ง UTF-8 ที่ไม่สมบูรณ์ไว้ใน stdin

## ข้อจำกัดปัจจุบัน

- รองรับ Groq เพียง provider เดียว และใช้โมเดล `groq/compound`
- การเรียกโมเดลเป็น synchronous จึงประมวลผล input ทีละรายการ
- `STOP` ยังต้องผ่าน LLM จึงไม่ควรใช้แทน emergency stop ของหุ่นยนต์จริง
- ยังไม่มี node ที่นำ `/agent/output` ไปควบคุม Nav2 หรือฮาร์ดแวร์จริง
- `vlm_pkg` ยังเป็นเพียงโครง package และยังไม่เชื่อมกับ `agent_node`

โปรเจกต์นี้จึงยังอยู่ในขั้น prototype และไม่ควรใช้เป็น safety controller โดยตรง
