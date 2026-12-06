# agent_pkg

แพ็กเกจแปลคำสั่งภาษาไทยเป็นปลายทาง `A/B/C/D` ส่ง Action ให้ Robot และสร้าง subtitle สำหรับ VR ผ่าน WebSocket (`ai_interfaces.ws_node`)

## โครงสร้างภายใน

```text
agent_pkg/
├── intent_node.py               เชื่อม WebSocket inputs, controller และ navigation action
├── subtitle_node.py             รับสถานะหุ่น, VLM scene และ intent result เพื่อสร้างซับ
├── model_fallback.py            Google Gemini fallback เฉพาะ Groq HTTP 429
├── catalog/
│   ├── destinations.py          ปลายทาง A, B, C, D (D = ศูนย์บัญชาการ / จุดเริ่มต้น)
│   ├── subtitles.py             ข้อความซับมาตรฐานและคำตอบกรณีผิดพลาด
│   └── settings.py              ชื่อ topic/action, รุ่นโมเดล และ timeout
├── intent_logic/
│   ├── contracts.py             Protocol สำหรับ transport และ model
│   ├── interpreter.py           ตีความคำตอบ JSON จาก LLM
│   ├── controller.py            จัดการ state machine, watchdog และการส่ง goal
│   ├── policy.py                กติกาความพร้อม, freshness และ clock skew
│   └── recovery.py              สอบถาม outcome แบบ read-only เมื่อผล Action ไม่แน่นอน
├── groq/
│   ├── model.py                 เรียก Groq API
│   └── prompts.py               สร้าง prompt จาก catalog
├── subtitle_logic/              composer, dialogue worker, formatting และ models
├── commands/
│   └── navigation_action.py     ส่ง GuideToDestination ผ่าน WsActionClient
├── input/
│   └── ws_input.py              รับ UserRequest และ NavigationState จาก WebSocket
├── output/
│   ├── intent_result.py         ส่ง IntentResult
│   └── intent_dispatch.py       ส่ง IntentDispatch สำหรับหน้า Staff
└── testing/
    ├── mock_robot.py            Robot จำลองพร้อม /robot/navigation_outcome service
    ├── text_input_node.py       พิมพ์ข้อความส่งเข้า /guide/user_request
    ├── subtitle_input_node.py   ส่ง NavigationState/SceneObservation จำลอง
    └── intent_evaluation.py     ประเมิน prompt กับโมเดลจริง
```

## รันทดลองผ่าน WebSocket

เปิด hub และ mock robot แล้วส่งคำสั่งข้อความ:

```bash
python run_stack.py --components hub,mock_robot,intent,subtitle
```

ในอีก terminal ส่งข้อความทดสอบหรือเปลี่ยนโหมด subtitle:

```bash
text_input_node --ws-url ws://127.0.0.1:8765
tb3-ws param set /subtitle_node subtitle_mode friendly --ws-url ws://127.0.0.1:8765
tb3-ws echo /vr/subtitle --ws-url ws://127.0.0.1:8765
```

## กติกาการทำงานหลัก

- ปลายทางที่รองรับคือ `A`, `B`, `C`, `D` คำว่า "กลับจุดเริ่มต้น" / `start` ตีความเป็น `D`
- `IntentController` และ `SubtitleComposer` ทำงานบน single-threaded `SingleThreadedWsExecutor` เพื่อความปลอดภัยของสถานะ
- การตั้งค่าโมเดล, fallback และ timeout ยังเหมือนเดิมทั้งหมดใน `catalog/settings.py` และ `.env`

## ทดสอบ

```bash
pytest src/agent_pkg/test -q
```
