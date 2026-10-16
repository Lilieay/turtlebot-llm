# ร่างคุยกับทีม: ให้ Backend ดูแลเวลา session และเลิกใช้ valid_until

เอกสารนี้สรุปข้อตกลงที่ต้องนำไปคุยกับเพื่อน และการแก้ใน workspace นี้ ยังไม่ได้แก้โค้ด Backend หรือ Robot จริงของเพื่อน

## พฤติกรรมที่ต้องการ

Backend รับคำขอที่ยอมรับแล้วรีเซ็ตเวลา session จากนั้นส่งข้อความให้ LLM ตีความ เมื่อได้ intent ที่เป็นการนำทาง ฝั่ง LLM ส่ง Action ให้ Robot โดยตรง

```text
ผู้ใช้ → Backend รับคำขอและรีเซ็ตเวลา
      → UserRequest → intent_node → แปลง intent
      → GuideToDestination → Robot → Nav2
```

คำขอที่รับแล้วประมวลผลต่อได้ โดยไม่ตัดทิ้งจากเส้นตายสำหรับเริ่มเดินทางระหว่างรอโมเดล ไม่เพิ่มขั้นส่ง intent กลับไปให้ Backend อนุมัติอีกครั้ง การกดออกหรือเพิกถอนคำขอหลังรับแล้วอยู่นอกขอบเขตรอบนี้

## แบ่งหน้าที่

| ส่วน | หน้าที่หลังแก้ |
| --- | --- |
| Backend | ตรวจรับ input, ดูแล session และรีเซ็ต/นับเวลา สร้าง `request_id` และส่ง `session_id` มากับข้อความ |
| LLM / intent_node | รับข้อความ แปลง intent ตรวจ request ID/คำขอซ้ำและความพร้อมหุ่น แล้วส่ง Action |
| Robot | รับ request ID กับ destination ID แปลงเป็น waypoint และเรียก Nav2 |
| Subtitle / VR | สร้างและแสดงซับตามอายุข้อมูลเดิม |

`session_id` เก็บเพื่ออ้างอิงและไล่คำขอ ฝั่ง LLM ไม่เริ่มตัวนับ session หรือตรวจสิทธิ์จาก field นี้ `request_id` ยังใช้จับคู่สถานะและกันการส่งคำสั่งซ้ำ

## รูปแบบรับส่งที่เปลี่ยน

ลบ `valid_until` ออกจากสองจุดนี้ โดยไม่ใส่ค่าเวลาจำลองหรือ field ทดแทน

### Backend → LLM

Topic `/guide/user_request`, type `ai_interfaces/msg/UserRequest`

```yaml
request_id: req-001
session_id: s01
text: "พาไปบูธคอม"
```

### LLM → Robot

Action `/guide/navigate`, type `ai_interfaces/action/GuideToDestination`

```yaml
request_id: req-001
destination_id: booth_09
```

Result ยังเป็น `error_code`, `error_msg` และ Feedback ยังเป็น `distance_remaining_m` เหมือนเดิม `session_id` ไม่ได้เพิ่มเข้า Action

## แต่ละคนต้องแก้อะไร

| ผู้ดูแล | งานที่ต้องทำ |
| --- | --- |
| Backend | เลิกกำหนด/ส่ง `UserRequest.valid_until` คงการจัดการเวลา session ของตนเอง และใช้ interface ฉบับใหม่ |
| LLM | ลบ deadline จากข้อมูลภายใน ตัวรับ การเช็กก่อนส่ง และตัวสร้าง Goal ปรับตัวส่งข้อความทดลองกับชุดทดสอบ |
| Robot | เลิกอ่าน/ตรวจ `goal.valid_until` ใช้ Goal สอง field ใหม่ คงการตรวจปลายทาง งานที่กำลังทำ และกลไก Nav2 ตามเดิม |
| ผู้ใช้เครื่องมือ ROS | ปรับ YAML/JSON และสคริปต์ส่งคำขอ/Action ที่เคยใส่ `valid_until` |

โค้ด Backend กับ Robot จริงไม่อยู่ใน workspace นี้ ส่วนที่แก้แทน Robot เพื่อทดสอบได้คือ `testing/mock_robot.py`

## จุดที่แก้ใน workspace นี้

