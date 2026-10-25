# เพิ่ม topic สำหรับอ่านผลการแปลง Intent

สถานะ: implement และตรวจ flow แล้ว

## ขอบเขตที่ผู้ใช้กำหนด

เพิ่ม `ai_interfaces/msg/IntentResult` บน `/guide/intent_result` เพื่ออ่านผลการแปลง Intent ด้วย ROS subscriber หรือ `ros2 topic echo`

ทำเฉพาะ repo `turtlebot-llm` ไม่แก้ Backend, frontend, VR, VLM, subtitle หรือ Robot ไม่เพิ่ม conversation context, retry, recovery, request registry หรือสถานะ lifecycle เช่น busy, blocked และ Action accepted

แผนนี้ใช้แทนส่วนที่จะลงมือทำใน [แผน request feedback เดิม](request-feedback.md) ซึ่งยังพักไว้ ไม่ต้อง implement `RequestFeedback` ควบคู่กัน

## สัญญาที่ใช้ตลอดงาน

- รับคำขอทาง `UserRequest` เดิม และคัดลอก `request_id` กับ `session_id` ตามเดิม
- รายงานหนึ่งครั้งเมื่อคำขอที่ controller รับไปแปลงมีผลสำเร็จหรือเกิด inference failure ไม่ส่งซ้ำทุกครั้งที่ poll
- ส่งผลก่อนตรวจเงื่อนไข dispatch ของ `Navigate` ดังนั้น `NAVIGATE` ยืนยันเฉพาะผลการตีความ ไม่ยืนยันว่าได้ส่ง Goal หรือ Robot รับงาน
- คำขอที่ถูกปฏิเสธตอน busy หรือ node ปิด ไม่มีผล Intent ใหม่ เพราะไม่ได้ถูกนำไปแปลง
- เมื่อ shutdown ระหว่าง inference ไม่รับประกันว่าจะ publish ผลสุดท้าย คงพฤติกรรม shutdown เดิม
- คง Action, readiness, dedup, watchdog และ uncertainty handling เดิม การ publish ล้มเหลวต้องไม่เปลี่ยน workflow
- ใช้ RELIABLE, VOLATILE, KEEP_LAST depth 10 ไม่เพิ่ม replay หรือ acknowledgment ผู้รับที่เชื่อมหลัง publish อาจไม่เห็นผลเก่า

## Task 1: เพิ่ม ROS message และชื่อ topic

- [x] สร้าง `src/ai_interfaces/msg/IntentResult.msg`
- [x] ลงทะเบียน message ใน `src/ai_interfaces/CMakeLists.txt`
- [x] เพิ่ม `INTENT_RESULT_TOPIC = '/guide/intent_result'` ใน `src/agent_pkg/agent_pkg/catalog/settings.py`
- [x] อธิบายความหมายแต่ละ field ใน `src/ai_interfaces/README.md` โดยเฉพาะความหมายของ `NAVIGATE`

ใช้ schema นี้เป็นข้อตกลง ห้ามเปลี่ยน schema ของ `UserRequest` หรือ Action เดิม:

```text
uint8 NAVIGATE=1
uint8 CLARIFY=2
uint8 UNSUPPORTED=3
uint8 FAILED=4

builtin_interfaces/Time stamp
string request_id
string session_id
uint8 status
string destination_id
string message
string error_code
```

`NAVIGATE` ใช้ Robot destination ID จาก `DESTINATION_IDS` เช่น `booth_09` ไม่ใช้ค่า enum `computer_science` และไม่สร้าง mapping ซ้ำ

`CLARIFY` ใส่ `question` ใน `message` ส่วน `UNSUPPORTED` ใส่ `explanation` ใน `message` สำหรับ `FAILED` ใส่ `Failed.code` ใน `error_code` เท่านั้น ช่องอื่นที่ไม่เกี่ยวข้องให้เป็นข้อความว่าง ไม่ส่ง raw provider response, exception message หรือ exception type

เกณฑ์ผ่าน: build message ได้ และเพิ่ม serialization round trip ใน `src/agent_pkg/test/test_interface_serialization.py` ให้ตรวจ constants, IDs และข้อความภาษาไทย

## Task 2: เพิ่ม callback สำหรับรายงานผลจาก controller

- [x] เพิ่ม dependency `report_intent: Callable[[Request, Decision], None]` ใน constructor ของ `IntentController`
- [x] เรียก callback ใน `_finish_inference()` หลังได้ `Decision` ก่อนเข้าเงื่อนไข `Navigate`
- [x] หาก `future.result()` โยน exception ให้รายงาน `Failed('intent_worker_error')` แล้ว release ตามเดิม
- [x] แยก try/except ของ callback ออกจาก inference และ Action เมื่อ callback ล้มเหลวให้ log ชนิด exception แล้วดำเนิน workflow ต่อ ไม่รายงานซ้ำเป็น `FAILED`
- [x] อัปเดตผู้สร้าง controller ใน production และ test ให้ส่ง callback โดย test เดิมที่ไม่ตรวจผลใช้ collecting callback หรือ callback ว่างใน fixture

ใช้ `Request` และ `Decision` เดิม ไม่สร้าง domain event, enum หรือ dataclass อีกชุดเพื่อห่อข้อมูลที่มีอยู่ Controller ต้องไม่ import `rclpy` หรือ generated ROS message

เพิ่ม focused tests ใน `src/agent_pkg/test/test_intent_controller.py`:

