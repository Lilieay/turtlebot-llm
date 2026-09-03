## 🏗️ System Architecture

```mermaid
flowchart TD
    %% Inputs
    cam["Camera<br>/camera/image"]
    cmd["User Command<br>/audio_event"]
    state["/robot/state"]

    %% VLM Node
    vlm["VLM Node<br>-------------------<br>Image -> Perception<br>Structured Event"]

    %% Agent Node
    agent["Agent Node<br>-------------------<br>Context Manager<br>LLM Reasoning<br>Location Grounding<br>Policy / Safety<br>Action Validator<br>Action Dispatcher"]

    %% Outputs
    robot["Robot Control<br>/ ROS 2 Nav2"]
    vr["VR Team"]

    %% Connections
    cam --> vlm
    vlm -->|"/ai/perception/vision"| agent
    cmd --> agent
    state --> agent

    agent -->|"ExecuteTask<br>ROS Action"| robot
    agent -->|"/ai/state"| vr
```

---

## 🧩 System Components

รายละเอียดของแต่ละ Node และหน้าที่การทำงานภายในระบบ

| Node / Module | Internal Components | Description |
| :--- | :--- | :--- |
| **VLM Node** | - Image &rarr; Perception<br>- Structured Event | โมดูลประมวลผลภาพ ทำหน้าที่รับข้อมูลภาพจากกล้องและแปลงเป็นข้อมูลเชิงโครงสร้าง (Structured Event) หรือความเข้าใจภาพ (Perception) |
| **Agent Node** | - Context Manager<br>- LLM Reasoning<br>- Location Grounding<br>- Policy / Safety<br>- Action Validator<br>- Action Dispatcher | ศูนย์กลางการตัดสินใจของระบบ (Core Agent) ทำหน้าที่รวบรวมบริบท ตีความคำสั่งด้วย LLM วางแผนเส้นทาง ตรวจสอบความปลอดภัย และกระจายคำสั่งไปยังระบบที่เกี่ยวข้อง |
| **Robot Control** | - ROS 2 Nav2 | ส่วนควบคุมหุ่นยนต์ในโลกจริง รับ Action จาก Agent เพื่อสั่งการเคลื่อนที่และนำทาง |
| **VR Team** | - | ระบบปลายทางที่รับข้อมูลสถานะของ AI เพื่อนำไปแสดงผลหรือจำลองสภาพแวดล้อมใน Virtual Reality |

---

## 📡 Communication Interfaces (Topics & Actions)

ช่องทางการสื่อสารและ Data Flow ระหว่าง Node ต่างๆ 

| Interface / Topic | Source &rarr; Destination | Type | Description |
| :--- | :--- | :--- | :--- |
| `/camera/image` | Camera &rarr; VLM Node | Input Topic | ข้อมูลภาพดิบที่ได้จากกล้องของหุ่นยนต์ |
| `/audio_event` | User Command &rarr; Agent Node | Input Topic | คำสั่งจากผู้ใช้ (เสียงหรือข้อความ) |
| `/robot/state` | Robot &rarr; Agent Node | Input Topic | ข้อมูลสถานะปัจจุบันของหุ่นยนต์ (เช่น ตำแหน่ง, แบตเตอรี่) |
| `/ai/perception/vision` | VLM Node &rarr; Agent Node | Internal Topic | ข้อมูลสภาพแวดล้อมและสิ่งที่ตรวจจับได้จากภาพ |
| `ExecuteTask` | Agent Node &rarr; Robot Control | ROS Action | คำสั่งที่ผ่านการอนุมัติและพร้อมให้หุ่นยนต์ทำงาน |
| `/ai/state` | Agent Node &rarr; VR Team | Output Topic | ข้อมูลสถานะการทำงานและความคิดของ Agent ส่งให้ทีม VR |