- `src/ai_interfaces/msg/UserRequest.msg` และ `action/GuideToDestination.action` ลบ field เวลาออก
- `intent_logic/policy.py` เก็บ `Request` แค่ request ID, session ID และ text
- `input/ros_input.py` รับข้อความโดยไม่แปลงหรือปฏิเสธ deadline
- `intent_logic/controller.py` เลิกเช็กวันหมดอายุหลังโมเดลตอบ คงการตรวจ request ID
- `commands/navigation_action.py` ส่ง Goal สอง field
- `testing/text_input_node.py` เลิกสร้าง deadline และลบค่าตั้งต้น 30 วินาที
- `testing/mock_robot.py` เลิกปฏิเสธ Goal ด้วย deadline
- ปรับ tests, ตัวอย่าง interface และคำสั่งใน README ให้ตรงกับ schema ใหม่

## เวลาที่มีหน้าที่อื่นและยังคงใช้

| ค่าเวลา | เหตุผลที่ยังใช้ |
| --- | --- |
| เวลา session ที่ Backend | กติกาการใช้งานที่ Backend ดูแล |
| `NavigationState.stamp` | ระบุว่าหุ่นยืนยันสถานะเมื่อไร ใช้ตรวจข้อมูลปัจจุบัน |
| เวลาถ่ายภาพใน `SceneObservation` | ป้องกันใช้ภาพเก่าเป็นคำบรรยายปัจจุบัน |
| `Subtitle.stamp` และ `ttl` | ให้ VR ล้างข้อความเมื่อหมดอายุ |
| Timeout เรียกโมเดล | จำกัดเวลารอ API |
| Action response/result watchdog | ตรวจว่ารอการตอบรับหรือผลจาก Robot นานเกินค่าที่ตั้งไว้ ไม่ใช่อายุคำขอ |

จึงยังต้องใช้ฐานเวลาเดียวกันสำหรับสถานะหุ่น ภาพ และซับ การลบ `valid_until` ไม่ได้ลบเวลาทั้งหมดของระบบ

## การเปลี่ยนพร้อมกันและ rebuild

การลบ field เปลี่ยนโครงสร้าง ROS message และ Action ต้องใช้ `ai_interfaces` ฉบับเดียวกันบนเครื่อง Backend, LLM และ Robot รวมถึงเครื่องอื่นที่ใช้สองชนิดนี้ รุ่นเก่ากับรุ่นใหม่ไม่ควรถูกใช้ปะปนกัน

1. ตกลงรูปแบบสาม field ของ UserRequest และสอง field ของ Goal ร่วมกัน
2. ปิด node ที่ใช้ชนิดข้อมูลเก่าก่อนสลับรุ่น
3. อัปเดต source `ai_interfaces` และผู้ส่ง/ผู้รับบนทุกเครื่องที่เกี่ยวข้อง
4. Rebuild `ai_interfaces` และแพ็กเกจที่ใช้งาน แล้วเปิด terminal ใหม่ source ROS กับ workspace ใหม่ อย่าใช้ generated types จาก install เก่าค้างไว้
5. ตรวจ `ros2 interface show ai_interfaces/msg/UserRequest` และ `ros2 interface show ai_interfaces/action/GuideToDestination` ว่าไม่มี `valid_until`
6. ทดลอง Backend → LLM → mock/Robot ด้วย request ID เดียวกัน แล้วตรวจสถานะ/ผล Action

คำสั่ง build ของ workspace นี้อยู่ใน [คู่มือ agent_pkg](src/agent_pkg/README.md#build-and-environment) การทดสอบบนเครื่องเพื่อนและ Nav2 จริงต้องทำร่วมกับทีมหลังอัปเดต interface

## เกณฑ์ตรวจรับ

- ส่งข้อความสาม field ได้และยังเห็น request/session ID กับข้อความเดิม
- หลังรับคำขอแล้ว แม้เวลาผ่านระหว่างรอโมเดล ก็ส่ง Action ได้หากหุ่นพร้อม
- Goal มีเพียง request ID กับ destination ID และ mock ไม่ปฏิเสธด้วยเวลา
- คำขอซ้ำ งานที่ยังไม่จบ และสถานะหุ่นยังใช้กติกาเดิม
- การยกเลิก Action มาตรฐาน การกลับ `start` และการหมดอายุซับยังทำงาน
- สร้างชนิดข้อมูลใหม่และ serialize/deserialize ได้จริง ไม่ได้ทดสอบกับ generated types เก่า
