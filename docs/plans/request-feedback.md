# แผนเพิ่มผลคำขอจาก intent กลับ Backend

สถานะ: พักแผนนี้ไว้ ยังไม่ได้เปลี่ยน application code

ขอบเขตล่าสุดจากผู้ใช้ให้ทำเฉพาะ ROS intent result ตาม [task สำหรับ IntentResult](intent-result-tasks.md) ห้ามนำส่วน Backend, frontend, VR หรือ request lifecycle ในเอกสารนี้ไปทำรวมกับงานรอบนั้น

ขอบเขต: ข้อ 1 จาก architecture review เท่านั้น คือให้ Backend และหน้าเว็บทราบผลคำขอที่ปัจจุบันอยู่ใน log ของ `intent_node`

## ปัญหาและข้อจำกัดจากระบบปัจจุบัน

Backend ส่ง `UserRequest` แล้วตอบ API ว่า `sent` แต่ไม่ทราบว่า intent รับงานหรือไม่ ต้องถามเพิ่มหรือไม่ หรือส่งงานให้ Robot ไม่ได้เพราะอะไร ผลเหล่านี้อยู่ใน [controller.py](../../src/agent_pkg/agent_pkg/intent_logic/controller.py) และยังไม่มี outbound interface

`IntentController` เป็นเจ้าของ lifecycle ของคำขออยู่แล้ว ROS executor ตัวเดียวเปลี่ยนสถานะ ส่วน worker ทำเฉพาะ inference แผนนี้คงขอบเขตดังกล่าวไว้ Backend ยังดูแล session และ Robot ยังยืนยันการเคลื่อนที่ผ่าน `NavigationState` กับ `GuideToDestination`

ตรวจ source ที่ revision `b9cd448` และ Backend repo ข้าง workspace ที่ revision `e1fa65b` พบว่า `RealROS2Bridge.publish_user_transcript()` สร้าง request ID ภายในและไม่คืนค่า ทั้ง API response และ WebSocket state ยังไม่มี request ID สำหรับผล intent

## การใช้งานจากฝั่งผู้เรียก

Backend สร้าง request ID ใหม่ต่อการกดส่งข้อความหรือส่งเสียงหนึ่งครั้ง และลงทะเบียนคำขอก่อนเรียก publish ผลที่กลับมาเร็วจึงจับคู่กับคำขอได้ทันที

```python
# Proposed Backend usage. These APIs do not exist yet.
request_id = new_request_id()
session_manager.register_request(request_id, session_id, transcript)
bridge.publish_user_transcript(
	request_id=request_id,
	session_id=session_id,
	input_mode=input_mode,
	text=transcript,
)
```

API ตอบ `request_id` พร้อม `status: "sent"` ความหมายของ `sent` คือเรียกส่งจาก Backend แล้ว ผลการรับและประมวลผลมาทาง WebSocket ภายหลัง `sent` ไม่ยืนยันว่า intent หรือ Robot รับงาน

ตัวอย่างประสบการณ์ผู้ใช้ที่ต้องได้:

- ส่ง "พาไปบูธคอม" แล้วเห็นว่า intent กำลังประมวลผล ก่อนทราบว่า Robot รับงานหรือปฏิเสธ การแสดงว่าหุ่นกำลังเดินหรือถึงแล้วอาศัยสถานะจาก Robot
- ส่งคำขอกำกวมแล้วเห็นคำถามจาก `Clarify.question` ผ่านหน้าเว็บ โดยไม่มี navigation Action
- ส่งขณะ intent มีงานอื่นอยู่แล้วเห็นว่าคำขอนี้ไม่ถูกรับ งานเดิมยังคงแสดงความคืบหน้าของตัวเอง

## ขอบเขตงาน

งานใน repo นี้เพิ่ม interface ผลคำขอ เชื่อม controller กับ ROS publisher และทดสอบผลในแต่ละ branch งานใน Backend เป็นแผนส่งต่อแยก repo ซึ่งต้องทำถึง API, WebSocket และหน้าเว็บก่อนถือว่าฟีเจอร์ครบ

