# ai_interfaces

ชนิดข้อมูล ROS 2 สำหรับแผน Ubuntu 24.04 + Jazzy ที่ทีมตกลง ใช้ร่วมกันบนเครื่อง Backend, LLM, Robot, VLM และ VR adapter แพ็กเกจนี้สร้างชนิดข้อมูล ส่วน node รับส่งต้องทำในแพ็กเกจของแต่ละคน

## โครงสร้างและผู้ใช้งาน

```text
ai_interfaces/
├── msg/
│   ├── UserRequest.msg
│   ├── IntentResult.msg
│   ├── IntentDispatch.msg
│   ├── NavigationState.msg
│   ├── SceneObservation.msg
│   └── Subtitle.msg
├── action/GuideToDestination.action
├── CMakeLists.txt             # รายการ interface ที่สร้างและ dependencies
├── package.xml               # ข้อมูลแพ็กเกจและ dependencies
└── README.md
```

| ไฟล์ | ผู้ส่ง → ผู้รับ | ช่องทาง ROS 2 |
| --- | --- | --- |
| `UserRequest.msg` | Backend → `intent_node` | `/guide/user_request` |
| `IntentResult.msg` | `intent_node` → ROS subscribers | `/guide/intent_result` |
| `IntentDispatch.msg` | `intent_node` → Backend Staff inspection | `/guide/intent_dispatch` |
| `NavigationState.msg` | Robot → `intent_node`, `subtitle_node` | `/robot/navigation_state` |
| `SceneObservation.msg` | VLM → `subtitle_node` | `/vlm/scene` |
| `Subtitle.msg` | `subtitle_node` → VR หรือ adapter | `/vr/subtitle` |
| `GuideToDestination.action` | `intent_node` เป็น client, Robot เป็น server | `/guide/navigate` |

ชนิดเต็มใช้ `ai_interfaces/msg/UserRequest`, `ai_interfaces/msg/IntentResult` หรือ `ai_interfaces/action/GuideToDestination` ชื่อช่องทางอยู่ในการตั้งค่า node ไม่ได้ถูกกำหนดโดยไฟล์ interface

## ตัวอย่างข้อมูล

เวลาในตัวอย่างเป็นค่าจำลอง หน่วย `sec` คือวินาที และ `nanosec` คือเศษนาโนวินาที ทุกเครื่องต้องใช้ฐานเวลาเดียวกันและซิงก์นาฬิกา เมื่อตรวจความสดของสถานะหรือภาพให้ใช้เวลาต้นทางปัจจุบัน

### UserRequest.msg

Backend สร้าง `request_id` ที่ไม่ซ้ำ ระบุ `session_id` ของผู้ใช้ และดูแลการรีเซ็ต/นับเวลา session เมื่อรับคำขอ ฝั่ง LLM รับข้อความไปประมวลผลต่อโดยไม่กำหนดอายุคำขอ `session_id` ใช้เป็นข้อมูลอ้างอิง

```yaml
request_id: req-001
session_id: s01
text: "พาไปบูธคอมพิวเตอร์"
```

### IntentResult.msg

`intent_node` ส่งผลการตีความหนึ่งครั้งต่อคำขอที่รับไปประมวลผล `NAVIGATE` ระบุปลายทางที่ตีความได้เท่านั้น ไม่ยืนยันว่า Action ถูกส่งหรือ Robot รับงาน ส่วน `CLARIFY` และ `UNSUPPORTED` ใช้ `message` แสดงคำถามหรือเหตุผล `FAILED` ใช้ `error_code` ซึ่งไม่มีข้อความดิบจาก provider

```yaml
stamp: {sec: 1792034402, nanosec: 0}
request_id: req-001
session_id: s01
status: 2
destination_id: ""
message: "ต้องการไปบูธไหนครับ?"
error_code: ""
```

ค่า `status` คือ `1` สำหรับ `NAVIGATE`, `2` สำหรับ `CLARIFY`, `3` สำหรับ `UNSUPPORTED` และ `4` สำหรับ `FAILED` ดูชื่อค่าพร้อมชนิดข้อมูลได้ด้วย `ros2 interface show ai_interfaces/msg/IntentResult`

