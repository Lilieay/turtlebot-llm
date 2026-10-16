# ภาพรวมการทำงาน

ระบบรับข้อความผู้ใช้ แปลงเป็น intent แล้วส่งปลายทางให้ Robot โดยแยกหน้าที่ของแต่ละไฟล์ดังนี้

```text
agent_pkg/
├── intent_node.py               เชื่อมส่วนต่าง ๆ และจัดการ ROS node
├── catalog/
│   ├── destinations.py          ชื่อบูธ ชื่อเรียก และรหัสปลายทาง
│   └── settings.py              รุ่นโมเดล timeout และค่าตั้งต้นของ node
├── intent_logic/
│   ├── interpreter.py           ตีความข้อความและตรวจคำตอบจาก LLM
│   ├── controller.py            จัดการคำขอและติดตามงานจนจบ
│   └── policy.py                ข้อมูลคำขอและกติกาเวลา/ความพร้อม
├── groq/
│   ├── model.py                 เรียก Groq API
│   └── prompts.py               system prompt และ prompt สำหรับตีความ
├── commands/
│   └── navigation_action.py     ส่ง Action และอ่านผลจาก Robot
├── input/
│   └── ros_input.py             รับข้อความ ROS และแปลงเป็นข้อมูลภายใน
└── testing/
    ├── text_input_node.py       พิมพ์ข้อความส่งเข้า intent_node
    ├── mock_robot.py            Robot จำลอง
    ├── intent_evaluation.py     ประเมิน intent กับโมเดล
    └── evaluation/              ข้อมูลตัวอย่างสำหรับประเมิน
```

เครื่องมือทดลองอยู่ใน `testing/` ส่วน tests อัตโนมัติอยู่ใน `src/agent_pkg/test/` แต่ละโฟลเดอร์ของโค้ดมี `__init__.py` สำหรับประกาศ Python package

## แก้ตรงไหนเมื่อต้องการเปลี่ยนค่า

- แก้ชื่อบูธ ชื่อเรียก หรือรหัสปลายทางใน `catalog/destinations.py`
- แก้รุ่นโมเดล timeout หรือค่าตั้งต้นของ node ใน `catalog/settings.py`
- แก้คำสั่งที่ให้ LLM อ่านใน `groq/prompts.py`
- แก้วิธีเรียก Groq API ใน `groq/model.py`
- แก้การรับข้อมูล ROS ใน `input/ros_input.py`
- แก้ node พิมพ์ข้อความทดลองใน `testing/text_input_node.py`
- แก้การส่งคำสั่งให้ Robot ใน `commands/navigation_action.py`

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

Controller เก็บงานปัจจุบันใน `ActiveRequest` เป็นผู้ดูแล worker, คำขอซ้ำ, deadline และการรอผล Robot เพียงที่เดียว การแก้สถานะเหล่านี้ยังเกิดใน ROS executor ตัวเดียว ส่วน worker ทำเฉพาะงาน LLM แล้วคืนผล

`commands/navigation_action.py` ดูแลการรับส่ง Action และการแปลงชนิดข้อมูล

### อ่าน controller ตามขั้นตอน

`receive_request()` รับข้อความแล้วให้ worker เรียกโมเดล ส่วน timer เรียก `poll()` เพื่อตรวจผลที่เสร็จแล้วครั้งละหนึ่งขั้น การรอผลนี้ใช้ `Future` ซึ่งเป็นตัวแทนของผลลัพธ์ที่จะได้ภายหลัง จึงไม่ต้องหยุด ROS node รอโมเดลหรือ Robot

| ขั้นตอน | กำลังรออะไร | เมธอดที่อ่านผล |
| --- | --- | --- |
| `THINKING` | โมเดลตีความข้อความ | `_finish_inference()` |
| `SENDING` | Robot ตอบรับหรือปฏิเสธ goal | `_finish_goal_response()` |
| `RUNNING` | Robot แจ้งผลเดินทาง | `_finish_action_result()` |
| `UNCERTAIN` | ยังสรุปผลคำสั่งไม่ได้ | `poll()` ยังตรวจ Future เดิม หากยังมีผลให้รอ |