การรายงาน `UNCERTAIN` อยู่ในขอบเขตนี้ ส่วนการแก้สถานะนั้น การส่งงานซ้ำอัตโนมัติ durable deduplication การยกเลิก session การกลับ `start` และ VLM อยู่นอกขอบเขต

## โครงสร้างที่เลือก

เพิ่ม `ai_interfaces/msg/RequestFeedback` บน `/guide/request_feedback` โดยคง `UserRequest` เป็นช่องรับคำขอเดิม มี `IntentController` เพียงตัวเดียวเป็นผู้ตัดสิน lifecycle และเป็นผู้สร้าง feedback

```mermaid
flowchart LR
    API[Backend API] -->|สร้าง ID และลงทะเบียนก่อนส่ง| Registry[Backend request records]
    API -->|UserRequest| Intent[IntentController]
    Intent -->|callback ที่ไม่ผูก ROS| Output[ROS feedback publisher]
    Output -->|RequestFeedback| Bridge[Backend ROS bridge]
    Bridge -->|call_soon_threadsafe| Registry
    Registry -->|StateBroadcast| Web[WebSocket และหน้าเว็บ]
    Intent -->|GuideToDestination| Robot
    Robot -->|NavigationState| WebState[Backend robot state]
```

Callback ใหม่เป็น `report(Feedback) -> None` ที่ต้อง inject ตอนสร้าง controller การแปลงเป็น generated ROS message อยู่ใน output adapter ซึ่งมีหน้าที่แปลงข้อมูล กำหนดเวลาและ QoS เท่านั้น Backend รับข้อเท็จจริงเหล่านี้เพื่อแสดงผล โดยไม่คำนวณ dispatch policy ซ้ำ

### เจ้าของข้อมูลและไฟล์ที่ต้องเปลี่ยน

| ไฟล์ | หน้าที่ในการเปลี่ยนครั้งนี้ |
| --- | --- |
| `src/ai_interfaces/msg/RequestFeedback.msg` ใหม่ | Schema ของผลคำขอ |
| [CMakeLists.txt](../../src/ai_interfaces/CMakeLists.txt) และ [interface README](../../src/ai_interfaces/README.md) | ลงทะเบียนชนิดข้อมูล อธิบาย semantics และ QoS |
| `src/agent_pkg/agent_pkg/intent_logic/feedback.py` ใหม่ | Domain feedback และ enum โดยไม่ import ROS |
| [controller.py](../../src/agent_pkg/agent_pkg/intent_logic/controller.py) | ส่ง feedback หลังเปลี่ยนสถานะตาม flow เดิม |
| `src/agent_pkg/agent_pkg/output/request_feedback.py` ใหม่ | แปลง domain feedback เป็น ROS message และ publish |
| [intent_node.py](../../src/agent_pkg/agent_pkg/intent_node.py) และ [settings.py](../../src/agent_pkg/agent_pkg/catalog/settings.py) | สร้าง publisher ก่อน controller และกำหนด topic default |
| Backend `app/ros2_bridge.py` | เปลี่ยน Base, Real และ Mock ให้รับ request ID จากผู้เรียก เพิ่ม subscriber และส่ง callback เข้า asyncio |
| Backend `app/main.py`, `models.py`, `session_manager.py` | ลงทะเบียนก่อน publish คืน ID ใน API และเก็บผลคำขอแยกจาก robot state |
| Backend `static/app.js` | จับคู่ผลด้วย ID และแสดงข้อความโดยใช้ `textContent` |

ไฟล์ Backend อยู่ใน repo ข้าง workspace การเปลี่ยนไฟล์เหล่านั้นเป็นงานส่งต่อแยก repo ไม่ใช่ส่วนที่ได้ลงมือทำในรอบวางแผนนี้

### Type sketch

Sketch ต่อไปนี้เป็นสัญญาที่เสนอ ไม่ใช่โค้ดที่ติดตั้งแล้ว ค่า `Destination` ใช้ enum เดิมใน catalog ส่วน output adapter แปลงเป็น Robot destination ID ด้วย mapping เดิม

