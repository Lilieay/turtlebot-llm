# ai_interfaces

ชนิดข้อมูล ROS 2 สำหรับแผน Ubuntu 24.04 + Jazzy ที่ทีมตกลง ใช้ร่วมกันบนเครื่อง Backend, LLM, Robot, VLM และ VR adapter แพ็กเกจนี้สร้างชนิดข้อมูล ส่วน node รับส่งต้องทำในแพ็กเกจของแต่ละคน

## โครงสร้างและผู้ใช้งาน

```text
ai_interfaces/
├── msg/
│   ├── UserRequest.msg
│   ├── NavigationState.msg
│   ├── SceneObservation.msg
│   ├── Subtitle.msg
│   └── HighLevel.msg          # prototype เดิม
├── action/GuideToDestination.action
├── CMakeLists.txt             # รายการ interface ที่สร้างและ dependencies
├── package.xml               # ข้อมูลแพ็กเกจและ dependencies
└── README.md
```

| ไฟล์ | ผู้ส่ง → ผู้รับ | ช่องทาง ROS 2 |
| --- | --- | --- |
| `UserRequest.msg` | Backend → `intent_node` | `/guide/user_request` |
| `NavigationState.msg` | Robot → `intent_node`, `subtitle_node` | `/robot/navigation_state` |
| `SceneObservation.msg` | VLM → `subtitle_node` | `/vlm/scene` |
| `Subtitle.msg` | `subtitle_node` → VR หรือ adapter | `/vr/subtitle` |
| `GuideToDestination.action` | `intent_node` เป็น client, Robot เป็น server | `/guide/navigate` |
| `HighLevel.msg` | `agent_node` → ผู้รับเดิม | `/agent/output` เฉพาะ prototype |

ชนิดเต็มใช้ `ai_interfaces/msg/UserRequest` หรือ `ai_interfaces/action/GuideToDestination` ชื่อช่องทางอยู่ในการตั้งค่า node ไม่ได้ถูกกำหนดโดยไฟล์ interface

## ตัวอย่างข้อมูล

เวลาในตัวอย่างเป็นค่าจำลอง หน่วย `sec` คือวินาที และ `nanosec` คือเศษนาโนวินาที ทุกเครื่องต้องใช้ฐานเวลาเดียวกันและซิงก์นาฬิกา ตัวอย่างที่มี deadline ต้องเปลี่ยนเวลาเป็นอนาคตก่อนส่งจริง

### UserRequest.msg

Backend สร้าง `request_id` ที่ไม่ซ้ำและระบุ `session_id` ของผู้ใช้ `valid_until` คือเส้นตายสำหรับเริ่มคำขอ ไม่ใช่เวลาที่หุ่นต้องเดินให้เสร็จ

```yaml
request_id: req-001
session_id: s01
text: "พาไปบูธคอมพิวเตอร์"
valid_until: {sec: 1792034410, nanosec: 0}
```

### NavigationState.msg

Robot ส่งสถานะจริง พร้อม `request_id` เดียวกับ Goal และ `stamp` ที่ Robot ยืนยันสถานะนั้น ระยะเป็นเมตร ใช้ `-1.0` เมื่อไม่ทราบ ระบุรหัสคำขอและปลายทางเป็น `""` เมื่อไม่มีงานที่เกี่ยวข้อง

```yaml
stamp: {sec: 1792034402, nanosec: 0}
request_id: req-001
destination_id: booth_09
phase: NAVIGATING
ready_for_goal: false
distance_remaining_m: 2.4
error_code: 0
error_msg: ""
```

`phase` ใช้ `NOT_READY`, `READY`, `NAVIGATING`, `ARRIVED`, `RETURNING_HOME`, `HOME`, `CANCELED`, `FAILED`, `UNKNOWN` ตามสถานะจริง `ARRIVED` ยังไม่จบ session เมื่อกลับจุดรอแล้วต้องยืนยัน `HOME` กับ `ready_for_goal: true` ก่อนเปิดผู้ใช้ใหม่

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

Robot เก็บพิกัดและแปลง `destination_id` ไปเรียก Nav2 ใช้ `booth_09` = วิทยาการคอมพิวเตอร์, `booth_10` = คณิตศาสตร์และสถิติ, `start` = จุดรอที่ระบบสั่งกลับหลังจบ session ตัวอย่างเรียง Goal, Result, Feedback ตามไฟล์ โดย Result กับ Feedback เป็นข้อมูลคนละช่วงของงาน

```yaml
# Goal: intent_node ส่งให้ Robot
request_id: req-001
destination_id: booth_09
valid_until: {sec: 1792034410, nanosec: 0}
---
# Result: Robot ส่งเมื่องานจบ
error_code: 0
error_msg: ""
---
# Feedback: Robot ส่งระหว่างเดิน
distance_remaining_m: 2.4
```

Robot ปฏิเสธ Goal เมื่อถึงหรือเลย `valid_until` ค่า `error_code: 0` หมายถึงไม่มีข้อผิดพลาด ต้องอ่าน terminal status ของ Action ร่วมด้วย การยกเลิกใช้กลไก cancel ของ Action โดยไม่ต้องสร้าง `Cancel.msg` เพิ่ม รหัส error อื่นให้ทีม Robot ระบุร่วมกัน

### HighLevel.msg

เก็บไว้เพราะ `agent_node` กับ `input_node` เดิมยังใช้งาน แผนใหม่ใช้ `GuideToDestination` ส่งงานให้ Robot

```yaml
command: GO_TO
destination: booth_09
```

## สิ่งที่ยังต้องตกลงเพิ่ม

ช่องทางและ field สำหรับสถานะ session ปัจจุบันกับเหตุการณ์จบ session ยังไม่อยู่ในร่างนี้ `session_id` ใน `UserRequest` อย่างเดียวไม่ยืนยันสิทธิ์ ฝั่งประสานระบบต้องยืนยันสิทธิ์ก่อนส่ง Goal และตกลงลำดับ cancel งานเดิม → ยืนยันผล → กลับ `start`

## Build และตรวจชนิดข้อมูล

รันจาก workspace ที่มีแพ็กเกจนี้อยู่ใต้ `src` บน Ubuntu 24.04 ที่ติดตั้ง ROS 2 Jazzy และ dependencies แล้ว

```bash
source /opt/ros/jazzy/setup.bash
colcon build --packages-select ai_interfaces
source install/setup.bash
ros2 interface list | grep ai_interfaces
ros2 interface show ai_interfaces/msg/UserRequest
ros2 interface show ai_interfaces/action/GuideToDestination
```

Dependencies คือ `ament_cmake`, `rosidl_default_generators`, `rosidl_default_runtime`, `action_msgs`, `builtin_interfaces`, `std_msgs` ทุกเครื่องที่ใช้ชนิดเหล่านี้ต้อง build จากแพ็กเกจฉบับเดียวกัน

อ้างอิงการสร้างแพ็กเกจจากคู่มือ Jazzy: [Custom interfaces](https://github.com/ros2/ros2_documentation/blob/jazzy/source/Tutorials/Beginner-Client-Libraries/Custom-ROS2-Interfaces.rst), [Creating an action](https://github.com/ros2/ros2_documentation/blob/jazzy/source/Tutorials/Intermediate/Creating-an-Action.rst)