`wait_deadline` คือเวลาสิ้นสุดการรอของขั้นตอน Action ปัจจุบัน ใช้นาฬิกาภายใน process ส่วน `Request.deadline_ns` คือ deadline จาก Backend สำหรับเริ่มคำสั่ง ทั้งสองค่าใช้คนละหน้าที่ เมื่อหมดเวลารอ Action ระบบไม่ส่งซ้ำเอง และยังอ่านผลเดิมที่มาช้าได้

`model` ต้องมี `complete(prompt)` ที่คืนข้อความกับ `close()` ส่วน `navigation` ต้องมี `server_is_ready()`, `send()`, `receive_goal()` และ `receive_result()` ตัวจริงของสองส่วนนี้คือ `GroqIntentModel` กับ `NavigationAction` ชุดทดสอบแทนด้วย fake เพื่อทดลอง controller โดยไม่เรียก API

เมื่อเรียกโมเดลไม่สำเร็จ ผลเช่น `Failed(code='model_error', exception_type='TimeoutError')` ช่วยแยกชนิดปัญหา ชื่อชนิด error จะอยู่ใน log โดยไม่แนบข้อความ exception จากผู้ให้บริการ ส่วน error จาก Action จะแสดงขั้นตอนกับชนิด error เช่นกัน

## กติกาก่อนส่งคำสั่ง

- Deadline กันการเริ่มคำสั่งเดินทางที่หมดอายุ ไม่ใช่กำหนดเวลาเดินถึง
- Request ID กันการส่งคำสั่งเดิมซ้ำ ภายใน 256 คำสั่งที่เคยพยายามส่งล่าสุดของ process
- ตรวจ Robot readiness เมื่อจะส่ง Action หลังแสดงผล intent แล้ว
- ถ้ายังไม่ทราบว่าหุ่นรับ goal ไปหรือยัง จะเก็บงานค้างไว้และไม่ส่งซ้ำเอง

ระบบ session จริงยังไม่ได้เชื่อม `session_id` เป็นเพียงข้อมูลที่รับมา ไม่ใช่การยืนยันสิทธิ์ผู้ใช้

## ใช้อธิบายความคืบหน้ากับอาจารย์

> ตอนนี้แยกส่วนรับส่ง ROS ส่วนจัดการคำขอ และส่วนส่ง Action ออกจากกันแล้ว ระบบแปลงข้อความเป็นปลายทางสองบูธและทดสอบกับ mock Robot ได้ ส่วน QR/session ยังรอเชื่อม Backend และยังต้องทดสอบกับ Robot จริงก่อนใช้งาน

ชุดทดสอบอัตโนมัติใช้ fake model ตรวจ logic กับ mock ROS ไม่ใช่คะแนนความแม่นยำของ LLM จริง วิธี build และคำสั่งทดลองอยู่ด้านล่าง

---

# Guide intent pipeline

This intent pipeline accepts visitor text, interprets one supported destination, checks current Robot readiness, and sends a `GuideToDestination` Action. The visitor allowlist contains Computer Science booth 09 and Mathematics and Statistics booth 10. `start` is a system destination and cannot be selected by the interpreter.

The default endpoints match the shared interface contract. Input uses `/guide/user_request`, navigation uses `/guide/navigate`, and Robot state uses `/robot/navigation_state`. Their defaults live in `catalog/settings.py`; standard ROS topic and Action remapping remains available.

Session authority, session revision, revocation, and the cancel/return-home coordination contract remain deferred. `UserRequest.session_id` is metadata and does not authorize movement. The node logs this limitation on startup. Mock tests use a separate ROS domain, with all participating test terminals on the same domain.

## Build and environment

Run from the workspace root on Ubuntu 24.04 with ROS 2 Jazzy. The project virtual environment must provide the dependencies declared in `setup.py`, pytest, and colcon. No model credentials are needed for tests.