```python
class FeedbackScope(Enum):
	REQUEST = auto()
	DIAGNOSTIC = auto()

class FeedbackKind(Enum):
	ACCEPTED = auto()
	BUSY = auto()
	CLARIFY = auto()
	UNSUPPORTED = auto()
	INFERENCE_FAILED = auto()
	BLOCKED = auto()
	SUBMITTED = auto()
	ROBOT_ACCEPTED = auto()
	ROBOT_REJECTED = auto()
	UNCERTAIN = auto()
	TERMINAL = auto()

@dataclass(frozen=True)
class Feedback:
	request_id: str
	session_id: str
	scope: FeedbackScope
	kind: FeedbackKind
	code: str = ""
	detail: str = ""
	destination: Destination | None = None
	action_status: int | None = None
	error_code: int | None = None

# Add one required constructor argument to IntentController:
# report: Callable[[Feedback], None]
# ActiveRequest retains feedback_scope and inferred destination.

def _report(self, feedback: Feedback) -> None:
	"""Isolate sink exceptions from workflow and Robot transport failures."""
	raise NotImplementedError

class RosRequestFeedback:
	def publish(self, feedback: Feedback) -> None:
		"""Translate domain values and publish on the ROS executor."""
		raise NotImplementedError
```

ไม่เพิ่ม wrapper ให้ `Decision` เดิม และไม่เพิ่ม queue, broker หรือผู้ดูแล workflow อีกตัว

### ROS schema ที่เสนอ

```text
# ai_interfaces/msg/RequestFeedback.msg
uint8 SCOPE_REQUEST=1
uint8 SCOPE_DIAGNOSTIC=2
uint8 ACCEPTED=1
uint8 BUSY=2
uint8 CLARIFY=3
uint8 UNSUPPORTED=4
uint8 INFERENCE_FAILED=5
uint8 BLOCKED=6
uint8 SUBMITTED=7
uint8 ROBOT_ACCEPTED=8
uint8 ROBOT_REJECTED=9
uint8 UNCERTAIN=10
uint8 TERMINAL=11

builtin_interfaces/Time stamp
string request_id
string session_id
uint8 scope
uint8 kind
string code
string detail
string destination_id
uint8 action_status
uint16 error_code
```

`stamp` เป็นเวลาที่ node สร้าง feedback ไม่ใช่ตัวตัดสินลำดับข้าม process `detail` ใช้เฉพาะคำถามหรือคำอธิบายจาก Clarify และ Unsupported ผลผิดพลาดใช้ code ที่กำหนดไว้ ไม่ส่ง exception string หรือ provider response

`destination_id` ว่างจนกว่าจะตีความได้ `action_status` และ `error_code` ใช้เฉพาะ TERMINAL ค่า 0 ใน kind อื่นหมายถึงไม่ได้ใช้ เมื่อแปลงเป็น Backend view ให้เป็น null จึงไม่มีการตีความ 0 ว่าสำเร็จโดยไม่มี terminal status

Domain enum และ generated constant ใช้ชื่อเดียวกัน ให้ conversion test ตรวจครบทุกสมาชิกและชุดฟิลด์ที่อนุญาต โดยไม่ทำสำเนาเลข enum ใน controller

### ผลที่ต้องส่งในแต่ละ branch

ทุกแถวคงลำดับตรวจและพฤติกรรม dispatch เดิม ไม่มี event แยกสำหรับขั้น INTERPRETED เพราะ BLOCKED และ SUBMITTED มี destination ที่ตีความแล้ว

