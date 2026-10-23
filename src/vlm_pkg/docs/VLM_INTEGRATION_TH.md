# คู่มือเชื่อมกล้อง → VLM → VR

อัปเดต: 24 ตุลาคม 2026 · อ้างอิงโค้ดปัจจุบันใน `turtlebot-llm`

เอกสารนี้ใช้ตกลงงานระหว่างคนดูแลกล้อง คนรัน VLM และคนทำ VR รวมถึงใช้เปิดระบบ
และตรวจปัญหาทีละช่วง ค่าเว้นการเรียก Cloud ใช้ **5 วินาทีหลังวิเคราะห์สำเร็จ**
ตามที่ทีมตกลง ไม่ได้เปลี่ยนเป็น 30 วินาที

## 1. แต่ละฝั่งทำอะไร

| ฝั่ง | รับอะไร | ทำอะไร | ส่งอะไร |
| --- | --- | --- | --- |
| กล้อง/หุ่น | ภาพจากอุปกรณ์กล้อง | Camera driver เปิดกล้องและ publish เฟรม | `sensor_msgs/msg/Image` บน `/camera/image_raw` |
| VLM บน Ubuntu VM | ROS Image จากกล้อง | เลือกเฟรมล่าสุด แปลงภาพ ส่งให้ Qwen Cloud แล้วสร้าง ROS message | `ai_interfaces/msg/SceneObservation` บน `/vlm/scene` |
| Qwen บน Groq Cloud | ภาพ JPEG และ prompt ผ่าน HTTPS | สร้างคำบรรยายภาษาไทยว่าสิ่งที่เห็นคืออะไร | คำบรรยายกลับมายัง VLM |
| VR ที่รับ ROS 2 ได้ | `SceneObservation` | อ่าน `description` ไปแสดง และจัดการอายุข้อความ | ภาพ/ข้อความบนจอ VR |

คนดูแลกล้องไม่ต้องเรียก Cloud หรือใช้ API key ของคนรัน VLM คนทำ VR ที่รับเฉพาะ
ผลจาก VLM ก็ไม่ต้องใช้คีย์นี้เช่นกัน คีย์อยู่เฉพาะเครื่องที่เรียก Groq

โค้ดปัจจุบันสร้าง **คำบรรยายภาพ** ไม่ได้ส่งรายการ `objects`, bounding boxes,
confidence หรือระยะห่างของวัตถุเป็นฟิลด์แยก และไม่ได้สั่งให้หุ่นหลบหรือเคลื่อนที่

## 2. Flow ของข้อมูล

### 2.1 เส้นทางส่งตรงไป VR ที่ทีมเสนอ

```mermaid
flowchart LR
    CAM["กล้องด้านหน้าหุ่น"] --> DRIVER["Camera driver"]
    DRIVER -->|"ROS Image: /camera/image_raw"| VLM["vlm_node บน Ubuntu VM"]
    VLM -->|"เฟรม JPEG + prompt ผ่าน HTTPS"| CLOUD["Qwen บน Groq Cloud"]
    CLOUD -->|"คำบรรยายภาษาไทย"| VLM
    VLM -->|"SceneObservation: /vlm/scene"| VR["VR node / ตัวรับของ VR"]
    VR --> DISPLAY["แสดง description"]
```

ถ้าโปรแกรมอ่าน Markdown ไม่แสดง Mermaid ให้ดู flow แบบข้อความนี้:

```text
กล้อง → Camera driver → /camera/image_raw [Image] → vlm_node
                                                      │
                                                      ├─ ส่งเฟรม JPEG ไป Qwen Cloud
                                                      └─ รับคำบรรยายกลับมา
                                                               │
                                                               ▼
                        VR แสดง description ← /vlm/scene [SceneObservation]
```

ฝั่ง VLM มี publisher ของ `/vlm/scene` อยู่แล้ว จึงใช้เส้นทางนี้ได้เมื่อฝั่ง VR
เขียนตัวรับให้ตรงกัน ยังไม่ได้ยืนยันว่าซอฟต์แวร์ VR ของทีมรับ ROS 2 โดยตรงได้
หาก VR รับผ่าน WebSocket หรือ transport อื่น ต้องมี adapter ตามช่องทางของ VR
และตกลง schema ที่ adapter ใช้ก่อน ไม่ถือว่าเชื่อมสำเร็จเพียงเพราะ VLM publish ได้

### 2.2 เส้นทางที่มีอยู่ใน repo อีกแบบหนึ่ง

```mermaid
flowchart LR
    VLM["vlm_node"] -->|"/vlm/scene: SceneObservation"| SUB["subtitle_node"]
    NAV["สถานะนำทางจากหุ่น"] -->|"/robot/navigation_state"| SUB
    SUB -->|"/vr/subtitle: Subtitle"| VR["VR / ตัวรับ"]
```

`subtitle_node` อยู่ใน `agent_pkg` แต่ไม่ได้เรียก LLM เพิ่ม หน้าที่ของมันคือรวม
คำบรรยายกับสถานะนำทาง ตรวจความสดของข้อมูล และกำหนดอายุข้อความก่อนส่งต่อ

เส้นทางส่งตรงต้องให้ VR รับ `SceneObservation` ส่วนเส้นทางผ่าน `subtitle_node`
ให้ VR รับ `Subtitle` ทั้งสองชนิดมีฟิลด์ต่างกัน **เปลี่ยนชื่อ topic อย่างเดียว
ไม่ทำให้ message type เปลี่ยน** และการเขียนคู่มือนี้ไม่ได้แก้โค้ด VR ให้แล้ว

