# TurtleBot3 LLM Workspace (ROS 2 Jazzy)

ระบบ AI สำหรับหุ่นยนต์ไกด์ **TurtleBot3** บน **ROS 2 Jazzy (Ubuntu 24.04)** ทำหน้าที่แปลคำสั่งภาษาไทย/อังกฤษจากผู้เข้าชมเป็นจุดหมาย `A / B / C / D`, ควบคุมและติดตามงานนำทางร่วมกับ Robot Bridge/Nav2, สร้างซับไตเติลแบบเรียลไทม์สำหรับหน้าเว็บและแว่น VR และรองรับการบรรยายภาพหน้ากล้องด้วย VLM

---

## ภาพรวมการทำงาน

```mermaid
flowchart LR
    Web[หน้าเว็บ / มือถือ] -->|ข้อความหรือเสียง| Backend[Backend: session และ STT]
    Backend -->|/guide/user_request| Intent[intent_node + Groq]
    Intent -->|/guide/intent_result| Backend
    Intent -->|/guide/intent_dispatch| Backend
    Intent -->|Action /guide/navigate| Robot[Robot Bridge + Nav2]
    Robot -->|/robot/navigation_state| Intent
    Robot -->|/robot/navigation_state| Backend
    Robot -->|/robot/navigation_state| Subtitle[subtitle_node]
    Camera[กล้องบน TurtleBot3] -->|sensor_msgs/Image| VLM[vlm_node + Groq]
    VLM -->|/vlm/scene| Subtitle
    Subtitle -->|/vr/subtitle| Backend
    Subtitle -->|/vr/subtitle| VR[Unity / VR]
    Backend -->|WebSocket| Web
```

### ความสามารถหลักในปัจจุบัน

1. **แปลคำสั่งเป็นจุดหมาย (Intent Interpretation — `intent_node`)**
   - รับคำขอที่ผ่านการจัดการ session จาก Backend ทาง `/guide/user_request` แล้วเรียก Groq LLM เพื่อตีความเป็น `NAVIGATE`, `CLARIFY`, `UNSUPPORTED` หรือ `FAILED`
   - ส่งผลตีความที่ `/guide/intent_result` และหลักฐานการส่งคำสั่งให้หน้า Staff ที่ `/guide/intent_dispatch`
   - ตรวจความพร้อมของหุ่น, ความสดของสถานะ (`NavigationState`), กันคำขอซ้ำ, รองรับการยกเลิกงาน (`/guide/cancel_navigation` หรือคำว่า `หยุด` / `ยกเลิก`) และสอบถามผลย้อนหลังแบบ read-only (`/robot/navigation_outcome`) อัตโนมัติเมื่อผล Action ไม่แน่นอน โดยไม่ส่ง Goal ซ้ำเอง
2. **สร้างซับไตเติลสำหรับเว็บและ VR (Subtitle Pipeline — `subtitle_node`)**
   - รวมข้อมูลจากสถานะหุ่น (`/robot/navigation_state`), ผลตีความ (`/guide/intent_result`) และคำบรรยายภาพ (`/vlm/scene`) แล้วส่งออกที่ `/vr/subtitle` ตามลำดับความสำคัญ (ข้อผิดพลาด → ข้อความตอบกลับ → เหตุการณ์นำทาง → ภาพจาก VLM)
   - รองรับ 2 โหมดคือ **`standard`** (ข้อความมาตรฐานจาก catalog) และ **`friendly`** (ตอบคำคุยทั่วไปอย่างเป็นมิตรโดยยังคงใช้ข้อความมาตรฐานสำหรับสถานะนำทาง) และแยกบัญชี `GROQ_SUBTITLE_API_KEY` ออกจาก `GROQ_API_KEY` ของ Intent
3. **บรรยายภาพจากกล้อง (VLM Scene Observer — `vlm_node`)**
   - รับภาพจากกล้องหุ่นยนต์ (`/camera/image_raw`) หรือ webcam แล้วเรียก Groq Vision (`qwen/qwen3.8-27b`) ส่งคำบรรยายภาษาไทยสั้น ๆ ไปยัง `/vlm/scene` เพื่อแสดงประกอบซับไตเติลโดยไม่แทรกแซงการควบคุมหุ่นยนต์