| เหตุการณ์ใน controller | kind และ code | ผลต่อคำขอ |
| --- | --- | --- |
| มีงานอยู่และ incoming ID เป็น ID ใหม่ | `BUSY`, code ว่าง | คำขอนี้จบโดยไม่รับ งานเดิมไม่เปลี่ยน |
| จอง inference slot สำเร็จ | `ACCEPTED`, code ว่าง | กำลังตีความ ยังไม่ส่งให้ Robot |
| ต้องถามเพิ่ม รวมข้อความว่าง | `CLARIFY`, detail เป็นคำถาม | จบการประมวลผลครั้งนี้ ปล่อย slot |
| คำสั่งอยู่นอกขอบเขต | `UNSUPPORTED`, detail เป็นคำอธิบาย | จบโดยไม่มี navigation |
| interpreter คืน `Failed` | `INFERENCE_FAILED`, code เดิมของ Failed | จบ ใช้ข้อความปลอดภัยบนหน้าเว็บ |
| inference future โยน exception นอก interpreter | `INFERENCE_FAILED/worker_error` | จบ log เฉพาะชื่อ exception class |
| Navigate แต่ request ID ไม่ถูกต้อง | `BLOCKED/invalid_request_id` | จบโดยไม่ส่ง Action |
| Navigate แต่ ID อยู่ใน attempted-send cache | `BLOCKED/duplicate_request_id`, DIAGNOSTIC scope | ไม่ส่งซ้ำ ไม่ทับผลเดิม |
| ไม่มี state ที่ใช้ได้ state เก่า หรือ readiness ไม่ผ่าน | `BLOCKED/robot_not_ready` | จบโดยไม่ส่ง Action |
| Robot ready แต่ Action server ไม่พร้อม | `BLOCKED/server_unavailable` | จบโดยไม่ส่ง Action |
| send คืน goal-response future แล้ว | `SUBMITTED`, code ว่าง | รอผลการรับงาน ไม่ยืนยันว่า Robot รับแล้ว |
| send โยน exception | `UNCERTAIN/send_exception` | คง slot ไม่ส่งซ้ำ ไม่มี SUBMITTED ปลอม |
| รอ goal response เกิน watchdog | `UNCERTAIN/acceptance_timeout` | คง future เดิมและ slot |
| อ่าน goal response ไม่ได้ | `UNCERTAIN/acceptance_exception` | คง slot แต่ future ถูกนำออกตามโค้ดเดิม |
| Robot ปฏิเสธ Goal | `ROBOT_REJECTED`, code ว่าง | จบ ใช้ readiness barrier เดิม |
| รับ Goal และได้ result future | `ROBOT_ACCEPTED`, code ว่าง | รอผล ยังไม่ยืนยันการเคลื่อนที่หรือการถึงปลายทาง |
| รอ result เกิน watchdog | `UNCERTAIN/result_timeout` | คง result future และ slot |
| อ่าน result ไม่ได้ | `UNCERTAIN/result_exception` | คง slot แต่ไม่มี future นั้นเหลือให้รอ |
| result ไม่ใช่ terminal status ที่รู้จัก | `UNCERTAIN/nonterminal_result` | ไม่ประกาศจบ ไม่มี result future เหลือ |
| ได้ terminal status ที่รู้จัก | `TERMINAL` พร้อม action status และ error code | จบ ใช้ readiness barrier เดิม |
| future ที่ค้างตอบหลัง watchdog | `ROBOT_REJECTED`, `ROBOT_ACCEPTED` หรือ `TERMINAL` ตามผลจริง | ปรับความรู้ของคำขอเดิม ไม่ส่ง Goal ใหม่ |
| poll ขณะ UNCERTAIN โดยไม่มีข้อเท็จจริงใหม่ | ไม่ส่งซ้ำ | ไม่มี heartbeat feedback |
| receive หลัง controller ปิด หรือ shutdown ระหว่างงาน | ไม่รับประกัน feedback สุดท้าย | Backend คงสถานะไม่ทราบผล ห้ามอนุมานว่า Robot หยุด |

Failed codes ที่ใช้จาก interpreter ได้แก่ `invalid_input`, `model_error`, `response_too_long`, `invalid_model_response`, `invalid_json`, `invalid_schema`, `invalid_kind` และ `invalid_destination`

