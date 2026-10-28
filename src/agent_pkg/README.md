# agent_pkg

เอกสารนี้อธิบายโครงสร้างและกติกาภายในแพ็กเกจ การ setup หลัง clone และเดโมร่วมกับ Backend อยู่ใน [README หลัก](../../README.md)

ระบบรับข้อความผู้ใช้ แปลงเป็น intent แล้วส่งปลายทางให้ Robot ส่วน subtitle รับสถานะหุ่นกับคำบรรยาย VLM เพื่อสร้างข้อความส่งให้ VR โดยแยกหน้าที่ของแต่ละไฟล์ดังนี้

```text
agent_pkg/
├── intent_node.py               เชื่อมส่วนต่าง ๆ และจัดการ ROS node
├── subtitle_node.py             รับสถานะ/ภาพแล้วส่งซับผ่าน ROS
├── catalog/
│   ├── destinations.py          ชื่อบูธ ชื่อเรียก และรหัสปลายทาง
│   ├── subtitles.py             ประโยคซับตามสถานะหุ่น
│   └── settings.py              รุ่นโมเดล timeout และค่าตั้งต้นของ node
├── intent_logic/
│   ├── interpreter.py           ตีความข้อความและตรวจคำตอบจาก LLM
│   ├── controller.py            จัดการคำขอและติดตามงานจนจบ
│   └── policy.py                ข้อมูลคำขอและกติกาเวลา/ความพร้อม
├── groq/
│   ├── model.py                 เรียก Groq API
│   └── prompts.py               system prompt และ prompt สำหรับตีความ
├── subtitle_logic/
│   ├── models.py                ชนิดข้อมูลสถานะ ภาพ และซับ
│   ├── formatting.py            เลือกประโยคและชื่อบูธสำหรับซับ
│   └── composer.py              เลือกข้อมูลสด จัดการ TTL และกันข้อความซ้ำ
├── commands/
│   └── navigation_action.py     ส่ง Action และอ่านผลจาก Robot
├── input/
│   └── ros_input.py             รับข้อความ ROS และแปลงเป็นข้อมูลภายใน
└── testing/
    ├── text_input_node.py       พิมพ์ข้อความส่งเข้า intent_node
    ├── subtitle_input_node.py   ส่งสถานะ/คำบรรยายจำลองเพื่อทดลองซับ
    ├── mock_robot.py            Robot จำลอง
    ├── intent_evaluation.py     ประเมิน intent กับโมเดล
    └── evaluation/              ข้อมูลตัวอย่างสำหรับประเมิน
```

เครื่องมือทดลองอยู่ใน `testing/` ส่วน tests อัตโนมัติอยู่ใน `src/agent_pkg/test/` แต่ละโฟลเดอร์ของโค้ดมี `__init__.py` สำหรับประกาศ Python package

## แก้ตรงไหนเมื่อต้องการเปลี่ยนค่า

- แก้ชื่อบูธ ชื่อเรียก หรือรหัสปลายทางใน `catalog/destinations.py`
- แก้ประโยคซับตามสถานะใน `catalog/subtitles.py`
- แก้รุ่นโมเดล timeout หรือค่าตั้งต้นของ node ใน `catalog/settings.py`
- แก้คำสั่งที่ให้ LLM อ่านใน `groq/prompts.py`
- แก้วิธีเรียก Groq API ใน `groq/model.py`
- แก้การรับข้อมูล ROS ใน `input/ros_input.py`
- แก้ node พิมพ์ข้อความทดลองใน `testing/text_input_node.py`
- แก้การส่งคำสั่งให้ Robot ใน `commands/navigation_action.py`
- แก้กติกาหลัง `ARRIVED` ที่ `DEFAULT_DISPATCH_POLICY` ใน `intent_logic/policy.py`

ข้อมูลแต่ละบูธอยู่ใน `Booth` ภายใน `CATALOG` ทั้งชื่อ ชื่อเรียก และ `robot_id` ตารางรหัสปลายทางและตัวอย่าง navigate ใน prompt สร้างจากข้อมูลนี้อัตโนมัติ หากเพิ่มบูธใหม่ ให้เพิ่มสมาชิกใน `Destination` และเพิ่ม `Booth` ใน `CATALOG`