## 3. ข้อมูลที่ต้องการจากฝั่งกล้อง

### 3.1 ข้อตกลงที่ส่งให้เพื่อนได้ทันที

> ขอรับภาพสีจากกล้องด้านหน้าผ่าน ROS 2 เป็น `sensor_msgs/msg/Image` บน
> `/camera/image_raw` ใช้ encoding `bgr8` หรือ `rgb8` ที่ตรงกับข้อมูลจริง พร้อม
> เวลาถ่ายภาพใน `header.stamp` และชื่อเฟรมกล้องใน `header.frame_id`
> หากใช้ topic อื่นให้แจ้งชื่อมา กล้อง publish ตามปกติได้ VLM จะเลือกเฟรมล่าสุดเอง
> และเว้น 5 วินาทีหลังวิเคราะห์สำเร็จก่อนเรียก Cloud ครั้งถัดไป

### 3.2 รายละเอียดแต่ละฟิลด์

| รายการ | ชนิด/ตัวอย่าง | ความหมายและข้อกำหนด |
| --- | --- | --- |
| Topic | `/camera/image_raw` | เป็นค่าเริ่มต้น เปลี่ยนได้ด้วย parameter `image_topic` |
| Message type | `sensor_msgs/msg/Image` | ภาพแบบไม่บีบอัดใน ROS ไม่ใช่ path ของไฟล์หรือ URL |
| `header.stamp` | `builtin_interfaces/msg/Time` มี `sec`, `nanosec` | เวลาที่กล้องได้ภาพจริง เพื่อให้ปลายทางตรวจอายุได้ |
| `header.frame_id` | string เช่น `camera_optical_frame` | ชื่อ optical frame จริงของกล้อง ใช้ชื่อที่สอดคล้องกับระบบหุ่น |
| `height`, `width` | `uint32` เช่น 480, 640 | ขนาดภาพจริง ไม่จำเป็นต้องส่งเท่ากับตัวอย่างนี้ |
| `encoding` | string `bgr8` หรือ `rgb8` | ภาพสี 8 บิตต่อ channel ต้องระบุลำดับสีให้ถูก |
| `is_bigendian` | `uint8` | ลำดับ byte ตามข้อมูลที่ driver สร้าง |
| `step` | `uint32` | จำนวน byte ต่อแถว รวม padding ถ้ามี |
| `data` | `uint8[]` | byte ของ pixels ขนาดต้องตรงกับ `step × height` |