### IntentDispatch.msg

ข้อมูลตรวจการส่ง Action จาก Intent เท่านั้น ใช้ `request_id` และ `session_id` เดียวกับคำขอ ค่า `SENT=1` หมายถึงการเรียกส่ง Action คืน future แล้ว ไม่ยืนยันการตอบรับหรือการเคลื่อนที่ ค่า `UNKNOWN=2` หมายถึงเกิด exception ระหว่างส่ง ซึ่งอาจส่งถึง Robot แล้ว

ข้อความนี้ใช้ Reliable, Volatile, Depth 10 และส่งหนึ่งครั้งหลังเรียกส่ง Action คำขอที่จบก่อนส่ง Action ไม่มีข้อความนี้ Backend ใช้ผล `CLARIFY`, `UNSUPPORTED` หรือ `FAILED` แสดงว่าไม่ได้ส่ง หากมี `NAVIGATE` แต่ไม่มีข้อมูลตรวจการส่ง ให้แสดงว่ายังไม่ได้รับข้อมูลยืนยัน

```yaml
stamp: {sec: 1792034402, nanosec: 0}
request_id: req-001
session_id: s01
destination_id: B
status: 1
```

Build `ai_interfaces` และ `agent_pkg` บนเครื่อง Backend/LLM ก่อนเปิด Intent และ Backend รุ่นนี้ Message เดิมและ `GuideToDestination.action` ไม่เปลี่ยน

### NavigationState.msg

Robot ส่งสถานะจริง พร้อม `request_id` เดียวกับ Goal และ `stamp` ที่ Robot ยืนยันสถานะนั้น ระยะเป็นเมตร ใช้ `-1.0` เมื่อไม่ทราบ ระบุรหัสคำขอและปลายทางเป็น `""` เมื่อไม่มีงานที่เกี่ยวข้อง

```yaml
stamp: {sec: 1792034402, nanosec: 0}
request_id: req-001
destination_id: A
phase: NAVIGATING
ready_for_goal: false
distance_remaining_m: 2.4
error_code: 0
error_msg: ""
```

`phase` ใช้ `NOT_READY`, `READY`, `NAVIGATING`, `ARRIVED`, `RETURNING_HOME`, `HOME`, `CANCELED`, `FAILED`, `UNKNOWN` ตามสถานะจริง Robot Bridge A/B/C/D ใช้ `READY`, `NAVIGATING`, `ARRIVED` เป็นลำดับหลัก งานถัดไปต้องรอ `ready_for_goal: true` และสถานะใหม่หลัง Action เดิมจบ การกลับ A จบด้วย ARRIVED เช่นกัน ส่วน HOME และ RETURNING_HOME คงไว้สำหรับผู้ส่งเดิม

### SceneObservation.msg

VLM คัด `header` จากภาพต้นทาง จึงได้เวลาถ่ายภาพกับชื่อเฟรมกล้องเดิม ส่วน `generated_at` คือเวลาสร้างคำบรรยายเสร็จ `observation_id` ระบุผลสังเกตแต่ละครั้ง

```yaml
header:
  stamp: {sec: 1792034400, nanosec: 0}
  frame_id: camera_optical_frame
observation_id: obs-042
generated_at: {sec: 1792034401, nanosec: 0}
description: "เห็นคนอยู่ด้านหน้า"
```

### Subtitle.msg

VR แสดง `text` ล่าสุดและล้างเมื่อถึง `stamp + ttl` อายุข้อความต้องไม่เกินอายุข้อมูลต้นทางที่ใช้ รหัสอ้างอิงเป็น `""` ถ้าไม่ได้ใช้ข้อมูลแหล่งนั้น

```yaml
stamp: {sec: 1792034402, nanosec: 0}
request_id: req-001
observation_id: obs-042
text: "เห็นคนด้านหน้า กำลังนำทางไปบูธคอมพิวเตอร์"
ttl: {sec: 3, nanosec: 0}
```