ค่าตั้งต้นของ node ยังเปลี่ยนผ่าน ROS parameters ได้เหมือนเดิม ส่วน API key ยังคงอยู่ใน environment หรือ `.env`

## ทางเดินของข้อความหนึ่งคำขอ

```text
Backend หรือข้อความทดลอง
        ↓
input/ros_input.py รับ UserRequest จาก ROS
        ↓
intent_logic/controller.py รับคำขอ
        ↓
intent_logic/interpreter.py ใช้ groq/prompts.py แล้วเรียก groq/model.py
        ↓
ถ้าตีความเป็น Navigate และส่งงานได้
        ↓
commands/navigation_action.py ส่งปลายทางให้ Robot
        ↓
intent_logic/controller.py รอผลและจัดการสถานะงาน
```

เริ่มอ่าน `intent_node.py` เพื่อดูว่าส่วนต่าง ๆ เชื่อมกันอย่างไร จากนั้นเปิดโฟลเดอร์ของหน้าที่ที่ต้องการแก้

ถ้าอยากศึกษาการแปลงข้อความก่อน ให้อ่าน `interpreter.py` จาก `interpret()` ไป `parse_response()` แล้วเปิด `groq/prompts.py` กับ `groq/model.py` เมื่อเข้าใจส่วนนี้ ค่อยอ่านการส่งคำสั่งใน `controller.py`

## ขอบเขตของ bridge

`intent_node.py` ตั้ง ROS parameters สร้างส่วนรับ input, controller และส่วนส่ง Action แล้วให้ timer เรียก controller เป็นระยะ การรับข้อความและแปลงชนิดข้อมูล ROS อยู่ใน `input/ros_input.py`

Controller เก็บงานปัจจุบันใน `ActiveRequest` เป็นผู้ดูแล worker, คำขอซ้ำ และการรอผล Robot เพียงที่เดียว การแก้สถานะเหล่านี้ยังเกิดใน ROS executor ตัวเดียว ส่วน worker ทำเฉพาะงาน LLM แล้วคืนผล Backend ดูแล session และรีเซ็ต/นับเวลาเมื่อรับคำขอ

`commands/navigation_action.py` ดูแลการรับส่ง Action และการแปลงชนิดข้อมูล

### อ่าน controller ตามขั้นตอน

`receive_request()` รับข้อความแล้วให้ worker เรียกโมเดล ส่วน timer เรียก `poll()` เพื่อตรวจผลที่เสร็จแล้วครั้งละหนึ่งขั้น การรอผลนี้ใช้ `Future` ซึ่งเป็นตัวแทนของผลลัพธ์ที่จะได้ภายหลัง จึงไม่ต้องหยุด ROS node รอโมเดลหรือ Robot

| ขั้นตอน | กำลังรออะไร | เมธอดที่อ่านผล |
| --- | --- | --- |
| `THINKING` | โมเดลตีความข้อความ | `_finish_inference()` |
| `SENDING` | Robot ตอบรับหรือปฏิเสธ goal | `_finish_goal_response()` |
| `RUNNING` | Robot แจ้งผลเดินทาง | `_finish_action_result()` |
| `UNCERTAIN` | ยังสรุปผลคำสั่งไม่ได้ | `poll()` ยังตรวจ Future เดิม หากยังมีผลให้รอ |

`wait_deadline` คือเวลาสิ้นสุดการรอของขั้นตอน Action ปัจจุบัน ใช้นาฬิกาภายใน process เมื่อหมดเวลารอ Action ระบบไม่ส่งซ้ำเอง และยังอ่านผลเดิมที่มาช้าได้ ค่านี้ใช้ติดตามการรอ Robot ไม่ได้กำหนดวันหมดอายุของข้อความผู้ใช้

`model` ต้องมี `complete(prompt)` ที่คืนข้อความกับ `close()` ส่วน `navigation` ต้องมี `server_is_ready()`, `send()`, `receive_goal()` และ `receive_result()` ตัวจริงของสองส่วนนี้คือ `GroqIntentModel` กับ `NavigationAction` ชุดทดสอบแทนด้วย fake เพื่อทดลอง controller โดยไม่เรียก API