```bash
source /opt/ros/jazzy/setup.bash
source .venv/bin/activate
python -m colcon --log-base log-colcon build --base-paths src \
  --build-base build-colcon --install-base install-colcon \
  --packages-up-to agent_pkg
source install-colcon/setup.bash
export PYTHONPATH="$PWD/.venv/lib/python3.12/site-packages${PYTHONPATH:+:$PYTHONPATH}"
export ROS_LOG_DIR=/tmp/turtlebot-intent-ros-logs
export ROS_DOMAIN_ID=83
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
```

Repeat the ROS, workspace, and virtual-environment setup in every terminal. The example above tests nodes on one machine. A Backend or Robot on another machine also needs the team's network discovery settings and matching ROS domain. Preserve the existing `PYTHONPATH` when adding the virtual environment, because ROS and generated interface imports also depend on it. `ROS_LOG_DIR` is useful when the default home log directory is unwritable. The domain number is a development choice; every participating terminal must use the same isolated domain.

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

ตัวส่งสร้าง request ID ใหม่และ deadline จากเวลา ROS ปัจจุบันบวก 30 วินาทีให้แต่ละข้อความ เปลี่ยนระยะเวลาได้ที่ `TEXT_REQUEST_VALID_FOR_SEC` ใน `catalog/settings.py` ข้อความว่างหรือบรรทัดที่เป็น UTF-8 ไม่สมบูรณ์จะไม่ส่ง

ตัวส่งรอ subscriber ได้ถึง 5 วินาที แล้วเรียก publish หนึ่งครั้งและกลับไปรอข้อความใหม่ `Published` หมายถึงเรียกส่งใน process แล้ว ดู `Received request` ฝั่ง `intent_node` เพื่อยืนยันว่าข้อความถึง ระบบไม่ได้ส่งซ้ำอัตโนมัติ

## ทดลองส่ง Action ด้วย mock Robot

เพิ่ม Robot จำลองใน terminal ที่สามซึ่งตั้ง environment เหมือนกัน

```bash
ros2 run agent_pkg mock_robot
```

เมื่อ Robot พร้อม ข้อความที่ตีความเป็น `Navigate` จะส่ง Action ได้ Mock ส่ง NavigationState ทุก 0.1 วินาที รวมถึงขณะเดินทาง เมื่อถึงบูธจะอยู่ที่ `ARRIVED` และ `ready_for_goal: false`

หลังถึงบูธ ให้สั่ง mock กลับ `start` ก่อนทดลองการเดินทางครั้งถัดไป คำสั่งนี้เป็นการทดลองปลายทางระบบโดยตรง การจัดการจบ session ยังรอเชื่อม Backend

```bash
DEV_HOME_DEADLINE=$(python -c 'import time; print(int(time.time()) + 30)')
ros2 action send_goal /guide/navigate \
  ai_interfaces/action/GuideToDestination \
  "{request_id: 'dev-home-${DEV_HOME_DEADLINE}', destination_id: 'start', valid_until: {sec: ${DEV_HOME_DEADLINE}, nanosec: 0}}" \
  --feedback
```

Mock ส่ง `RETURNING_HOME` ระหว่างกลับ และส่ง `HOME` พร้อมรับคำสั่งเมื่อถึงจุดรอ การ cancel ใช้กลไกของ ROS Action ตามปกติ

## ตรวจว่าข้อความถึงหรือยัง

เปิด `intent_node` ค้างไว้คนละ terminal กับ `text_input_node` และใช้ ROS domain เดียวกัน

- `Published <id>` ฝั่งตัวส่งหมายถึงเรียก publish แล้ว
- `Received request <id>` ฝั่ง `intent_node` ยืนยันว่าข้อความเข้าถึง callback
- `Accepted request <id>` หมายถึงรับคำขอไปตีความแล้ว
- `Intent outcome: ...` คือผลการตีความ ซึ่งแสดงก่อนตรวจว่าจะส่ง Action ได้หรือไม่
- `Dispatch blocked by Robot readiness or server` หมายถึงแปลง intent แล้ว แต่ยังส่งคำสั่งให้หุ่นไม่ได้