ใช้ `robot_ready()` เดิมเป็นผู้ตัดสินเพียงแห่งเดียว ไม่มี helper ใหม่แยก missing, stale หรือ phase เพื่อคำนวณสิทธิ์ซ้ำ `robot_not_ready` ครอบคลุมกรณีเหล่านั้นทั้งหมด หากทั้ง Robot และ server ไม่พร้อม ให้รายงาน Robot ก่อนตามลำดับ short circuit เดิม

TERMINAL รายงาน status จริง ได้แก่ SUCCEEDED, CANCELED หรือ ABORTED พร้อม error code การจบ Action สำเร็จต้องอ่านทั้ง status และ code ส่วนข้อความว่า "ถึงปลายทางแล้ว" ยังมาจาก Robot NavigationState

### ID ซ้ำและการรักษาผลเดิม

Backend ต้องสร้าง ID ใหม่ภายในระบบสำหรับทุก submission และทุกความพยายามส่งใหม่ ไม่รับ ID เดิมจาก browser มาใช้ซ้ำ `register_request()` ห้ามเขียนทับ record ที่มี ID อยู่แล้ว ตรวจ collision ก่อน publish และให้ Base, Real และ Mock ใช้ signature เดียวกันที่บังคับรับ ID จากผู้เรียก

กติกานี้ทำให้หนึ่ง ID แทนหนึ่ง Backend submission จึงไม่เพิ่ม attempt ID อีกชุด ส่วน `session_id` ใช้ตรวจความสอดคล้องกับ registry ของ Backend ไม่ใช้เป็นหลักฐานสิทธิ์จาก node

ตอนรับข้อความใน controller ถ้า ID ตรงกับงานที่กำลังทำ หรืออยู่ใน attempted-send cache ให้ feedback ของ delivery นั้นทั้งหมดเป็น DIAGNOSTIC รวม ACCEPTED หรือ CLARIFY ที่อาจเกิดจากการตีความ ID เดิมซ้ำตามพฤติกรรมปัจจุบัน กรณี same-ID ขณะ busy ใช้ `BUSY/same_id_active` กรณี cached ID ขณะงานอื่น busy ใช้ `BUSY/duplicate_request_id` งานเดิมไม่เปลี่ยน

Backend เก็บ diagnostic แยกจากผลหลักและไม่ใช้เปลี่ยน request state ID ว่างหรือผิดรูปแบบจากผู้ส่งอื่นคงค่าเดิมบน wire และเป็นข้อมูลที่ Backend จับคู่ไม่ได้ ให้ log และทิ้งจาก UI โดยไม่สร้าง ID หรือ record แทน

ไม่เปลี่ยนการตีความ ID ซ้ำ ลำดับ dedup หรือขนาด cache 256 รายการ การตรวจซ้ำหลัง cache eviction หรือ node restart ยังมีข้อจำกัดเดิม

### Backend state และลำดับเหตุการณ์

เพิ่ม `request_id: str` ใน `CommandResponse` และเพิ่ม `request_feedback: RequestFeedbackView | None` ใน `StateBroadcast` View มี request ID, status, code, detail, destination ID และ optional action status กับ error code Transcript และ session association อ่านจาก registry ที่ลงทะเบียนก่อน publish

Backend มี `pending` และ `delivery_unknown` เป็นสถานะความรู้ของตนเอง ค่า timeout สำหรับการรอ feedback แรกเสนอ 5 วินาที แยกเป็น configuration timeout นี้ไม่หมดอายุคำขอที่ intent รับไปแล้ว และไม่ทำให้ส่งคำขอซ้ำ