Camera driver หรือ `cv_bridge` ปกติเป็นผู้สร้างฟิลด์เหล่านี้ ไม่ต้องให้คนเขียน
array ภาพลง Terminal เอง โครงสร้างและความหมายของฟิลด์อ้างอิง
[Image.msg ของ ROS 2 Jazzy](https://github.com/ros2/common_interfaces/blob/jazzy/sensor_msgs/msg/Image.msg)

ตัวอย่างภาพ `bgr8` ขนาด 640 × 480 ที่ไม่มี padding จะมี `step=1920` และ
`data` ยาว 921,600 bytes ตัวเลขนี้อธิบายรูปแบบข้อมูล ไม่ได้บังคับขนาดกล้อง

### 3.3 ภาพ วิดีโอ และภาพบีบอัดต่างกันอย่างไรในงานนี้

- ถ้าเป็นกล้องวิดีโอ ให้ driver publish เป็นลำดับของ ROS Image ทีละเฟรม
- VLM ไม่ได้รับไฟล์ `.mp4`, RTSP URL, JSON รูปภาพ หรือวิดีโอยาวทั้งก้อนโดยตรง
- VLM เก็บเฟรมล่าสุดไว้แทนเฟรมที่ยังรอ ไม่ได้ส่งทุกเฟรมให้ Cloud
- กล้องไม่ต้องหยุดรอ 5 วินาทีตาม VLM และยังส่งภาพให้ node อื่นได้ตามปกติ
- ยังไม่กำหนด FPS ตายตัว ต้องตกลงตามเครือข่ายและงานกล้องของทีม
- `sensor_msgs/msg/CompressedImage` และ topic เช่น `/camera/image_raw/compressed`
  ยังรับตรงไม่ได้ ต้องแปลงเป็น `Image` หรือพัฒนา subscriber เพิ่ม
- เปลี่ยน parameter `image_topic` ไปชี้ topic `/compressed` อย่างเดียวไม่พอ
- งานบรรยายภาพปัจจุบันไม่ได้ใช้ Depth, LiDAR, CameraInfo, odometry หรือ TF
  เพื่อคำนวณระยะ/ตำแหน่ง ข้อมูลเหล่านั้นอาจยังจำเป็นกับระบบนำทางส่วนอื่น

### 3.4 QoS ของภาพ

VLM subscribe ด้วย `qos_profile_sensor_data` ซึ่งใช้ Best Effort และ Volatile
เพื่อรับข้อมูลเซนเซอร์ล่าสุด Camera publisher แบบ Best Effort หรือ Reliable
สามารถเข้าคู่กับ subscriber แบบ Best Effort ได้เมื่อ policy อื่นเข้ากัน
ถ้าเห็นชื่อ topic แต่ไม่ได้ภาพ ให้ตรวจด้วย `ros2 topic info ... --verbose`

รายละเอียดความเข้ากันของ QoS ดู
[เอกสาร QoS ของ ROS 2 Jazzy](https://github.com/ros2/ros2_documentation/blob/jazzy/source/Concepts/Intermediate/About-Quality-of-Service-Settings.rst)

## 4. VLM ประมวลผลและส่งอะไรออกไป

### 4.1 ขั้นตอนภายใน

1. รับภาพใหม่จาก ROS และเก็บ header ต้นฉบับไว้
2. เมื่อไม่มีคำขอค้างและครบเวลารอ เลือกภาพล่าสุดที่ยังไม่เก่าเกินกำหนด
3. ใช้ `cv_bridge` แปลงภาพเป็น BGR8
4. ย่อเฉพาะภาพที่ด้านยาวเกิน 768 pixels โดยคงอัตราส่วน แล้ว encode เป็น JPEG
5. ส่ง JPEG ที่เข้ารหัส base64 พร้อม prompt ไป Groq ผ่าน HTTPS
6. รับคำตอบภาษาไทยสั้น ๆ ว่าเห็นคน/วัตถุอะไร โดยไม่ประเมินอันตรายหรือสั่งหลบ
7. เมื่อคำตอบสมบูรณ์และภาพยังไม่เก่าเกินกำหนด จึง publish `SceneObservation`
8. รอ 5 วินาทีหลังรับผลสำเร็จ ก่อนส่งคำขอถัดไปเมื่อมีภาพที่พร้อม

ไม่มีภาพเข้ามาจะไม่เรียก Cloud และอนุญาตให้มีคำขอ Cloud ค้างได้ครั้งละหนึ่งคำขอ
โมเดลที่ตั้งในโค้ดปัจจุบันคือ `qwen/qwen3.8-27b`

### 4.2 Message ที่ส่งให้ VR โดยตรง

| รายการ | ค่า |
| --- | --- |
| Topic เริ่มต้น | `/vlm/scene` |
| Message type | `ai_interfaces/msg/SceneObservation` |
| ข้อความสำหรับแสดง | `description` |
| Publisher QoS | Reliable, Volatile, Keep Last depth 10 |

นิยามจาก [SceneObservation.msg](../../ai_interfaces/msg/SceneObservation.msg):

```text
std_msgs/Header header
string observation_id
builtin_interfaces/Time generated_at
string description
```

| ฟิลด์ | ความหมาย |
| --- | --- |
| `header.stamp` | เวลาถ่ายภาพต้นทาง คงค่าจาก camera message |
| `header.frame_id` | เฟรมกล้องต้นทาง คงค่าเดิม |
| `observation_id` | รหัส observation เช่น `obs-...` สำหรับแยกผลแต่ละครั้ง |
| `generated_at` | เวลา node สร้างคำบรรยายเสร็จ ไม่ใช่เวลาถ่ายภาพ |
| `description` | คำบรรยายภาษาไทยที่ VR นำไปแสดง |

ตัวอย่างหน้าตาข้อมูล (YAML สำหรับอธิบาย ไม่ใช่ไฟล์ที่ต้องส่งเองหรือเวลาใช้งานจริง):

```yaml
header:
  stamp:
    sec: 1792778000
    nanosec: 100000000
  frame_id: camera_optical_frame
observation_id: obs-example
generated_at:
  sec: 1792778002
  nanosec: 200000000
description: เห็นคนยืนอยู่ด้านหน้าและมีเก้าอี้อยู่ทางซ้าย
```

ROS ส่งเป็น typed message ไม่ใช่ JSON โดยตรง หาก VR ใช้ bridge ที่แปลงเป็น JSON
ต้องให้ทีมกำหนดรูปแบบ envelope ของ bridge แยกจากฟิลด์ในตัวอย่างนี้

### 4.3 ข้อกำหนดฝั่ง VR

1. รับ topic และ message type ให้ตรงกับตาราง ไม่ใช่รับ `std_msgs/String`
2. ใช้ `description` เป็นข้อความแสดง และใช้ `observation_id` แยกผลใหม่ถ้าจำเป็น
3. ตรวจอายุจาก `header.stamp` โดยทุกเครื่องต้องซิงก์เวลาให้ตรงกัน
4. กำหนดเวลาล้างข้อความเมื่อไม่มีข้อมูลใหม่ เพื่อไม่ให้ข้อความเก่าค้างบนจอ
5. กรณี VLM/API ล้มเหลวจะไม่มี observation ใหม่ ไม่ได้ส่งข้อความว่างมาล้างให้
6. ถ้าเพิ่งเปิด VR ภายหลัง จะไม่รับประกันว่าจะได้ข้อความก่อนหน้า เพราะ publisher
   ใช้ Volatile ต้องรอ observation ใหม่

`SceneObservation` ยังไม่มีฟิลด์ TTL ค่าล้างข้อความจึงเป็นข้อตกลง/โค้ดของฝั่ง VR
ไม่ใช่พฤติกรรมที่เพิ่มให้อัตโนมัติใน VLM ถ้าต้องการใช้ TTL ที่มีใน `Subtitle`
ให้เลือกเส้นทางผ่าน `subtitle_node` และอ่าน [Subtitle.msg](../../ai_interfaces/msg/Subtitle.msg)

## 5. การเชื่อมต่อและค่าที่ต้องตรงกัน

| ค่า | ค่าของโปรเจกต์ / สิ่งที่ต้องตกลง |
| --- | --- |
| ระบบตัวอย่าง | Ubuntu 24.04 + ROS 2 Jazzy ใช้ Bash |
| `ROS_DOMAIN_ID` | `30` สำหรับโหมด robot ของทีม |
| `RMW_IMPLEMENTATION` | `rmw_fastrtps_cpp` |
| `ROS_AUTOMATIC_DISCOVERY_RANGE` | `SUBNET` |
| Discovery Server | ค่าเริ่มต้น `192.168.1.17:11811` ต้องตรวจ IP จริงก่อนใช้ |
| Discovery Server ID | ตัวอย่างใช้ `0` ให้ตรงกับ server ตัวแรกในรายการ client |
| `ROS_SUPER_CLIENT` | `TRUE` ตาม helper ของ VLM เพื่อให้เครื่องมือ ROS เห็น graph |
| เครือข่าย | เครื่องกล้อง, VLM และเครื่องรับต้องเข้าถึงกันได้ |
| เวลาเครื่อง | ซิงก์ clock เพื่อให้การตรวจ timestamp ถูกต้อง |
| อินเทอร์เน็ต | เครื่องรัน VLM ต้องเข้าถึง Groq ได้ |

Discovery Server ช่วยค้นหา peers ส่วนข้อมูลภาพและคำบรรยายเดินระหว่าง peers
โดยตรง การเปิดได้แค่ port server จึงยังไม่ยืนยันว่าข้อมูล DDS รับส่งได้ ต้องให้
Firewall/เครือข่ายรองรับ traffic ของ ROS ระหว่างเครื่องด้วย ตาม
[คู่มือ Discovery Server ของ Fast DDS](https://fast-dds.docs.eprosima.com/en/2.x/fastdds/ros2/discovery_server/ros2_discovery_server.html)

### 5.1 เครื่องผู้ใช้ปัจจุบัน

- รัน VLM ใน UTM ชื่อ `Ubuntu 24.04 ROS2 VLM` ไม่ใช่ Python บน macOS
- Workspace ใน VM คือ `~/ros2_ws/turtlebot-llm`
- ตั้ง Network ของ VM เป็น Bridged ผ่าน Wi-Fi `en0` แล้ว
- IP ที่ตรวจพบล่าสุดคือ `192.168.1.124` เป็น DHCP จึงอาจเปลี่ยนได้
- Source ใน VM เป็นสำเนาแยก การแก้ไฟล์บน Mac ไม่ได้ sync ไป VM อัตโนมัติ
- รายละเอียดและผลตรวจเดิมอยู่ใน [VM_SETUP.md](VM_SETUP.md) และ [QA.md](../QA.md)

คำสั่ง Linux/ROS ในคู่มือนี้ให้พิมพ์ใน Terminal ของ Ubuntu ที่จะรัน node นั้น
Terminal ของ VS Code ที่ยังเป็น macOS ไม่ได้มี ROS จาก VM ให้โดยอัตโนมัติ
กรณีเพื่อนใช้ WSL/container ต้องตรวจเส้นทางเครือข่ายและ IP ที่ peers เข้าถึงได้เพิ่ม

### 5.2 ตรวจ IP และเริ่ม Discovery Server

ทุกเครื่องดู IP ของตนเอง:

```bash
ip -4 -br addr
```

ตกลงว่าเครื่องใดเปิด server เช่น เครื่องเพื่อน IP `192.168.1.17`
ถ้าทีมเปิด server ไว้แล้ว ให้ใช้ตัวเดิม ไม่เปิดซ้ำที่ IP/port เดียวกัน

บนเครื่องที่เลือกเป็น server เปิด Terminal แยกและค้างไว้:

```bash
source /opt/ros/jazzy/setup.bash
fastdds discovery -i 0 -p 11811
```

หาก IP จริงต่างจาก `192.168.1.17` ให้แทน IP ในค่าของ client ทุกเครื่อง
server ไม่จำเป็นต้องอยู่เครื่องกล้องหรือเครื่อง VLM เสมอไป

### 5.3 ค่าฝั่ง client สำหรับเครื่องกล้อง/ตัวรับที่ไม่ได้ใช้ helper

ใช้ในแต่ละ Terminal ที่จะเปิด camera node หรือ ROS receiver โดยเปลี่ยน IP
ให้ตรงกับเครื่อง server จริง:

```bash
source /opt/ros/jazzy/setup.bash
# ถ้า camera/receiver อยู่ workspace อื่น ให้ source install/setup.bash ของมันด้วย
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID=30
export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
export ROS_DISCOVERY_SERVER=192.168.1.17:11811
export ROS_SUPER_CLIENT=TRUE
unset ROS_LOCALHOST_ONLY ROS_STATIC_PEERS
unset FASTDDS_BUILTIN_TRANSPORTS
unset FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_DEFAULT_PROFILES_FILE
ros2 daemon stop
```

ตัวอย่างนี้ใช้ environment สำหรับ Super Client ซึ่งรองรับโดย
[Fast DDS 2.x](https://fast-rtps.docs.eprosima.com/en/2.x/fastdds/env_vars/env_vars.html#ros-super-client)
ถ้าทีมใช้ XML profile ให้ใช้ไฟล์ที่ตกลงกันแทน ไม่ผสมค่าที่ชี้คนละ server
และต้องเริ่ม node/ROS daemon ใหม่หลังเปลี่ยนค่าการค้นหา

โหมด `local` ของ helper ใช้ domain `83` และ `LOCALHOST` สำหรับทดสอบเครื่องเดียว
อย่าใช้โหมดนั้นเพื่อทดสอบข้ามเครื่องกับทีมที่ใช้โหมด `robot`

## 6. ฝั่งเพื่อนที่ดูแลกล้องต้องทำอะไร

1. ต่อกล้องและตรวจว่า camera driver ของหุ่นทำงานได้บนเครื่องของเขา
2. ตั้ง ROS client ตามข้อ 5.3 และ source workspace ของกล้องถ้ามี
3. เปิด camera node ใน Terminal ที่ตั้ง environment แล้ว
4. แจ้งชื่อ topic, type, encoding, frame_id และอัตราภาพจริงให้คนรัน VLM

คำสั่งเปิด camera node ขึ้นกับรุ่นกล้องและ package ที่ทีมใช้ ยังไม่มีข้อมูลพอ
จะระบุชื่อ executable ของกล้องจริงในคู่มือนี้ ไม่ใช่ชื่อ `vlm_node`

ตรวจ camera topic จาก Terminal อีกหน้าที่ตั้ง environment เดียวกัน:

```bash
ros2 topic list -t
ros2 topic type /camera/image_raw
ros2 topic info /camera/image_raw --verbose
ros2 topic hz /camera/image_raw
```

ค่าชนิดข้อความที่ต้องเห็นคือ `sensor_msgs/msg/Image` และควรมีอัตราภาพเมื่อ
camera publisher ทำงาน หาก `hz` ไม่แสดง ให้ตรวจ QoS ด้วย เพราะเครื่องมือดูภาพ
เองก็ต้องมี QoS เข้ากัน ไม่ใช่สรุปว่ากล้องเสียจากคำสั่งเดียว

ฝั่งกล้องไม่ต้อง encode เป็น JPEG/base64 ให้ VLM เพราะ VLM ทำก่อนเรียก Cloud เอง

## 7. ฝั่งผู้ใช้: เตรียมและรัน VLM

### 7.1 เตรียมครั้งแรก หรือเมื่อโค้ดเปลี่ยน

VM ที่จัดเตรียมไว้ติดตั้ง Jazzy และ build VLM แล้ว ไม่ต้องติดตั้งระบบใหม่ทุกครั้ง
สำหรับ Ubuntu 24.04 เครื่องใหม่ที่มี source สอง package นี้อยู่แล้ว ใช้สคริปต์:

```bash
cd ~/ros2_ws/turtlebot-llm
bash src/vlm_pkg/scripts/install_jazzy_vlm.sh --desktop
```

เมื่อคัดลอก/ดึง source รุ่นใหม่เข้า Ubuntu ให้ build จาก workspace root:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
colcon build --packages-select ai_interfaces vlm_pkg
```

ตัวอย่างนี้ใช้โฟลเดอร์ `install/` หากเพื่อนใช้ workspace ที่ build ไป
`install-colcon/` ให้ source prefix ให้ตรงกับของเขา อย่าสลับสองชุดโดยไม่ตั้งใจ
helper VLM ที่ใช้ในคู่มือนี้ตรวจหา `install/setup.bash`

### 7.2 ตั้ง API key บนเครื่องรัน VLM เท่านั้น

```bash
cd ~/ros2_ws/turtlebot-llm
cp -n src/vlm_pkg/.env.example src/vlm_pkg/.env
chmod 600 src/vlm_pkg/.env
nano src/vlm_pkg/.env
```

รูปแบบภายในไฟล์ใช้คีย์ของตนเอง ตัวอย่างนี้เป็น placeholder:

```dotenv
GROQ_API_KEY=your-groq-api-key
```

VM ที่จัดเตรียมไว้มีไฟล์ส่วนตัวแล้ว ไม่ต้องคัดลอกทับหรือส่งคีย์ให้ทีม
`config.py` โหลด `.env` เมื่อรันจาก workspace ส่วน environment variable ที่มีอยู่
จะมีลำดับความสำคัญสูงกว่า `.env` คีย์ไม่ได้ถูกใส่ลง ROS message
Git ignore `.env` และให้ส่งเฉพาะ `.env.example` ที่ไม่มีคีย์จริง

### 7.3 รันรับภาพจากหุ่น โดยคงดีเลย์ 5 วินาที

ใน Terminal ภายใน Ubuntu VM:

```bash
cd ~/ros2_ws/turtlebot-llm
export TURTLEBOT_DISCOVERY_SERVER=192.168.1.17:11811
export VLM_ROS_DOMAIN_ID=30
source src/vlm_pkg/scripts/setup_vlm.sh robot
ros2 daemon stop
ros2 run vlm_pkg vlm_node --ros-args \
  -p image_topic:=/camera/image_raw \
  -p interval_sec:=5.0
```

คำสั่ง node นี้เปิดค้างไว้ หยุดด้วย `Ctrl+C` อาจต้องรอคำขอ Cloud ที่ค้างให้จบ
หากกล้องใช้ `/camera/color/image_raw` ให้เปลี่ยนเฉพาะค่า `image_topic` ให้ตรง
โดย message type ยังต้องเป็น `Image`

### 7.4 ดูผลส่งออกจาก Terminal อีกหน้า

```bash
cd ~/ros2_ws/turtlebot-llm
export TURTLEBOT_DISCOVERY_SERVER=192.168.1.17:11811
export VLM_ROS_DOMAIN_ID=30
source src/vlm_pkg/scripts/setup_vlm.sh robot
ros2 topic echo /vlm/scene ai_interfaces/msg/SceneObservation
```

การมี log `Qwen Cloud ready` หมายถึง node เริ่มทำงานแล้ว ยังไม่ยืนยันว่ามีภาพ
หรือเรียก API สำเร็จ ต้องเห็น observation ใหม่จึงยืนยันเส้นทางประมวลผลได้

## 8. ฝั่งเพื่อนที่ทำ VR ต้องทำอะไร

### 8.1 เตรียม interface

เครื่องที่รับแบบ native ROS 2 ต้องมี `ai_interfaces` รุ่นเดียวกับเครื่อง VLM
ชื่อฟิลด์และชนิดต้องตรงกัน ไม่ใช่แค่ตั้งชื่อ topic เหมือนกัน

ตัวอย่างเมื่อเพื่อนมี source ของ repo, Jazzy, colcon และ rosdep ที่พร้อมแล้ว:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths src/ai_interfaces --ignore-src --rosdistro jazzy -y
colcon build --packages-select ai_interfaces
source install/setup.bash
ros2 interface show ai_interfaces/msg/SceneObservation
```

ให้ใช้ path workspace ของเพื่อนจริง หากรับผ่าน bridge ต้องติดตั้ง interface
ใน process ฝั่ง ROS ของ bridge ด้วยตามข้อกำหนดของ bridge นั้น

### 8.2 ยืนยันว่ารับผลจาก VLM ข้ามเครื่องได้

หลัง source ROS และ interface workspace ของเพื่อน ให้ตั้ง environment ตาม
ข้อ 5.3 ใน Terminal เดียวกัน แล้วรัน:

```bash
ros2 topic echo /vlm/scene ai_interfaces/msg/SceneObservation
```

หากได้คำบรรยายจาก VLM บนเครื่องเพื่อน แปลว่าเส้นทางข้อความข้ามเครื่องทำงานแล้ว
แต่ยังต้องทดสอบให้โปรแกรม VR จริงรับและแสดงข้อความได้ด้วย

### 8.3 ผูกเข้ากับจอ VR

สัญญาการรับข้อมูลที่คนทำ VR ต้องใช้คือ:

```text
Subscribe topic: /vlm/scene
Message type: ai_interfaces/msg/SceneObservation
ข้อความแสดง: message.description
รหัสผล: message.observation_id
เวลาภาพ: message.header.stamp
เวลาสร้างผล: message.generated_at
```

ถ้าโปรแกรม VR ไม่ใช้ ROS 2 โดยตรง ให้ทีมระบุชื่อ bridge/transport และตัวรับที่ใช้
ก่อนเขียน adapter คู่มือนี้ยังไม่กำหนด Unity package, WebSocket URL หรือ JSON
envelope เพราะยังไม่ได้ตรวจซอฟต์แวร์ VR ของทีม

ถ้าเลือกเส้นทางผ่าน `subtitle_node` แทน ตัวรับจะใช้ `/vr/subtitle` ชนิด
`ai_interfaces/msg/Subtitle` และอ่านข้อความจาก `text` ไม่ใช่ `description`
ควรตกลงให้ชัดว่าจะใช้เส้นทางไหนเพื่อไม่ทำตัวรับคนละชนิด

## 9. ดีเลย์ 5 วินาทีคิดอย่างไร และลดการใช้ token ตรงไหน

ตัวอย่างสมมติ Cloud ใช้เวลา 2 วินาทีต่อภาพ:

```mermaid
sequenceDiagram
    participant CAM as Camera
    participant VLM as VLM node
    participant CLOUD as Qwen Cloud
    participant VR as VR receiver
    CAM->>VLM: เฟรมล่าสุด (เวลา 0)
    VLM->>CLOUD: คำขอที่ 1 (เวลา 0)
    CAM->>VLM: ภาพใหม่ยังเข้ามาต่อเนื่อง
    CLOUD-->>VLM: คำบรรยาย (เวลา 2)
    VLM->>VR: SceneObservation
    Note over VLM: เว้น 5 วินาทีหลังรับผลสำเร็จ
    CAM->>VLM: แทนภาพรอด้วยเฟรมล่าสุด
    VLM->>CLOUD: คำขอที่ 2 (ประมาณเวลา 7)
    CLOUD-->>VLM: คำบรรยาย (ประมาณเวลา 9)
    VLM->>VR: SceneObservation
```

- ภาพแรกส่งได้ทันทีเมื่อพร้อม ไม่ได้รอ 5 วินาทีก่อนคำขอแรก
- ช่วงห่างคำขอสำเร็จจึงประมาณ `เวลา Cloud + 5 วินาที` ไม่ใช่ผลใหม่ตรงทุก 5 วินาที
- มีเพียงหนึ่งคำขอค้างพร้อมกัน และไม่ไล่ส่งภาพเก่าทุกภาพที่กล้องเคยส่งมา
- ดีเลย์ช่วยลดความถี่ แต่ไม่ใช่เพดาน token/ค่าใช้จ่ายรายวันหรือการรับประกันไม่ชน quota
- `max_completion_tokens=512` ใน client จำกัดคำตอบต่อคำขอ ไม่ได้จำกัด token ของภาพ
  และ prompt ทั้งหมดรวมกันให้เหลือ 512
- ค่ารอ retry เมื่อผิดพลาดเป็นคนละเรื่องกับดีเลย์ปกติ 5 วินาที ดูข้อ 10

## 10. ความสดของข้อมูลและกรณีผิดพลาด

| เหตุการณ์ | พฤติกรรมโค้ดปัจจุบัน |
| --- | --- |
| ยังไม่ได้ภาพ/กล้องหยุดส่ง | ไม่สร้างคำขอใหม่จากภาพที่ไม่มี หรือภาพรอที่เก่าเกินกำหนด |
| มีคำขอ Cloud ค้าง | รอผล เก็บภาพล่าสุดแทนภาพรอเดิม |
| ภาพรอหรือผลเกิน `max_frame_age_sec=30.0` | ทิ้ง ไม่ publish ผลที่เก่าเกินกำหนด |
| คำตอบว่าง ผิดโครงสร้าง หรือไม่จบสมบูรณ์ | ไม่ publish observation และพักก่อนลองครั้งถัดไป |
| HTTP 429 / server error | พักอย่างน้อย 60 วินาที หรือมากกว่าตาม `Retry-After` |
| Network/conversion exception | ไม่เผย raw exception body และรอ 60 วินาทีก่อนลองใหม่ |
| HTTP 400/401/403/404/413/422 | หยุดเรียก Cloud เพิ่ม ต้องแก้สาเหตุแล้ว restart node |
| ไม่ได้รับ observation ใหม่ใน VR | VR ต้องตรวจอายุและล้างข้อความเองสำหรับเส้นทางส่งตรง |

อายุ 30 วินาทีใน VLM วัดด้วย monotonic clock ตั้งแต่ node รับเฟรม ไม่ใช่การคำนวณ
อายุจาก timestamp กล้องข้ามเครื่อง จึงต้องให้ camera stamp ถูกต้อง และให้ตัวรับ
ตรวจ source timestamp เพิ่มตามข้อตกลง ไม่สามารถจับภาพเก่าที่ถูกส่งซ้ำพร้อม stamp ใหม่ได้

HTTP timeout ตั้ง connect 10 วินาทีและ read 60 วินาที ความล้มเหลวไม่ส่งข้อความ
“อันตราย” หรือคำสั่งเคลื่อนที่ทดแทนผลวิเคราะห์

## 11. ทดสอบการเชื่อมต่อก่อนมีกล้องจริง

### 11.1 ตรวจ ROS ข้ามสองเครื่องโดยไม่เรียก Cloud

ทั้งสอง Terminal ต้อง source ROS และใช้ environment แบบ robot ตามข้อ 5.3
หรือ helper ในข้อ 7.3 ก่อน

บนเครื่องเพื่อน เปิดรับและค้างไว้:

```bash
ros2 topic echo /vlm/link_test std_msgs/msg/String
```

บน VM ที่จะรัน VLM ส่งข้อความหนึ่งครั้ง:

```bash
ros2 topic pub --once /vlm/link_test std_msgs/msg/String \
  "{data: 'hello from VLM'}"
```

ถ้าเครื่องเพื่อนเห็นข้อความ แปลว่ารับส่ง ROS ระหว่างสองเครื่องได้สำหรับ test นี้
ยังไม่ใช่ผลจาก AI และยังไม่ยืนยันว่าการส่งภาพขนาดใหญ่หรือ VR renderer ผ่าน
ใช้ topic ทดสอบแยกเพื่อไม่ให้ข้อมูลจำลองไปปะปนกับผล `/vlm/scene`

### 11.2 ตรวจชุดทดสอบ VLM ภายใน VM

จาก workspace ที่ build แล้ว ใช้ local profile เพื่อไม่ให้การทดสอบไปปะปนกับทีม:

```bash
cd ~/ros2_ws/turtlebot-llm
source src/vlm_pkg/scripts/setup_vlm.sh local
colcon test --packages-select vlm_pkg --event-handlers console_direct+
colcon test-result --verbose
```

ชุดนี้มี integration ผ่าน middleware จริงแต่ mock คำตอบ Cloud จึงไม่ใช้ API quota
การทดสอบ API จริงแยกต่างหากใช้ภาพรูปทรงจำลองหนึ่งภาพ:

```bash
cd ~/ros2_ws/turtlebot-llm
python3 src/vlm_pkg/scripts/smoke_cloud.py
```

คำสั่ง smoke ใช้คีย์จริงและเรียก Cloud หนึ่งครั้ง แต่ไม่ได้ส่งภาพจากกล้องจริง
ให้ใช้ Python ของ Ubuntu ที่ติดตั้ง dependencies แล้ว

## 12. ใช้ webcam แทนกล้องหุ่นได้หรือไม่

ใช้ได้เมื่ออุปกรณ์กล้องถูกต่อให้ **เครื่องที่รัน node มองเห็นและเปิดได้**
สำหรับ UTM การมีกล้องบน Mac ไม่ได้แปลว่า Ubuntu เห็นอุปกรณ์นั้นแล้ว

ตรวจอุปกรณ์ใน Ubuntu:

```bash
ls /dev/video*
```

เมื่อมีกล้องพร้อม เปิด Terminal ที่ source profile แล้ว:

```bash
ros2 run vlm_pkg vlm_node --ros-args \
  -p use_webcam:=true \
  -p camera_index:=0 \
  -p interval_sec:=5.0
```

โหมดนี้อ่านกล้องด้วย OpenCV โดยตรง ไม่ได้ subscribe `/camera/image_raw`
แต่ยังส่งผล ROS ที่ `/vlm/scene` และใส่ header เวลาถ่ายกับ `camera_frame` ให้เอง

สคริปต์ `scripts/webcam_cloud.py` ที่รันบน Mac เป็นอีกทางสำหรับ preview/พิมพ์ผล
และไม่ publish ROS message ไป VR:

```bash
python3 src/vlm_pkg/scripts/webcam_cloud.py --interval 5
```

## 13. ตารางตรวจปัญหา

| อาการ | ตรวจอะไร |
| --- | --- |
| `ros2: command not found` | พิมพ์บน Ubuntu หรือยัง และ source `/opt/ros/jazzy/setup.bash` แล้วหรือไม่ |
| หา `vlm_pkg`/`ai_interfaces` ไม่เจอ | build source รุ่นล่าสุด และ source `install/setup.bash` ของ workspace ที่ถูกต้อง |
| VS Code บน Mac เตือนหา `rclpy`/`dotenv` ไม่เจอ | Python บน Mac กับใน VM เป็นคนละ environment; ตรวจ interpreter ก่อนสรุปว่าโค้ดผิด |
| เห็นแค่ `/rosout`, `/parameter_events` | ยังไม่ยืนยันว่า server/เพื่อนถูกค้นพบ ตรวจ IP, domain, Fast DDS, SUPER_CLIENT และ node ฝั่งเพื่อน |
| ping ไม่ตอบ | อาจเป็นเครื่องไม่ออนไลน์หรือ ICMP ถูกกรอง อย่าใช้ ping อย่างเดียวสรุปว่า ROS ใช้ไม่ได้ |
| เห็น topic แต่ภาพไม่เข้า | ตรวจ publisher count, message type, QoS และเส้นทางข้อมูลระหว่าง peers |
| กล้องมีแต่ `/compressed` | ต้องแปลงเป็น `sensor_msgs/msg/Image` หรือเพิ่มการรองรับก่อน |
| VLM พร้อม แต่ไม่มี description | ตรวจว่าภาพเข้า, `.env` โหลดถูก, model/HTTP status และอายุผลยังไม่เกินกำหนด |
| HTTP 429 | รอ retry ตาม node ตรวจ quota ของบัญชี ไม่ restart วนเพื่อยิงซ้ำ |
| เครื่องเพื่อน echo ได้ แต่ VR ไม่แสดง | ตรวจตัวรับ VR/adapter, type และฟิลด์ที่อ่าน; echo สำเร็จไม่เท่ากับ VR renderer สำเร็จ |
| VR อ่าน `text` แล้วว่าง/ผิดชนิด | `SceneObservation` ใช้ `description`; `Subtitle` ใช้ `text` |
| รับผลแล้วข้อความค้าง | เพิ่มการตรวจอายุ/ล้างข้อความในตัวรับ VR หรือใช้ TTL ของเส้นทาง Subtitle |
| แก้โค้ดบน Mac แต่ใน VM ยังเหมือนเดิม | Source ไม่ sync อัตโนมัติ ต้องคัดลอก/ดึงเข้า VM และ build ใหม่ |

คำสั่งตรวจเพิ่มเติม ใน Terminal ที่ตั้ง environment ถูกแล้ว:

```bash
ros2 topic list -t
ros2 topic info /camera/image_raw --verbose
ros2 topic info /vlm/scene --verbose
ros2 interface show ai_interfaces/msg/SceneObservation
ros2 param get /vlm_node interval_sec
```

คำสั่ง parameter ต้องมี `vlm_node` ทำงานอยู่ ผลดีเลย์ที่ต้องเห็นคือ `5.0`

## 14. สิ่งที่ต้องตกลงก่อนทดสอบกับทีมจริง

- [ ] เครื่องใดเปิด Discovery Server และ IP/port จริงคืออะไร
- [ ] เครื่องกล้องและเครื่องรับอยู่เครือข่ายที่เข้าถึง VM ได้ ไม่ติด client isolation
- [ ] ทุก process ใช้ domain 30 และ Fast DDS configuration ที่ตรงกัน
- [ ] Camera topic/type/encoding/frame_id ที่ใช้งานจริงคืออะไร
- [ ] Header เป็นเวลาถ่ายภาพจริง และ clock ของทุกเครื่องตรงกัน
- [ ] กล้องส่ง `Image` หรือมีตัวแปลงจาก `CompressedImage` พร้อมแล้ว
- [ ] VLM ตั้ง `interval_sec=5.0` และมี `.env` เฉพาะเครื่องที่เรียก Cloud
- [ ] ฝั่งรับ build `ai_interfaces` รุ่นเดียวกับ VLM
- [ ] เลือกส่งตรง `/vlm/scene` หรือผ่าน `/vr/subtitle` ให้ชัด
- [ ] ถ้า VR ไม่รับ ROS 2 โดยตรง ระบุ bridge/transport และ JSON mapping ของทีม
- [ ] กำหนดวิธีล้างคำบรรยายเก่าใน VR
- [ ] ทดสอบข้อความข้ามเครื่อง → ภาพเข้า VLM → observation ถึงเพื่อน → VR แสดงจริง ตามลำดับ

ผลทดสอบที่มีอยู่ก่อนเอกสารนี้: build ผ่าน, tests 83 ผ่าน/1 ข้าม copyright,
และภาพจำลองผ่าน ROS → Groq จริง → ROS สำเร็จ ส่วนกล้องหุ่นและ VR ของทีมจริง
ยังไม่ถือว่าทดสอบผ่าน ดูหลักฐานและขอบเขตใน [QA.md](../QA.md)

## 15. ไฟล์ที่เกี่ยวข้อง

| ไฟล์ | หน้าที่ |
| --- | --- |
| [vlm__node.py](../vlm_pkg/vlm__node.py) | รับ ROS Image/อ่าน webcam, เลือกเฟรม, หน่วงเวลา, publish ผล |
| [cloud.py](../vlm_pkg/cloud.py) | ย่อ/encode ภาพ, prompt, HTTP และตรวจคำตอบ |
| [config.py](../vlm_pkg/config.py) | โหลด API key จาก environment/`.env` |
| [setup_vlm.sh](../scripts/setup_vlm.sh) | ตั้ง ROS local/robot profile และ source workspace |
| [SceneObservation.msg](../../ai_interfaces/msg/SceneObservation.msg) | ข้อตกลงข้อความผล VLM |
| [Subtitle.msg](../../ai_interfaces/msg/Subtitle.msg) | ข้อตกลงข้อความของเส้นทาง subtitle |
| [subtitle_node.py](../../agent_pkg/agent_pkg/subtitle_node.py) | รวมสถานะนำทางกับคำบรรยาย โดยไม่เรียก LLM เพิ่ม |
| [test_ros_integration.py](../test/test_ros_integration.py) | ทดสอบ Image → SceneObservation ด้วย middleware จริงและ cloud จำลอง |