- [x] ผลทั้ง 4 แบบส่ง request metadata และ decision ถูกต้อง
- [x] poll ซ้ำไม่รายงานซ้ำ และคำขอที่ถูกปฏิเสธตอน busy ไม่ได้ผลของงานอื่น
- [x] `NAVIGATE` ยังถูกรายงานเมื่อ dispatch ถูกบล็อกด้วย readiness, request ID หรือ Action server ตามกติกาเดิม
- [x] `future.result()` ที่ล้มเหลวรายงาน `intent_worker_error` ครั้งเดียวและปล่อย slot
- [x] callback ที่โยน exception ไม่ขวางการส่ง Goal ของ `Navigate` และไม่ขวางการปล่อย slot ของผลชนิดอื่น

เกณฑ์ผ่าน: controller tests ผ่าน โดยจำนวน Goal, state transition และการรับงานครั้งถัดไปยังตรงกับ flow เดิม

## Task 3: เชื่อม ROS publisher ใน IntentNode

- [x] สร้าง `src/agent_pkg/agent_pkg/output/__init__.py` และ `output/intent_result.py`
- [x] ให้ adapter สร้าง publisher และมี method `publish(request: Request, decision: Decision) -> None`
- [x] แปลง `Decision` ทั้ง 4 ชนิดตาม schema ใน Task 1 และใช้เวลาจาก ROS node สำหรับ `stamp`
- [x] สร้าง adapter ใน `intent_node.py` ก่อนสร้าง controller แล้ว inject `report_intent=adapter.publish`
- [x] เรียก publisher ผ่าน callback บน ROS executor เดิม ไม่เรียกจาก inference worker
- [x] ให้ publisher อยู่ภายใต้ lifecycle ของ node ไม่เพิ่ม thread, timer หรือ queue

เกณฑ์ผ่าน: ทดสอบ adapter กับ generated message จริงครบ 4 ผล ตรวจ mapping ของ destination, เวลา, IDs, ช่องว่างและ QoS อัปเดต `test_intent_node.py` เพื่อตรวจ wiring ของ callback ด้วย

## Task 4: ตรวจ ROS flow และเขียนวิธีใช้งาน

- [x] เพิ่ม integration test โดยใช้ `IntentNode` กับ fake model, publisher `UserRequest` และ subscriber `IntentResult` จริง ไม่ใช้ Groq หรือ network
- [x] รอ discovery ก่อนส่งคำขอ แล้ว spin จนได้รับผลด้วย timeout ที่จำกัด
- [x] ตรวจทั้ง 4 ผลพร้อม IDs และข้อความ โดยไม่ต้องเปิด Robot สำหรับ `CLARIFY`, `UNSUPPORTED` และ `FAILED`
- [x] ตรวจ `NAVIGATE` กับ mock Robot ว่า result ตรงกับปลายทางใน Action และยังส่ง Goal ครั้งเดียว ใช้ test infrastructure เดิมถ้าทำได้
- [x] รัน behavior tests ของ `agent_pkg` และตรวจ diff ว่าไม่ได้แตะส่วนที่อยู่นอกขอบเขต
- [x] เพิ่มวิธี echo และคำอธิบาย `NAVIGATE` ใน `README.md` ไม่เพิ่ม UI หรือ subscriber ใน Backend

ใช้คำสั่ง build ตาม layout ของ repo:

```bash
source /opt/ros/jazzy/setup.bash
source .venv/bin/activate
python -m colcon --log-base log-colcon build --base-paths src \
	--build-base build-colcon --install-base install-colcon \
	--packages-up-to agent_pkg
```

หลัง build ให้เปิด shell ที่ source environment ใหม่ แล้วรัน:

```bash
source ./setup_demo_auto_ip.sh local
ROS_LOG_DIR=/tmp/turtlebot-intent-result-ros PYTHONDONTWRITEBYTECODE=1 \
	python -m pytest -q -p no:cacheprovider -m 'not linter' src/agent_pkg/test
```

คำสั่งสำหรับผู้ใช้เปิดก่อนส่งคำขอ:

```bash
source ./setup_demo_auto_ip.sh local
ros2 topic echo /guide/intent_result ai_interfaces/msg/IntentResult --no-daemon
```

`status` เป็นตัวเลขตาม ROS constants เช่น `2` หมายถึง `CLARIFY` ใน echo ใช้ `ros2 interface show ai_interfaces/msg/IntentResult` เพื่อดูชื่อ constants

เกณฑ์ผ่าน: รับผลผ่าน ROS จริงได้โดยใช้ fake model, behavior tests ผ่าน และ `/vr/subtitle` ยังทำงานตามสัญญาเดิม บันทึกคำสั่งกับผลตรวจจริงก่อนสรุปว่างานเสร็จ

## ลำดับให้ Luna รับต่อ

ทำ Task 1 → Task 2 → Task 3 → Task 4 ตามลำดับ Task 2 และ Task 3 ต้องเชื่อมให้ครบก่อนตรวจ production constructor ไม่ทิ้ง constructor ที่ขาด callback ในจุดส่งมอบ

เริ่มจากอ่าน `controller.py`, `interpreter.py`, `intent_node.py` และ fixtures ที่เกี่ยวข้อง ไม่ต้องสำรวจ architecture ใหม่ทั้งระบบ ก่อนเริ่มตรวจ git diff เพราะ workspace มีเอกสารแผนที่ยังไม่ commit อยู่แล้ว

ตรวจผลจริงด้วย colcon build และ ROS integration tests แล้ว