| สถานะที่ Backend รู้ | ข้อมูลใหม่ที่รับได้ | การเปลี่ยนผล |
| --- | --- | --- |
| pending หรือ delivery_unknown | feedback ที่จับคู่ได้ | ไปยังขั้นที่สังเกตได้ แม้ event แรกที่เห็นเป็นขั้นท้ายเพราะบาง event หาย |
| accepted | submitted หรือผลจบก่อน dispatch | แสดงความคืบหน้าหรือผลจบ |
| submitted | robot_accepted, robot_rejected, terminal หรือ uncertainty จาก acceptance/result | อัปเดตตามข้อเท็จจริงที่ได้รับ |
| robot_accepted | terminal หรือ uncertainty จาก result | ไม่ถอยกลับไป accepted/submitted |
| uncertain จาก acceptance | late robot_accepted, robot_rejected หรือ terminal | ปรับผลได้ โดยไม่ retry |
| uncertain จาก result | terminal | ปรับผลได้ โดยไม่ retry |
| uncertain เดิม | เหตุผลใหม่จากขั้นเดิมหรือขั้นที่คืบหน้าแล้ว | ปรับเหตุผลครั้งเดียว ไม่เปลี่ยนเป็นผลสำเร็จ |
| ผลจบที่รู้แน่แล้ว | duplicate หรือ event ขั้นก่อนหน้า | ไม่เปิดคำขอเดิมใหม่ |
| ทุกสถานะ | DIAGNOSTIC, unknown ID หรือ session ไม่ตรง registry | ไม่เปลี่ยนผลหลัก |

ผลจบที่รู้แน่คือ busy, clarify, unsupported, inference_failed, blocked, robot_rejected และ terminal ส่วน uncertain เป็น nonfinal อาจคงอยู่ถาวรถ้า controller ไม่มี future เหลือ timeout/delivery_unknown ไม่ใช่หลักฐานว่าคำสั่งไม่ได้ถูกส่ง

Reducer ยอมรับ event ขั้นท้ายที่ข้ามขั้นกลางได้เพราะ feedback บางรายการอาจหาย แต่ทิ้ง event ขั้นก่อนหน้าที่มาช้า ใช้ stage ที่สังเกตได้กับ uncertainty reason เพื่อแยก acceptance และ result จึงไม่จัดลำดับด้วยเลข enum เพียงอย่างเดียว

ROS callback คัดลอกและตรวจ wire data แล้วเรียก `loop.call_soon_threadsafe` การ lookup, mutation และ WebSocket broadcast เกิดใน asyncio owner เท่านั้น Unknown kind หรือ field combination ที่ไม่ถูกต้องให้ log และไม่เดาความหมาย

หน้าเว็บเก็บผล WebSocket ตาม ID แม้จะมาก่อน HTTP response เมื่อ response กลับมาให้ผูกกับ submission เดิมโดยไม่ reset ผลที่ใหม่กว่า หากส่งหลายข้อความ ให้ HTTP response ของ submission เก่าไม่เปลี่ยนการเลือกคำขอล่าสุด เมื่อ reconnect ใช้ Backend snapshot ของคำขอที่ยังเก็บอยู่

เก็บผลจบล่าสุดไม่เกิน 256 record ต่อ process โดยไล่ทิ้งผลจบเก่าก่อน เก็บ record ที่ยังรอผลแยกไว้จนได้ผลจบหรือหมด session ที่เกี่ยวข้อง ผลจาก session เก่าต้องไม่แทนผลของผู้ใช้ใหม่ การเก็บนี้รองรับ UI ภายใน process เท่านั้น ไม่มีการอ้างว่าเป็น durable command ledger

ถ้า bridge ไม่พร้อม API ต้องตอบ transport error ถ้า publish โยน exception ให้เก็บ `delivery_unknown` และตอบ error ที่มี request ID อย่าตอบว่า sent หรือสรุปว่า intent ไม่ได้รับ ห้ามนำ raw transport exception ไปแสดง

### Delivery และการแยกข้อผิดพลาด

ใช้ RELIABLE, VOLATILE, KEEP_LAST depth 10 ทั้ง publisher และ subscriber ตรงกับ Backend ปัจจุบัน สร้าง subscriber ก่อนรับ web traffic การตั้งค่านี้ไม่ได้รับประกัน durable delivery, application acknowledgment หรือ exactly-once จึงอาจไม่เห็น feedback หลัง disconnect, process restart หรือ discovery ไม่ทัน ไม่มีการเพิ่ม outbox, replay หรือ query service