เมื่อเรียกโมเดลไม่สำเร็จ ผลเช่น `Failed(code='model_error', exception_type='TimeoutError')` ช่วยแยกชนิดปัญหา ชื่อชนิด error จะอยู่ใน log โดยไม่แนบข้อความ exception จากผู้ให้บริการ ส่วน error จาก Action จะแสดงขั้นตอนกับชนิด error เช่นกัน

## กติกาก่อนส่งคำสั่ง

- ตรวจ request ID ก่อนส่งคำสั่ง โดยการตีความข้อความไม่ต้องรอความพร้อมของ Robot
- Request ID กันการส่งคำสั่งเดิมซ้ำ ภายใน 256 คำสั่งที่เคยพยายามส่งล่าสุดของ process
- ตรวจ Robot readiness เมื่อจะส่ง Action หลังแสดงผล intent แล้ว
- ถ้ายังไม่ทราบว่าหุ่นรับ goal ไปหรือยัง จะเก็บงานค้างไว้และไม่ส่งซ้ำเอง

Backend ดูแล session ส่วน `session_id` ฝั่งนี้เก็บเป็นข้อมูลอ้างอิง ไม่มีตัวนับ session หรือวันหมดอายุคำขอ

## Dispatch policy หลัง ARRIVED

ยึด Robot Bridge A/B/C: ส่ง Goal ถัดไปได้เมื่อ Action เดิมจบ มีสถานะ `READY` หรือ `ARRIVED` ที่ยังสด และ `ready_for_goal: true` หลังปล่อย Action ต้องรอ source timestamp ใหม่กว่าเวลาปล่อยงานเดิม สถานะ ARRIVED ไม่ยกเว้นกฎนี้

Robot เป็นผู้ตัดสินใจรับ goal ฝั่ง Backend ส่งกลับจุดเริ่มต้นด้วย `A` ไม่ส่ง system ID `start` และไม่ต้องรอ HOME ระหว่างแต่ละจุด

## Guide intent pipeline

This intent pipeline accepts visitor text, interprets one supported destination, checks current Robot readiness, and sends a `GuideToDestination` Action. The visitor allowlist contains A, B, and C. Visitor return-to-start aliases resolve to A. Staff and auto-return Actions also target A.

The default endpoints match the shared interface contract. Input uses `/guide/user_request`, navigation uses `/guide/navigate`, and Robot state uses `/robot/navigation_state`. Their defaults live in `catalog/settings.py`; standard ROS topic and Action remapping remains available.

Backend owns request admission and session timing. `UserRequest.session_id` remains tracing metadata in this node. An admitted request has no start-expiry field and can continue through model processing before dispatch. Session revocation and return-home coordination remain outside this iteration. Cancellation of this client's active navigation is available through `/guide/cancel_navigation` and the exact stop phrases documented below. Mock tests use a separate ROS domain, with all participating test terminals on the same domain.

## Build and environment

