# TurtleBot3 LLM workspace (WebSocket transport)

ระบบแปลคำสั่งภาษาไทยเป็นปลายทาง `A/B/C/D`, ส่ง navigation Action ให้ TurtleBot3, สร้าง subtitle จากสถานะหุ่นกับคำบรรยายภาพ VLM และสื่อสารทั้งหมดผ่าน WebSocket ใน pure Python (รันได้ทั้งบน Windows, macOS และ Linux โดยไม่ต้องติดตั้ง ROS 2 หรือ Ubuntu)

## ติดตั้งบน Windows, macOS หรือ Linux

ใช้ Python 3.10–3.12 ร่วมกับ `uv` หรือ `python -m venv`:

```powershell
# Windows PowerShell
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -e src/ai_interfaces -e src/agent_pkg -e src/vlm_pkg pytest
Copy-Item .env.example .env -ErrorAction SilentlyContinue
```

```bash
# macOS / Linux
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e src/ai_interfaces -e src/agent_pkg -e src/vlm_pkg pytest
cp -n .env.example .env
```

ตั้งค่า `TB3_WS_URL` (ค่าเริ่มต้น `ws://127.0.0.1:8765`), `GROQ_API_KEY` และ `GROQ_SUBTITLE_API_KEY` ในไฟล์ `.env` โดยไม่ commit คีย์จริง

## สถาปัตยกรรม WebSocket

```mermaid
flowchart LR
    Web[หน้าเว็บ / มือถือ] -->|ข้อความหรือเสียง| Backend[Backend: session และ STT]
    Backend -->|WS publish /guide/user_request| Hub[WebSocket Hub]
    Hub -->|UserRequest| Intent[intent_node + Groq]
    Intent -->|WS publish /guide/intent_result| Hub
    Intent -->|WS action /guide/navigate| Hub
    Hub -->|GuideToDestination| Robot[Robot Bridge / MockRobot]
    Robot -->|WS publish /robot/navigation_state| Hub
    Camera[กล้อง / webcam] -->|WS publish /camera/image_raw| Hub
    Hub -->|Image| VLM[vlm_node + Groq]
    VLM -->|WS publish /vlm/scene| Hub
    Hub -->|NavigationState + Scene + IntentResult| Subtitle[subtitle_node]
    Subtitle -->|WS publish /vr/subtitle| Hub
    Hub -->|Subtitle| VR[Backend / Unity VR]
```

รายละเอียด schema และ JSON frames ทั้งหมดอยู่ใน [ai_interfaces](src/ai_interfaces/README.md)

## รันระบบ

รันทั้งชุดผ่าน `run_stack.py` (เริ่ม WebSocket hub พร้อม `intent_node` และ `subtitle_node`):

```bash
python run_stack.py --components hub,intent,subtitle --subtitle-mode friendly
```

ทดลองในเครื่องเดียวกันด้วย `mock_robot` แทนหุ่นจริง:

```bash
python run_stack.py --components hub,mock_robot,intent,subtitle
```

หรือเปิดแยกแต่ละ process โดยชี้ `--ws-url` (หรือ `TB3_WS_URL`) ไปยังเครื่องที่รัน `tb3-ws-hub`:

```bash
tb3-ws-hub --host 0.0.0.0 --port 8765
intent_node --ws-url ws://127.0.0.1:8765 --clock-skew-sec 0.6
subtitle_node --ws-url ws://127.0.0.1:8765 --subtitle-mode friendly
mock_robot --ws-url ws://127.0.0.1:8765
```

## เครื่องมือ CLI (`tb3-ws`) และ Probe

ดูข้อความบน topic, ปรับโหมด subtitle ระหว่างรัน, หรือตรวจการเชื่อมหุ่นแบบอ่านอย่างเดียว:

```bash
tb3-ws echo /vr/subtitle --ws-url ws://127.0.0.1:8765
tb3-ws param set /subtitle_node subtitle_mode friendly --ws-url ws://127.0.0.1:8765
tb3-ws param get /intent_node clock_skew_sec --ws-url ws://127.0.0.1:8765
python tools/robot_vm_link_probe.py --ws-url ws://127.0.0.1:8765 --samples 10 --timeout 5 --warmup-sec 2
```

## จุดหมาย A/B/C/D

| ID | ชื่อบนป้าย | ภาษาอังกฤษ | ตำแหน่งตาม handoff |
| --- | --- | --- | --- |
| A | โซนกู้ภัย | RESCUE ZONE / SEARCH & RESCUE | มุมล่างซ้าย |
| B | โซนการแพทย์ | MEDICAL ZONE / MEDICAL AID | มุมบนซ้าย |
| C | โซนส่งเสบียง | SUPPLY ZONE / SUPPLY DROP-OFF | มุมบนขวา |
| D | ศูนย์บัญชาการ | COMMAND CENTER / MISSION CONTROL | มุมล่างขวา |

คำสั่ง `start`, "กลับจุดเริ่มต้น", Staff Return และ Auto-return ใช้รหัสปลายทาง `D` ส่วน "ไปจุด A" หมายถึงโซนกู้ภัย พิกัดจริงเก็บที่ฝั่ง Robot Bridge เท่านั้น

## ทดสอบอัตโนมัติ

รันชุดทดสอบทั้งหมดแบบ offline บน Windows/macOS/Linux:

```bash
pytest -q
```

ชุดทดสอบประกอบด้วย unit tests, WebSocket pub/sub/RPC/action tests, structural gate ห้าม import ROS 2/Linux-only APIs และ end-to-end probe tests