เรียก report บน ROS executor หลัง commit state transition และแยก exception ของ callback จาก exception ของ navigation เสมอ หาก publish feedback ล้มเหลว ให้ log เฉพาะ class แล้วทำ workflow เดิมต่อ ข้อผิดพลาดนี้ต้องไม่ทำให้ส่ง Goal ใหม่ สูญเสีย result future เปลี่ยน watchdog หรือขัดขวางการปล่อย slot

## เหตุผลที่เลือกแบบนี้

ใช้ pstack:architect ผ่าน arena โดยมี candidate A จาก `gpt-6.1-sol @high` และ candidate B จาก `gpt-6-luna @medium` จากนั้น cross-judge อิสระใช้ `gpt-6-luna @medium` เทียบสองแบบกับ source จริง

| ทางเลือก | ผลพิจารณา |
| --- | --- |
| A: เพิ่ม typed feedback topic | เลือกเป็นฐาน คง ingress และ workflow owner เดิม เพิ่ม public contract สำหรับผลคำขอหนึ่งชุด |
| B: แทน UserRequest ด้วย intent Action | ไม่เลือก ต้องย้ายผู้ส่งทั้งหมดและเพิ่ม Action lifecycle อีกชุด การปิดผลเมื่อ uncertain ยังขัดกับการรายงาน late result ผ่าน Action เดิม |
| Service รับคำขอแล้วใช้ topic ส่งผล | ไม่เลือก ยังต้องจัดการ async result และเพิ่มช่อง admission อีกช่อง |
| ส่ง JSON หรือใช้ NavigationState เดิม | ไม่เลือก ผู้รับต้องตีความ schema เอง หรือทำให้ผล intent ปะปนกับข้อเท็จจริงของ Robot |

ทั้งการประเมินหลักและ cross-judge เลือก A ตรงกัน คะแนนรวมตาม rubric 5 ด้านคือ A ได้ 18 และ 19 จาก 20 ส่วน B ได้ 10 และ 13 จาก 20 เกณฑ์ครอบคลุมขอบเขต สัญญาผลลัพธ์ ownership การใช้งาน Backend และ verification

นำแนวคิดจาก B มาใช้เรื่องหนึ่ง submission มีเจ้าของผลเพียงชุดเดียว แต่ใช้ invariant ว่า Backend ไม่ reuse request ID แทนการเพิ่ม Action UUID ตามข้อเสนอ cross-judge กำหนด UNCERTAIN ให้เป็น nonfinal และแยกกรณีที่ future ยังอยู่จากกรณีที่ถูกนำออกแล้วอย่างชัดเจน

ลด A โดยตัด event INTERPRETED และรายละเอียด readiness ที่ต้องคำนวณ policy ซ้ำ เก็บ Destination เป็น domain enum จนถึง output adapter แบบที่เลือกจึงซ่อน ROS conversion ไว้หลัง callback เดียว ขณะที่ผู้ใช้ API ยังต้องจัดการการสังเกตผลแบบ asynchronous

ยอมรับว่า feedback อาจหายเพื่อคงขอบเขตงานนี้ให้เป็นช่องรายงานผล ยอมรับการเปลี่ยน Backend และหน้าเว็บร่วมกันเพื่อให้ผู้ใช้เห็นผลจริง การเพิ่ม publisher อย่างเดียวไม่ถือว่าฟีเจอร์ครบ

## ลำดับ implementation และเกณฑ์จบแต่ละขั้น

