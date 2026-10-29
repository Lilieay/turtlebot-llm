# Station ABCD handoff

## จุดหมาย ABCD และชื่อบนป้าย (29 ตุลาคม 2026)

| ID | ชื่อบนป้าย | ภาษาอังกฤษ | ตำแหน่งตาม handoff |
| --- | --- | --- | --- |
| A | โซนกู้ภัย | RESCUE ZONE / SEARCH & RESCUE | มุมล่างซ้าย |
| B | โซนการแพทย์ | MEDICAL ZONE / MEDICAL AID | มุมบนซ้าย |
| C | โซนส่งเสบียง | SUPPLY ZONE / SUPPLY DROP-OFF | มุมบนขวา |
| D | ศูนย์บัญชาการ | COMMAND CENTER / MISSION CONTROL | มุมล่างขวา |

สั่งได้ด้วย ID, เสียงอ่านตัวอักษร และชื่อโซน เช่น "ไปจุดดี", "พาไปโซนการแพทย์", "go to mission control" คำคุย "สวัสดี" และ "ดีมาก" ไม่ใช่คำสั่งไป D

`start`, "กลับจุดเริ่มต้น", Staff Return และ Auto-return หมายถึง **D ศูนย์บัญชาการมุมล่างขวา** ส่วน "ไปจุด A" ยังหมายถึงโซนกู้ภัย พิกัด A/B/C เปลี่ยนจากชุดเดิมด้วย ห้ามเก็บพิกัดใน LLM ให้ Robot Bridge แปลง ID เป็นพิกัดตาม handoff

Action `/guide/navigate`, `GuideToDestination` และ message เดิมไม่เปลี่ยน schema เพิ่ม D เป็นค่าของ string `destination_id` จึง build เฉพาะ `agent_pkg` สำหรับการเปลี่ยน ABCD นี้ แล้วเปิด Backend/Intent/Subtitle ใหม่เพื่อโหลดรายการและ prompt ใหม่ หากยังไม่เคย build `IntentDispatch` ให้ทำตามขั้นตอนติดตั้ง interface ของ Staff ก่อน

ก่อนเดินจริง ให้ทีม Robot ยืนยันว่า deploy/build บน Pi สำเร็จแล้ว และตรวจแบบอ่านอย่างเดียว:

```bash
ros2 param get /robot_bridge_node valid_destinations
```

ต้องมี A B C D การแก้ source ใน VM ไม่ยืนยันว่า Pi ใช้แล้ว Handoff ระบุว่ายังไม่ได้ทดลองหุ่นเดินจริง ชุดสนามจริงมีขนาด 2×2 เมตร ส่วน `size_m=[3.2,3.5]` เป็นขอบ grid ของภาพ map ห้ามใช้ย่อ/ขยายพิกัดหุ่นหรือเป้าหมาย

อ้างอิง `README_LLM_ABCD_TH.md`, `arena_metadata.json` ใน `vr_handoff_20261029_abcd` และภาพป้าย `S__22085635_0.jpg` ถึง `S__22085638_0.jpg` ในโฟลเดอร์ `pic`

ชุดตรวจคำพูดแบบ inference-only ไม่ส่ง ROS Goal:

```bash
python -m agent_pkg.testing.intent_evaluation --split stations_abcd
```

คำสั่งนี้เรียก provider จริงและใช้ quota ใช้เฉพาะเมื่อต้องการตรวจ prompt กับโมเดลจริง ส่วน unit/integration tests ใช้ fake inference และ MockRobot ใน ROS domain แยกจากหุ่นจริง

## ผลตรวจในเครื่อง 29 ตุลาคม 2026

- LLM: 467 tests ผ่าน รวมการกู้ navigation reader โดย import แพ็กเกจจาก install-colcon จริง (ไม่นับ style/license checks เดิม 3 รายการ)
- Backend: 152 tests ผ่าน รวม ROS จริงกับ FakeModel/MockRobot ใน domain 178 แยกจากหุ่นจริง
- JavaScript: 42 tests ผ่าน และ launcher smoke ผ่าน
- ทดสอบเบราว์เซอร์: ปุ่มชื่อโซนครบ A–D, กดศูนย์บัญชาการแล้วส่งคำขอ D และแสดงผลใน Staff ถูกต้อง พร้อมตรวจ desktop/tablet/mobile ถึง 320px
- โมเดล Groq จริงแบบ inference-only: ผ่าน 11/11 กรณีที่ทำเสร็จจากชุด 19 กรณี แล้วหยุดเมื่อเจอ HTTP 429 อีก 8 กรณียังไม่ได้ทดสอบกับ provider จริง ไม่ส่ง ROS Goal จากการประเมินนี้
- ทดสอบหุ่นจริงหลังแก้เวลาและ reader ค้าง: A และ B ได้ Action terminal status 4 / error_code 0 และส่งคำสั่ง D ต่อได้ใน Intent process เดิม ยังไม่ได้ยืนยันครบทุกจุดหรือภาพซับบนอุปกรณ์ VR จริง

build agent_pkg ลง workspace หลักและเปิด Intent รุ่นแก้ reader แล้ว เครื่องอื่นที่ pull งานนี้ต้อง build และเปิด Backend/Intent/Subtitle ใหม่เพื่อโหลดรายการและ prompt ใหม่ รอให้งานนำทางจบก่อนรีสตาร์ท การปิด node ไม่ใช่ Emergency Stop

## เปลี่ยนจุดกลับเป็น D ศูนย์บัญชาการ

ตามคำขอเพิ่มเติม `start`, "กลับจุดเริ่มต้น", Staff Return และ Auto-return ใช้ D ตั้ง `START_BOOTH_ID=D` ใน Backend ส่วน A ยังคงเป็นโซนกู้ภัย ตำแหน่งพิกัดไม่เปลี่ยนจาก handoff ซับกลับถึงจะระบุจุด D และชื่อศูนย์บัญชาการด้วย

ผล provider จริง 11 กรณีข้างต้นเป็นรอบก่อนเปลี่ยน Home จึงยังไม่ยืนยันคำสั่ง start→D กับ provider จริงหลังแก้ รอบ Home D ตรวจด้วย unit tests, FakeModel และ ROS/MockRobot โดยไม่เรียก provider ซ้ำระหว่างติดโควตา