ติดตั้ง dependencies และ build ตาม [README หลัก](../../README.md#setup-สำหรับเครื่องใหม่) ก่อน จากนั้นรันในทุก terminal:

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
```

สคริปต์เข้า workspace โหลด ROS กับ overlay เปิด `.venv` และตั้ง Fast DDS, UDPv4 และ domain 83 สำหรับทดสอบบนเครื่องเดียวกัน หาก clone ไว้ตำแหน่งอื่น ให้แก้ path ของคำสั่ง `source` ให้ตรง

ถ้าเขียน ROS log ใน home ไม่ได้ ให้ตั้งเพิ่มใน terminal นั้น:

```bash
export ROS_LOG_DIR=/tmp/turtlebot-intent-ros-logs
```

การเชื่อม Robot VM ให้ใช้ `source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot` ในทุก terminal ที่เกี่ยวข้อง สคริปต์ใหม่ใช้ domain 30 และหา IP เพื่ออัปเดต SUPER_CLIENT XML ดูการตั้ง hostname, IP เอง และคำสั่งตรวจรับสถานะใน [README หลัก](../../README.md#ตรวจการเชื่อม-robot-หลายเครื่อง) ใช้ `--no-daemon` กับคำสั่งตรวจ topic เพราะสคริปต์ใหม่ไม่เริ่ม daemon โดยค่าเริ่มต้น การทดสอบอัตโนมัติไม่ต้องใช้ API key ส่วนการเรียกโมเดลจริงต้องมี key

## ทดลองแปลง intent โดยไม่เปิด Robot

ตั้ง environment ตามด้านบนในทั้งสอง terminal แล้วเปิด `intent_node` ค้างไว้ใน terminal แรก การเรียกโมเดลจริงต้องมี `GROQ_API_KEY` ใน environment หรือ `.env`

```bash
ros2 run agent_pkg intent_node
```

ตั้งค่าภาษาใน terminal ที่สองก่อนเปิดตัวส่งข้อความ

```bash
stty iutf8
export LANG=C.UTF-8
export LC_ALL=C.UTF-8
export PYTHONUTF8=1
ros2 run agent_pkg text_input_node
```

เมื่อเห็น `ข้อความ > ` ให้พิมพ์แล้วกด Enter เช่น `พาไปบูธคอม`, `พาไปบูธหน่อย` หรือ `พาไปโรงอาหาร` อ่านผล `Intent outcome: ...` ที่ terminal แรก ออกด้วย Ctrl+C หรือ Ctrl+D

ไม่ต้องเปิด mock Robot เพื่อแปลง intent ถ้าผลเป็น `Navigate` แต่หุ่นยังไม่พร้อม node จะแสดง intent แล้วแจ้งว่าไม่ได้ส่ง Action ส่วน `Clarify`, `Unsupported` และ `Failed` จบที่ผลการตีความ

ตัวส่งสร้าง request ID ใหม่ให้แต่ละข้อความ พร้อม session ID จำลองและข้อความ โดยไม่แนบเส้นตาย ข้อความว่างหรือบรรทัดที่เป็น UTF-8 ไม่สมบูรณ์จะไม่ส่ง

ตัวส่งรอ subscriber ได้ถึง 5 วินาที แล้วเรียก publish หนึ่งครั้งและกลับไปรอข้อความใหม่ `Published` หมายถึงเรียกส่งใน process แล้ว ดู `Received request` ฝั่ง `intent_node` เพื่อยืนยันว่าข้อความถึง ระบบไม่ได้ส่งซ้ำอัตโนมัติ

## ทดลองส่ง Action ด้วย mock Robot

เพิ่ม Robot จำลองใน terminal ที่สามซึ่งตั้ง environment เหมือนกัน

```bash
ros2 run agent_pkg mock_robot
```

Mock เริ่ม `READY` และส่ง NavigationState ทุก 0.1 วินาที รับเฉพาะ A/B/C จากนั้นส่ง `NAVIGATING` แล้ว `ARRIVED` พร้อม `ready_for_goal: true` หลัง Action จบ intent ต้องรอ heartbeat ที่ source stamp ใหม่กว่าเวลาปล่อยงานเดิมก่อนส่งงานถัดไป

ทดสอบกลับจุดเริ่มต้นด้วย goal `A` และ `valid_until` ที่ยังไม่หมดอายุ:

```bash
DEV_RETURN_REQUEST_ID=$(python -c 'import uuid; print(uuid.uuid4())')
read -r goal_sec goal_nanosec < <(python -c 'import time; n=time.time_ns()+30_000_000_000; print(*divmod(n, 1_000_000_000))')
ros2 action send_goal /guide/navigate ai_interfaces/action/GuideToDestination \
	"{request_id: '${DEV_RETURN_REQUEST_ID}', destination_id: 'A', valid_until: {sec: $goal_sec, nanosec: $goal_nanosec}}" --feedback
```

การกลับ A จบด้วย `ARRIVED` เช่นเดียวกับ B/C ไม่มีการส่ง `RETURNING_HOME` หรือ `HOME` ใน mock ใหม่นี้ การ cancel ใช้ ROS Action และคืน error_code 1 ส่วนการปิด mock ระหว่างงานคืน error_code 99

## ตรวจว่าข้อความถึงหรือยัง

เปิด `intent_node` ค้างไว้คนละ terminal กับ `text_input_node` และใช้ ROS domain เดียวกัน

- `Published <id>` ฝั่งตัวส่งหมายถึงเรียก publish แล้ว
- `Received request <id>` ฝั่ง `intent_node` ยืนยันว่าข้อความเข้าถึง callback
- `Accepted request <id>` หมายถึงรับคำขอไปตีความแล้ว
- `Intent outcome: ...` คือผลการตีความ ซึ่งแสดงก่อนตรวจว่าจะส่ง Action ได้หรือไม่
- `Dispatch blocked by Robot readiness or server` หมายถึงแปลง intent แล้ว แต่ยังส่งคำสั่งให้หุ่นไม่ได้

ใช้ตัวรับ ROS มาตรฐานตรวจช่องทางได้ในอีก terminal ที่ตั้ง environment เหมือนกัน

```bash
ros2 topic echo /guide/user_request ai_interfaces/msg/UserRequest \
	--no-daemon --qos-reliability reliable
```

หาก echo รับได้แต่ `intent_node` ไม่มี `Received request` ให้ตรวจ workspace และ node ที่รัน หาก echo ก็ไม่รับ ให้ตรวจ DDS ระหว่าง process ต่อ การตัดการรอ acknowledgment ฝั่งตัวส่งไม่ได้แก้ปัญหาเครือข่าย

## Request and uncertainty rules

Text and model output are validated by the interpreter. A Navigate decision requires a nonblank request ID before Action dispatch. IDs remain opaque; no custom length or internal-space restriction is imposed. Backend owns session timing; UserRequest carries only request ID, session ID, and text. Action Goals carry only request ID and destination ID.

The node handles one request at a time. It interprets text without requiring Robot state or an Action server, then logs the decision. Only Navigate results go through command ID, duplicate, Robot readiness, and Action-server checks before dispatch. A long model wait does not expire the request. Dispatch requires a fresh, nonfuture source `NavigationState.stamp` and zero error code. `READY`, legacy `HOME`, and `ARRIVED` require `ready_for_goal: true`, once the previous Action has finished. Replayed messages cannot become fresh just by being received again. Out-of-order source stamps are ignored. Robot and LLM clocks must share a synchronized time base for source freshness and captions.

Three parameters accept finite positive seconds. `state_freshness_sec` defaults to 2, `action_response_timeout_sec` to 5, and `action_result_timeout_sec` to 210 (VM navigation budget 180 seconds plus cancellation/transport margin). The Action watchdogs measure local waiting time. A watchdog or uncertain send/result keeps the node blocked and never resends. A later known rejection or terminal result can release the local ticket. All dispatchable phases, including `ARRIVED`, require a newer Robot source readiness stamp after release. A readiness heartbeat alone cannot resolve uncertain Action acceptance. For an uncertain result, `/guide/recover_navigation` queries the VM durable outcome service and releases only a matching terminal request ID with no active navigation. READY alone never releases it. `/guide/cancel_navigation` requests cancellation of this client's goal; confirmation still requires an Action terminal result. Exact input `หยุด`, `หยุดก่อน`, `หยุดหุ่น`, `stop`, `cancel`, or `ยกเลิก` bypasses inference and requests cancellation; this is not a hardware emergency stop. Status accepts up to 150 ms of future clock skew and checks both source age and monotonic receipt age. Larger skew is rejected; synchronize clocks on LLM, VM and Pi.

The bounded local cache records the last 256 command IDs at the moment a send is attempted. Clarification, unsupported input, failed interpretation, blocked navigation, and busy requests do not consume an ID. A send with unknown acceptance remains remembered. Duplicate input may be interpreted again, but an already-attempted ID cannot send another Action while retained. The cache does not persist through restart, and eviction permits older IDs to be accepted again. Robot must provide its own durable deduplication policy before production use. Restarting a node is not proof that an uncertain goal has stopped.

One model worker owns at most one call and keeps its slot until that call actually completes. The controller owns request state and polls model and Action futures from the single ROS executor without blocking subscriptions. Shutdown waits for model work before closing the provider client.

## Google quota fallback

`model_fallback.py` รวมการตั้งค่า, cooldown และตัวเรียก Gemini REST ไว้ที่ provider boundary ใช้เฉพาะเมื่อ Groq HTTP 429 ไม่เปลี่ยน intent controller, ROS interfaces หรือ Goal lifecycle ค่าเริ่มต้นปิด เปิดด้วย `GOOGLE_API_KEY` และ `GOOGLE_FALLBACK_ENABLED=true` รายการค่าและวิธีปิดอยู่ใน [คู่มือ fallback](../../docs/google_fallback.md)

## Subtitle ในระบบจริง

แยกบัญชี Groq ได้ใน `.env` ของ repo LLM โดยไม่เปลี่ยนสคริปต์:

```dotenv
GROQ_API_KEY=คีย์บัญชีสำหรับ_intent
GROQ_SUBTITLE_API_KEY=คีย์อีกบัญชีสำหรับ_subtitle
```

แยกบัญชี Groq เด็ดขาด: intent ใช้ `GROQ_API_KEY` ส่วน subtitle ใช้ `GROQ_SUBTITLE_API_KEY` ไม่ย้อนใช้บัญชี Groq ของ intent ถ้าคีย์ subtitle ว่าง/ไม่ได้ตั้ง จะไม่เรียก subtitle API ใด ๆ ถ้าเปิด Google fallback สามารถสำรองด้วย Google เฉพาะ Groq HTTP 429 ตาม [คู่มือ fallback](../../docs/google_fallback.md) มิฉะนั้นใช้ข้อความสำรอง หลังแก้ `.env` ให้เปิด node ใหม่ ไม่ commit คีย์จริง


คำสั่งรันจริงแยก Terminal อยู่ด้านบนของ [README หลัก](../../README.md) ใช้ `bash run_tailscale.sh subtitle` โดยไม่แก้สคริปต์เดิม ค่าเริ่มต้น `subtitle_mode=standard` สลับระหว่างรันหลัง `source setup_tailscale_ros.sh` ด้วย:

```bash
ros2 param set /subtitle_node subtitle_mode friendly
ros2 param set /subtitle_node subtitle_mode standard
```

แต่ละคำสั่งเลือกหนึ่งโหมด ไม่ต้องรันทั้งคู่ ค่าไม่เก็บข้าม restart; เริ่มใหม่จะกลับ standard ส่วนการเปิดตรงใช้ `ros2 run agent_pkg subtitle_node --ros-args -p subtitle_mode:=friendly`

Node อ่าน `/guide/user_request` เพื่อจับคู่ข้อความตาม session/request และอ่าน `/guide/intent_result` เพื่อแสดง CLARIFY/UNSUPPORTED ส่วน NAVIGATE เป็นเพียงผลตีความ ไม่ทำให้ subtitle อ้างว่าหุ่นเดินจนกว่าจะได้รับ NavigationState ยืนยัน โหมด friendly รอ Groq สำหรับคำคุยก่อนใช้ fallback เมื่อไม่ได้คำตอบ โหมด standard และสถานะนำทาง/ข้อผิดพลาดยังแสดง fallback ทันที

Fallback สำหรับ CLARIFY/UNSUPPORTED ใช้ข้อความที่กำหนดใน `catalog/subtitles.py` ไม่แสดง `IntentResult.message` ตรง ๆ โหมด friendly ใช้คำตอบขอให้ถามใหม่อย่างสุภาพเมื่อสร้างคำตอบไม่ได้ ตัวตรวจผล AI ปฏิเสธ placeholder ของ schema และคำปัดบทคุยว่าไม่เกี่ยวกับการนำทาง โดยไม่เปลี่ยนผล intent หรือความสามารถของหุ่น

สถานะหุ่นรองรับเวลาต้นทางนำหน้าได้ตาม startup parameter `subtitle_navigation_clock_skew_sec` ค่าเริ่มต้น 0.6 วินาที ตั้ง 0.0 เพื่อใช้กฎไม่รับอนาคตแบบเดิม ค่านี้ใช้เฉพาะ NavigationState ยังเก็บ timestamp เดิมสำหรับ ordering และจำกัด display deadline ด้วยเวลาที่รับข้อความ จึงไม่เพิ่ม TTL ตาม clock skew ส่วน notice/scene ใช้กฎเวลาเดิม

ตัวเรียก Groq แยกจาก intent ใช้เฉพาะ `GROQ_SUBTITLE_API_KEY` ใน `.env` เดิมและ `openai/gpt-oss-20b` โดยมี `reasoning_effort=low`, completion budget 1,024 tokens รวม reasoning, timeout 2 วินาทีและไม่ retry ตัวตนคือ TurtleBot3 รุ่น Burger ยังไม่มีชื่อเล่น จำกัดคำตอบที่สร้างไม่เกิน 80 ตัวอักษรและไม่ขึ้นบรรทัดใหม่ ขนาดหน้าจอยังทำให้ข้อความ wrap ได้

Worker ไม่บล็อก ROS callbacks เก็บหนึ่งงานที่รันและหนึ่ง pending ล่าสุด ตรวจ generation ก่อนแทนข้อความ และไม่ต่อ deadline เดิม ผลมาช้าหรือถูกตัดกลางประโยคจะไม่ใช้ เว็บเก็บข้อความล่าสุดจนมีข้อความใหม่มาแทน แต่ ROS clear/TTL ยังคงเดิม เดโมนี้ไม่ใช้ VLM และไม่อ้างการหลบสิ่งกีดขวางหรือเปลี่ยนเส้นทาง

## ทดลอง subtitle_node

`subtitle_node` รับ `/robot/navigation_state` และ `/vlm/scene` แล้วส่ง `ai_interfaces/msg/Subtitle` ที่ `/vr/subtitle` โดยเลือกแสดงครั้งละหนึ่งประโยคตามลำดับ fault, notice, navigation และ scene ที่ยังสด คำบรรยาย scene ใช้ข้อความจาก VLM ตรง ๆ และรอ navigation หรือ notice ที่กำลังแสดงให้ครบช่วงอ่าน ตัว node ทำงานแยกจาก `intent_node`

การทดลองเดี่ยวด้านล่างใช้ `subtitle_input_node` ส่งสถานะจำลอง จึงไม่เปิดร่วมกับ mock Robot หรือ Robot จริงที่ส่ง NavigationState อยู่ หากเพิ่ม subtitle ในเดโม Backend ให้ใช้สถานะจาก mock Robot ตาม [README หลัก](../../README.md#รันเดโมกับ-backend)

ตั้ง environment ตามหัวข้อ Build and environment ในทุก terminal แล้วเปิดสาม terminal ตัวอย่างนี้ให้อายุสถานะหุ่น 10 วินาทีเพื่อมีเวลาพิมพ์ข้อมูลจำลอง ค่าตั้งต้นจริงคือ 2 วินาที

Terminal แรก เปิดตัวสร้างซับ

```bash
ros2 run agent_pkg subtitle_node --ros-args \
	-p subtitle_navigation_freshness_sec:=10.0
```

Terminal ที่สอง ดูข้อความขาออกแทน VR

```bash
ros2 topic echo /vr/subtitle ai_interfaces/msg/Subtitle \
	--no-daemon --qos-reliability reliable
```

Terminal ที่สาม เปิดตัวส่งข้อมูลจำลอง ไม่ต้องเปิด Robot, VLM หรือ intent_node

```bash
stty iutf8
export LANG=C.UTF-8
export LC_ALL=C.UTF-8
export PYTHONUTF8=1
ros2 run agent_pkg subtitle_input_node
```

ลองพิมพ์ตามนี้ทีละบรรทัด โดยส่งคำบรรยายต่อจากสถานะภายใน 10 วินาที

```text
/nav NAVIGATING B
เห็นคนอยู่ด้านหน้า
/nav ARRIVED B
/nav RETURNING_HOME
/nav HOME
/old ภาพเก่าที่ไม่ควรนำมาแสดง
```

จะเห็นข้อความเช่น `กำลังพาไปจุด Bครับ` ตามด้วยคำบรรยายภาพเมื่อข้อความ Robot จบ `/old` ส่งเวลาถ่ายภาพเก่าเพื่อทดลองการข้ามข้อมูลหมดอายุ ใช้ `/help` ดูคำสั่งและ `/quit` เพื่อออก ตัวส่งจำลองส่งข้อมูลแต่ละครั้งเพียงครั้งเดียว เมื่อหยุดส่งและข้อมูลหมดอายุ node จะส่งข้อความว่างกับ TTL ศูนย์เพื่อล้างซับ

แก้ประโยคได้ใน `catalog/subtitles.py` ชื่อบูธใช้ `catalog/destinations.py` เดิม ส่วน `SubtitleComposer` ใน `subtitle_logic/composer.py` เก็บสถานะล่าสุดและประวัติเหตุการณ์แยกกัน ตรวจอายุ เลือกข้อความเดียว และป้องกันการพูดซ้ำ ตัว node ดูแลการแปลง message กับการ publish เท่านั้น

ถ้าจะเริ่มอ่านโค้ด subtitle ให้ไล่ตามหน้าที่นี้

| ไฟล์ | สิ่งที่อ่านได้จากไฟล์นั้น |
| --- | --- |
| `subtitle_logic/models.py` | `NavigationSnapshot`, `SceneSnapshot`, `Caption` เก็บข้อมูลอะไรบ้าง |
| `subtitle_logic/formatting.py` | `format_navigation()` เลือกประโยคและชื่อปลายทางอย่างไร |
| `subtitle_logic/composer.py` | เก็บ event และ caption ที่กำลังอ่าน เลือกแหล่งสดและคำนวณ TTL ส่วน `tick()` คืนข้อความหรือ clear เมื่อจำเป็น |
| `subtitle_node.py` | `_create_composer()` ตั้งค่าระยะเวลา ส่วน constructor เชื่อม publisher, subscriptions และ timer |

ใช้คลาสกับส่วนที่ต้องเก็บสถานะ ได้แก่ composer และ ROS node ส่วนการจัดข้อความเป็นฟังก์ชันที่รับข้อมูลแล้วคืนข้อความ ชนิดข้อมูลแยกเป็น dataclass เพื่อให้อ่าน field ได้ตรง ๆ ตัวส่งทดลองยังอยู่ใน `testing/subtitle_input_node.py`

| ROS parameter | ค่าตั้งต้น | ความหมาย |
| --- | --- | --- |
| `subtitle_mode` | `standard` | เลือก `standard` หรือ `friendly` สลับระหว่างรันได้ |
| `subtitle_navigation_freshness_sec` | 2.0 | อายุสูงสุดของสถานะ Robot |
| `subtitle_scene_freshness_sec` | 10.0 | อายุสูงสุดนับจากเวลาถ่ายภาพ |
| `subtitle_max_ttl_sec` | 3.0 | เวลาแสดงซับสูงสุดต่อข้อความ |

TTL จริงจะสั้นลงตามอายุคงเหลือของแหล่งข้อมูลที่ใช้ และเป็นคนละเรื่องกับเวลา session ของ Backend เมื่อข้อมูลแหล่งหนึ่งเก่า จะใช้เฉพาะอีกแหล่งที่ยังสดได้ `generated_at` ของ VLM ไม่ได้ต่ออายุภาพเก่า ต้องปรับอายุภาพให้เหมาะกับความเร็ว VLM จริงตอนเชื่อมระบบ

heartbeat ใช้ต่ออายุความสดของสถานะเท่านั้น ไม่ทำให้เหตุการณ์เดิมหรือ deadline ของ caption ยาวขึ้น เหตุการณ์ navigation, notice และ scene แสดงเป็นประโยคแยกกัน และ Backend ล้างข้อมูลเมื่อถึง `stamp + ttl` โดยไม่เปลี่ยน message contract แต่เว็บเก็บข้อความล่าสุดไว้แสดงจนข้อความใหม่มาแทน

## Offline verification and evaluation

ตรวจส่วนจัดการคำขอแยกได้โดยไม่ต้องเปิด ROS หรือเรียก API

```bash
PYTHONPATH="$PWD/src/agent_pkg${PYTHONPATH:+:$PYTHONPATH}" \
	PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider \
	src/agent_pkg/test/test_intent_controller.py
```

After sourcing the environment above, run the behavior suite without credentials or model calls.

```bash
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider \
	-m 'not linter' src/agent_pkg/test
```

The integration test runs real ROS publishers, generated messages, and Actions in one process with an injected offline model. It checks interpretation without Robot or Action server, dispatch gates, advancing heartbeats during navigation, consecutive booth goals after ARRIVED, return to A using the same navigation phases, rejection of legacy start goals, and cancellation with a nonzero error code. Controller tests also cover disabling dispatch after arrival. It does not verify a cross-PC link, a real model's accuracy, Nav2, or physical movement. The package's original ament lint tests remain available separately.

Development and held-out utterance splits are packaged independently. Use the development split when changing the prompt and reserve held-out utterances for a subsequent check. The evaluator makes real provider calls only when explicitly run.

```bash
ros2 run agent_pkg intent_evaluate --split development
ros2 run agent_pkg intent_evaluate --split held_out
```

No live-model accuracy score is claimed by the offline tests. Fake model responses validate parser, adapter, and policy behavior.