ใช้ตัวรับ ROS มาตรฐานตรวจช่องทางได้ในอีก terminal ที่ตั้ง environment เหมือนกัน

```bash
ros2 topic echo /guide/user_request ai_interfaces/msg/UserRequest --qos-reliability reliable
```

หาก echo รับได้แต่ `intent_node` ไม่มี `Received request` ให้ตรวจ workspace และ node ที่รัน หาก echo ก็ไม่รับ ให้ตรวจ DDS ระหว่าง process ต่อ การตัดการรอ acknowledgment ฝั่งตัวส่งไม่ได้แก้ปัญหาเครือข่าย

## Request and uncertainty rules

Text and model output are validated by the interpreter. ROS timestamps are decoded at the input boundary. A Navigate decision additionally requires a nonblank request ID and a future deadline before Action dispatch. IDs remain opaque; no custom length or internal-space restriction is imposed. Deadline controls starting a goal, not finishing a trip.

The node handles one request at a time. It interprets text without requiring Robot state or an Action server, then logs the decision. Only Navigate results go through command ID, deadline, duplicate, Robot readiness, and Action-server checks before dispatch. Readiness requires a nonfuture source `NavigationState.stamp`, a `READY` or `HOME` phase, `ready_for_goal: true`, and zero error code. Replayed messages cannot become fresh just by being received again. Out-of-order source stamps are ignored. Robot and LLM clocks must share a synchronized time base.

Three parameters accept finite positive seconds. `state_freshness_sec` defaults to 2, `action_response_timeout_sec` to 5, and `action_result_timeout_sec` to 60. The Action watchdogs measure local waiting time. A watchdog or uncertain send/result keeps the node blocked and never resends. A later known rejection or terminal result can release the local ticket, but a newer Robot readiness stamp is still required. A readiness heartbeat alone cannot resolve uncertain Action acceptance. There is no automatic recovery handshake.

The bounded local cache records the last 256 command IDs at the moment a send is attempted. Clarification, unsupported input, failed interpretation, blocked navigation, and busy requests do not consume an ID. A send with unknown acceptance remains remembered. Duplicate input may be interpreted again, but an already-attempted ID cannot send another Action while retained. The cache does not persist through restart, and eviction permits older IDs to be accepted again. Robot must provide its own durable deduplication policy before production use. Restarting a node is not proof that an uncertain goal has stopped.

One model worker owns at most one call. Expiring an input does not free its worker slot until that call actually completes. The controller owns request state and polls model and Action futures from the single ROS executor without blocking subscriptions. Shutdown waits for model work before closing the provider client.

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
  src/agent_pkg/test/test_catalog.py \
  src/agent_pkg/test/test_intent.py \
  src/agent_pkg/test/test_intent_boundaries.py \
  src/agent_pkg/test/test_groq_intent_model.py \
  src/agent_pkg/test/test_intent_controller.py \
  src/agent_pkg/test/test_navigation_action.py \
  src/agent_pkg/test/test_intent_node.py \
  src/agent_pkg/test/test_mock_action_integration.py \
  src/agent_pkg/test/test_intent_evaluation.py \
  src/agent_pkg/test/test_text_input_node.py
```

The integration test runs real ROS publishers, generated messages, and Actions in one process with an injected offline model. It checks interpretation without Robot or Action server, dispatch gates, advancing heartbeats during navigation, explicit return-home, and standard cancel. It does not verify a cross-PC link, a real model's accuracy, Nav2, or physical movement. The package's original ament lint tests remain available separately.

Development and held-out utterance splits are packaged independently. Use the development split when changing the prompt and reserve held-out utterances for a subsequent check. The evaluator makes real provider calls only when explicitly run.

```bash
ros2 run agent_pkg intent_evaluate --split development
ros2 run agent_pkg intent_evaluate --split held_out
```

No live-model accuracy score is claimed by the offline tests. Fake model responses validate parser, adapter, and policy behavior.
