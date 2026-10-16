# TurtleBot3 LLM workspace

Ubuntu 24.04 และ ROS 2 Jazzy สำหรับรับข้อความผู้ใช้ แปลงเป็น intent ด้วย Groq รุ่น `openai/gpt-oss-20b` แล้วส่งปลายทางให้ Robot ผ่าน ROS 2 Action

เริ่มที่ [คำอธิบายภาษาไทยและวิธีทดลอง](src/agent_pkg/README.md) มีคำสั่ง build ทดลอง intent และ subtitle ด้วยข้อมูลจำลอง

## ส่วนประกอบ

| ส่วน | หน้าที่ |
| --- | --- |
| `src/agent_pkg` | แปลง intent ส่ง Action สร้าง subtitle และเครื่องมือทดสอบ |
| `src/ai_interfaces` | ข้อความและ Action ที่ทีมใช้ร่วมกัน |
| `src/vlm_pkg` | โครงแพ็กเกจสำหรับงาน VLM |

## คำสั่งรันปัจจุบัน

หลัง build และตั้ง environment ตามคู่มือแล้ว ใช้คำสั่งเหล่านี้

- `ros2 run agent_pkg intent_node` รับคำขอและส่ง Action
- `ros2 run agent_pkg mock_robot` เปิด Robot จำลองเมื่อต้องการทดลองส่ง Action
- `ros2 run agent_pkg text_input_node` พิมพ์ข้อความแล้วกด Enter เพื่อส่ง input ทดลอง
- `ros2 run agent_pkg subtitle_node` สร้างซับจากสถานะ Robot และคำบรรยาย VLM
- `ros2 run agent_pkg subtitle_input_node` ส่งสถานะกับคำบรรยายจำลองเพื่อทดลองซับ
- `ros2 run agent_pkg intent_evaluate --split development` ประเมิน intent กับโมเดลจริง

การแปลง intent ใช้เพียง `intent_node` กับ `text_input_node` ส่วน Robot หรือ mock ใช้เมื่อต้องการทดลองส่งคำสั่งนำทาง

ใช้ช่องทางตาม interface ของทีม `/guide/user_request`, `/guide/navigate` และ `/robot/navigation_state` ระบบ session จริงและการเชื่อมต่อ Robot จริงยังไม่ได้เชื่อมครบ การประเมินโมเดลจริงใช้ Groq API key ใน `.env`

ส่วน subtitle รับ `/robot/navigation_state` กับ `/vlm/scene` แล้วส่ง `/vr/subtitle` รุ่นนี้ใช้ข้อความตามสถานะและคำบรรยาย VLM โดยไม่เรียก LLM เรียบเรียงเพิ่ม

รายละเอียดชนิดข้อมูลอยู่ใน [ai_interfaces](src/ai_interfaces/README.md)

การให้ Backend ดูแลเวลา session และเลิกใช้ `valid_until` มีรายการงานของแต่ละคนใน [ร่างคุยกับทีม](REQUEST_FLOW_CHANGE.md) การเปลี่ยนนี้ต้อง rebuild interface ให้ตรงกันบนเครื่องที่เกี่ยวข้อง

เครื่องมือทดลองอยู่ใน `src/agent_pkg/agent_pkg/testing/` ส่วน tests อัตโนมัติอยู่ใน `src/agent_pkg/test/`