กติกาล้างทันทีใช้ `text: ""` และ `ttl` เป็นศูนย์ หากไม่มีการเปลี่ยนแปลงให้ไม่ส่งเพิ่ม ผู้รับทิ้งข้อความที่หมดอายุและข้อความที่ `stamp` เก่ากว่าข้อความล่าสุด

```yaml
stamp: {sec: 1792034403, nanosec: 0}
request_id: ""
observation_id: ""
text: ""
ttl: {sec: 0, nanosec: 0}
```

### GuideToDestination.action

Robot เก็บพิกัดและแปลง `destination_id` ไปเรียก Nav2 ใช้ `A`, `B`, `C`, `D` เท่านั้น การกลับจุดเริ่มต้นส่ง `D` เช่นเดียวกับการนำทางทั่วไป ตัวอย่างเรียง Goal, Result, Feedback ตามไฟล์ โดย Result กับ Feedback เป็นข้อมูลคนละช่วงของงาน

```yaml
# Goal: intent_node ส่งให้ Robot
request_id: req-001
destination_id: A
valid_until: {sec: 1792034430, nanosec: 0}
---
# Result: Robot ส่งเมื่องานจบ
error_code: 0
error_msg: ""
---
# Feedback: Robot ส่งระหว่างเดิน
distance_remaining_m: 2.4
```

Goal มี `request_id`, `destination_id` และ `valid_until` Robot ตรวจปลายทางและความพร้อมตามหน้าที่ของตน ค่า `error_code: 0` หมายถึงไม่มีข้อผิดพลาด ต้องอ่าน terminal status ของ Action ร่วมด้วย การยกเลิกใช้กลไก cancel ของ Action โดยไม่ต้องสร้าง `Cancel.msg` เพิ่ม รหัส error อื่นให้ทีม Robot ระบุร่วมกัน

## สิ่งที่ยังต้องตกลงเพิ่ม

Backend ดูแลการรับคำขอและเวลา session ฝั่ง LLM ไม่ตรวจสิทธิ์จาก `session_id` และไม่ตัดคำขอที่รับแล้วด้วยเส้นตายระหว่างรอโมเดล ช่องทางสำหรับเหตุการณ์จบ session และลำดับ cancel งานเดิม → ยืนยันผล → กลับ `A` ยังต้องตกลงกับทีม การกดออกหลังรับคำขอไม่อยู่ในขอบเขตรอบนี้

UserRequest ไม่มี `valid_until` ส่วน Action Goal ยังคงมี `valid_until` สำหรับ Robot ตรวจเวลารับงาน ต้อง rebuild บนทุกเครื่องเมื่อเปลี่ยน interface

## Build และตรวจชนิดข้อมูล

รันจาก workspace ที่มีแพ็กเกจนี้อยู่ใต้ `src` บน Ubuntu 24.04 ที่ติดตั้ง ROS 2 Jazzy และ dependencies แล้ว

```bash
source /opt/ros/jazzy/setup.bash
colcon build --packages-select ai_interfaces
source install/setup.bash
ros2 interface list | grep ai_interfaces
ros2 interface show ai_interfaces/msg/UserRequest
ros2 interface show ai_interfaces/msg/IntentResult
ros2 interface show ai_interfaces/action/GuideToDestination
```

Dependencies คือ `ament_cmake`, `rosidl_default_generators`, `rosidl_default_runtime`, `action_msgs`, `builtin_interfaces`, `std_msgs` ทุกเครื่องที่ใช้ชนิดเหล่านี้ต้อง build จากแพ็กเกจฉบับเดียวกัน

อ้างอิงการสร้างแพ็กเกจจากคู่มือ Jazzy: [Custom interfaces](https://github.com/ros2/ros2_documentation/blob/jazzy/source/Tutorials/Beginner-Client-Libraries/Custom-ROS2-Interfaces.rst), [Creating an action](https://github.com/ros2/ros2_documentation/blob/jazzy/source/Tutorials/Intermediate/Creating-an-Action.rst)