4. **ระบบสำรองโควตา (Google Fallback — ปิดเป็นค่าเริ่มต้น)**
   - รองรับการสลับไปใช้ Google Gemini ชั่วคราวเฉพาะกรณี Groq ตอบ HTTP 429

---

## จุดหมายที่รองรับ (`A / B / C / D`)

| ID | ชื่อบนป้าย | ภาษาอังกฤษ | ตำแหน่งตาม handoff |
| --- | --- | --- | --- |
| A | โซนกู้ภัย | RESCUE ZONE / SEARCH & RESCUE | มุมล่างซ้าย |
| B | โซนการแพทย์ | MEDICAL ZONE / MEDICAL AID | มุมบนซ้าย |
| C | โซนส่งเสบียง | SUPPLY ZONE / SUPPLY DROP-OFF | มุมบนขวา |
| D | ศูนย์บัญชาการ | COMMAND CENTER / MISSION CONTROL | มุมล่างขวา |

คำสั่ง `start`, "กลับจุดเริ่มต้น", Staff Return และ Auto-return ใช้รหัสปลายทาง **`D`** (ศูนย์บัญชาการ) โดยฝั่ง LLM ไม่เก็บพิกัดแผนที่ ให้ Robot Bridge แปลง ID เป็นพิกัด Nav2

---

## โครงสร้างแพ็กเกจใน Repository

| โฟลเดอร์ | หน้าที่ |
| --- | --- |
| `src/agent_pkg` | โหนด `intent_node` (แปลคำสั่ง + ควบคุม Action), `subtitle_node` (สร้างซับไตเติล), catalog จุดหมาย, `mock_robot` และชุดทดสอบ |
| `src/ai_interfaces` | นิยาม ROS 2 messages (`UserRequest`, `IntentResult`, `IntentDispatch`, `NavigationState`, `SceneObservation`, `Subtitle`) และ `GuideToDestination` Action |
| `src/vlm_pkg` | โหนด `vlm_node` สำหรับส่งภาพเข้า Groq Vision และเผยแพร่ `SceneObservation` |
| `tools/` | เครื่องมือตรวจการเชื่อมต่อกับ Robot VM แบบ read-only (`robot_vm_link_probe.py`) และชุดสคริปต์ Tailscale |

---

## คู่มือและเอกสารที่เกี่ยวข้อง

### การใช้งานและการแก้ปัญหา
- **[คู่มือการติดตั้งและใช้งาน](docs/usage.md)** — ติดตั้ง ROS 2/Python, build `install-colcon`, ตั้งค่า `.env`, รันกับหุ่นจริง (LAN / Tailscale), สลับโหมด subtitle, รันเดโมกับ Backend และรันชุดทดสอบ
- **[การแก้ไขเมื่อเกิดปัญหา (Troubleshooting)](docs/troubleshooting.md)** — แก้อาการหน้าเว็บขึ้น READY แต่สั่งไม่ได้, เวลา Windows/WSL คลาดเคลื่อน, reader ค้าง, กู้ผล Action (`UNCERTAIN`), echo/probe, กล้อง และ Groq HTTP 429

### รายละเอียดแต่ละแพ็กเกจและคู่มือเฉพาะทาง
- **[`agent_pkg` README](src/agent_pkg/README.md)** — สถาปัตยกรรมภายใน Intent Controller, Subtitle Composer และเครื่องมือทดลอง
- **[`ai_interfaces` README](src/ai_interfaces/README.md)** — รายละเอียด schema ของ ROS 2 messages และ `GuideToDestination` Action
- **[`vlm_pkg` README](src/vlm_pkg/README.md)** และ **[คู่มือเชื่อมกล้อง → VLM → VR](src/vlm_pkg/docs/VLM_INTEGRATION_TH.md)** — การตั้งค่ากล้อง/VLM และผลตรวจใน [QA.md](src/vlm_pkg/QA.md)
- **[คู่มือ Google fallback](docs/google_fallback.md)** — การตั้งค่าและปิด/เปิด Gemini fallback เมื่อ Groq เต็มโควตา
- **[คู่มือ ROS 2 ผ่าน Tailscale](tools/tailscale/README_LLM_TH.md)** — รายละเอียดเครือข่าย Tailscale สำหรับ WSL
- **[บันทึกจุดหมาย A/B/C/D](docs/stations-abcd-20261029.md)** และ **[บันทึก release วันงาน (2026-10-28)](docs/releases/2026-10-28.md)**