1. เพิ่ม domain feedback, ROS schema, CMake registration และ interface documentation แล้ว instrument controller ด้วย collecting sink ตรวจแต่ละ branch ตามตาราง รวม same-ID diagnostic, Failed codes และ terminal status ให้ครบ คงกติกา dispatch, no-retry, readiness barrier และ dedup เดิมทุกข้อ ใช้ raising sink ยืนยันว่า state กับจำนวน Goal ไม่เปลี่ยน
2. เพิ่ม output adapter และ wiring ใน IntentNode อัปเดต fakes ที่สร้าง controller ให้ inject callback Build `ai_interfaces` และ `agent_pkg` ตรวจ CDR round trip ของ message จริง รวม enum, null mapping และ explicit QoS จากนั้นทดสอบ ROS input → typed feedback ด้วย fake model และ mock Robot ใน domain แยก
3. ส่งต่อการแก้ Backend ให้ครอบคลุม Base, Real, Mock, text และ voice routes, registry กับ schema ในชุดเดียว ทดสอบ feedback ที่ตอบทันทีใน publish เพื่อพิสูจน์ว่าลงทะเบียน ID ก่อนแล้ว ตรวจ collision ไม่เขียนทับ record และไม่ publish ตรวจ callback เข้าสู่ asyncio owner ทดสอบ diagnostics, unknown ID, ผลจบไม่ถูกเปิดใหม่ และ late result หลัง uncertainty
4. เชื่อมหน้าเว็บกับ correlated view ทดสอบ clarify, unsupported, busy, model failure, readiness refusal, server unavailable, Robot rejection, uncertainty, late result, canceled, aborted และ succeeded ตรวจ WebSocket มาก่อน HTTP, HTTP response สลับลำดับ, browser reconnect และ session เปลี่ยน การแสดง motion/arrival ต้องยังมาจาก Robot state
5. รันชุด behavior tests เดิมและ acceptance flow ที่ไม่เรียก cloud จริง Build และ source `ai_interfaces` รุ่นเดียวกันบน Backend กับ intent ก่อนทดสอบข้าม repo บันทึกผลและขอบเขตที่ยังไม่ได้ทดสอบกับอุปกรณ์จริง

ขั้น 1–2 ทำให้ฝั่ง ROS พร้อมรับ integration ขั้น 3–4 ทำให้ feedback ถึงผู้ใช้ ฟีเจอร์นี้เสร็จเมื่อทั้งสอง repo จับคู่ request ID ตรงกันและหน้าเว็บแสดงผลปฏิเสธหรือคำถามได้ โดยไม่เปลี่ยน Robot state แทน

## การตรวจแผนและความเสี่ยงที่เหลือ

ตรวจตารางเทียบ branches จริงของ controller และตรวจ caller ทั้ง text/voice ใน Backend แล้ว ตรวจลิงก์ source ทั้ง 6 จุดและชื่อ feedback ทั้ง 11 ค่าให้ตรงกับ wire constants ขั้นวางแผนใช้ผล pstack:how จากรอบก่อนร่วมกับการอ่าน source ปัจจุบัน ไม่เปิดการสำรวจซ้ำทั้งโปรเจกต์

รอบนี้เป็นเอกสารเท่านั้น ยังไม่ build schema ใหม่หรือรันทดสอบฟีเจอร์ที่ยังไม่ถูก implement ผล 222 behavior tests ที่ผ่านเป็น baseline จากรอบ architecture review ไม่ใช่ผลยืนยัน feedback ใหม่นี้

คำถามก่อน rollout คือทีม Backend พร้อม deploy schema และหน้าเว็บร่วมกันเมื่อใด หาก node deploy ก่อน ให้เรียกว่างาน ROS พร้อม integration และอย่าอ้างว่าหน้าเว็บได้รับผลแล้ว ค่ารอ feedback แรก 5 วินาทีและจำนวนผลจบที่เก็บ 256 รายการเป็นค่าเสนอที่ปรับได้โดยไม่เปลี่ยนการส่งงานให้ Robot

## ขั้นแรกเมื่อเริ่มทำ

เพิ่ม `feedback.py` และ `RequestFeedback.msg` พร้อม collecting-sink test ของ busy, clarify และ blocked ก่อนเชื่อม publisher ตาม implementation unit 1

## การทบทวนระหว่าง implementation

ยังไม่มี implementation หรือการยอมรับข้อเบี่ยงเบนจากแผน เมื่อเริ่มทำงาน ให้บันทึกข้อเบี่ยงเบนและผู้ยอมรับในส่วนนี้ แล้วแก้ usage, schema และ outcome mapping ที่เกี่ยวข้องก่อนส่งงานต่อ
