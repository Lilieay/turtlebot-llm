# เตรียมตรวจการเชื่อม ROS กับ Robot หลายเครื่อง

สถานะ: implement ใน repo แล้ว; การยืนยัน contract และเชื่อม Robot จริงยังรอไฟล์/เครื่อง peer

อัปเดต 19 ตุลาคม 2026: ผู้ใช้ยืนยันว่าเชื่อมกับหุ่นได้และรับ NavigationState ได้หลังใช้ `setup_demo_auto_ip.sh robot` โดยปิด firewall ระหว่าง debug ด้วย ยังแยกสาเหตุไม่ได้ ให้คง config ที่ใช้งานได้ไว้ตามคำขอผู้ใช้ ใช้สคริปต์นี้ตัวเดียวสำหรับทั้ง local และ robot ข้อเสนอเรื่อง network profile และ daemon ใน Task 4 ด้านล่างเป็นแผนเดิม ไม่ให้ใช้เปลี่ยนค่าชุดที่เชื่อมสำเร็จ ดูค่าปัจจุบันและหลักฐานใน [README](../../README.md#ชุดตั้งค่าที่เชื่อมสำเร็จ)

## ยึดเป้าหมายวันจันทร์

พิสูจน์ว่าเครื่องเรารับ NavigationState และเรียก Navigation Action ของ Robot ได้จริง เก็บหลักฐาน request ID, Action status และ error code แยกการเชื่อม ROS ออกจากผลการเดินทาง

ยึด contract ของ Robot ตามเอกสาร `LLM_to_VM_ROS2_Jazzy_Connection_Guide.docx` ก่อน ฝั่ง Robot ยังไม่ต้องเปลี่ยน implementation

ทำเฉพาะ repo นี้ Backend อยู่รอบถัดไป ไม่เปลี่ยน VR หรือเนื้อหา subtitle ไม่เพิ่ม conversation context, retry, recovery หรือ flow กลับบ้าน

## Task 1: ยืนยัน interface และ config ที่ Robot ใช้จริง

- [ ] ขอไฟล์ `GuideToDestination.action`, `NavigationState.msg` และ SUPER_CLIENT XML ที่ใช้อยู่จริงจากฝั่ง Robot หรือใช้สำเนาที่ได้รับมาแล้ว
- [ ] เทียบชนิด field และลำดับกับ repo นี้ อย่าอาศัยเพียงชื่อชนิดจาก `ros2 action list`
- [ ] ยืนยัน IP Discovery Server และ server configuration ใน XML เอกสารระบุ `192.168.1.17:11811`, domain `30`, ROS Jazzy และ `rmw_fastrtps_cpp`
- [ ] เก็บ `UserRequest`, `IntentResult`, `SceneObservation` และ `Subtitle` ของเราไว้ ไม่ copy ทับ package ทั้งโฟลเดอร์

เกณฑ์ผ่าน: รู้ schema ของ Action และ NavigationState ที่ตรงกับ Robot จริง และมี XML ที่ตรวจได้ หากยังไม่ได้ไฟล์ ให้ระบุว่า schema ตามเอกสารเป็นข้อสมมติ ห้ามสรุปว่า wire contract ตรงแล้ว

## Task 2: คืน valid_until ใน Action และสร้างก่อนส่ง Goal

- [ ] เพิ่ม `builtin_interfaces/Time valid_until` หลัง `destination_id` ใน `src/ai_interfaces/action/GuideToDestination.action` ตาม schema จริงจาก Task 1 คง Result และ Feedback ตาม Robot
- [ ] เพิ่มค่าเริ่มต้น `GOAL_VALIDITY_SEC = 30.0` ใน `catalog/settings.py` และ ROS parameter `goal_validity_sec` ใน `intent_node.py`
- [ ] ตรวจ parameter ว่าเป็นจำนวน finite และมากกว่า 0 เหมือน timing parameters เดิม
- [ ] ส่งค่า validity เข้า `NavigationAction` โดย adapter เป็นผู้สร้าง `valid_until = ROS now + validity` ก่อน `send_goal_async()` ใช้ ROS clock ของ node เดียวกัน
- [ ] คง request ID ที่รับมาจาก Backend ไม่สร้าง ID ใหม่ใน intent

ไฟล์หลัก: `src/agent_pkg/agent_pkg/commands/navigation_action.py`, `intent_node.py` และ `catalog/settings.py`

validity จำกัดเวลาที่ Goal ยังรับได้ ไม่ใช่เวลาสูงสุดในการเดิน ไม่ใช่ deadline ของ UserRequest และไม่เริ่มนับก่อนรอ LLM ค่า 30 วินาทีเป็นค่าเสนอสำหรับ integration ปรับผ่าน ROS parameter ได้โดยไม่แก้ schema ห้ามใช้ timestamp ไกลหลายปีเพื่อข้าม expiry check

ไม่ใส่ valid_until ใน UserRequest และไม่ย้าย logic ของ Robot Guard มาใน controller การได้รับ ABORTED หรือ EXPIRED ไม่ทำให้ retry อัตโนมัติ

เกณฑ์ผ่าน: generated Action มี field ตรงกับ Robot และ Goal ที่ adapter ส่งมีเวลาที่คำนวณจากเวลาส่งจริง ค่า validity เปลี่ยนได้ผ่าน parameter

## Task 3: ปรับ tests และ local mock ให้ใช้ schema ใหม่

- [ ] อัปเดต `test_interface_serialization.py` ให้ตรวจ field ใหม่และ CDR round trip ของ timestamp
- [ ] อัปเดต `test_navigation_action.py` ด้วย fake ROS clock ตรวจปลายทางและเวลาหมดอายุ รวมการส่งสอง Goal คนละเวลาที่ต้องได้ deadline ใหม่
- [ ] อัปเดต `test_intent_node.py` ให้ตรวจ parameter และ wiring ของ validity
- [ ] อัปเดตผู้สร้าง Goal โดยตรงใน `test_mock_action_integration.py` ให้ใส่ deadline ที่ยังไม่หมดอายุ
- [ ] ตรวจ local mock กับ schema ใหม่ ไม่เพิ่ม expiry guard หรือเปลี่ยน flow ของ mock ในงานนี้ ระบุว่า local mock ไม่ได้จำลอง Robot Guard ทั้งหมด
- [ ] Build `ai_interfaces` และ `agent_pkg` ใน `build-colcon` และ `install-colcon` ตาม README แล้วรัน focused tests กับ behavior tests ของ agent_pkg

เกณฑ์ผ่าน: local intent → mock Action และ IntentResult ยังทำงาน ส่วน tests ตรวจ expiry encoding ได้โดยไม่ต้องเรียก Groq หรือเชื่อมเครื่องเพื่อน

## Task 4: เพิ่ม profile หลายเครื่องโดยเก็บ profile local ไว้

- [x] ใช้ `source ./setup_demo_auto_ip.sh local` สำหรับ local และ `source ./setup_demo_auto_ip.sh robot` สำหรับ integration โดยเก็บสคริปต์ setup ตัวใหม่เพียงตัวเดียว
- [ ] ตรวจชื่อ profile ก่อนตั้งค่า ใช้ profile เพื่อเลือกเฉพาะ ROS network configuration
- [ ] local ใช้ domain `83`, discovery range `LOCALHOST` และล้าง discovery-server กับ XML overrides ของ robot profile เพื่อให้สลับกลับได้จริง
- [ ] robot ใช้ domain `30`, discovery range `SUBNET`, `rmw_fastrtps_cpp`, Discovery Server และ SUPER_CLIENT XML จาก Task 1
- [ ] เปิดให้เปลี่ยน IP ผ่าน `TURTLEBOT_DISCOVERY_SERVER` และ path XML ผ่าน `TURTLEBOT_FASTDDS_PROFILE` ไม่ hardcode path ส่วนตัวใน source ค่า server เริ่มต้นใช้ค่าจากเอกสาร ส่วน XML ต้องระบุ path ที่มีไฟล์จริง
- [ ] ตรวจว่า XML อ่านได้ และไม่เหลือ environment ที่ขัดกับ profile เช่น `ROS_LOCALHOST_ONLY`, `ROS_STATIC_PEERS` หรือ XML override อีกชื่อหนึ่ง ตรวจ transport ที่ XML ระบุก่อนเปลี่ยน `FASTDDS_BUILTIN_TRANSPORTS`
- [ ] ตั้งทุกค่าให้ครบก่อน `ros2 daemon start` และเก็บ startup timeout กับ environment-only mode ที่เพิ่มไว้แล้ว
- [ ] บันทึกขั้นตอน restart CLI daemon ใน domain เป้าหมายเมื่อเปลี่ยน configuration ที่ daemon เคยใช้อยู่ ไม่ restart daemon ทุกครั้งที่ source

การ restart ต้องไม่เรียก `ros2 daemon stop` แบบรอไม่จำกัดขณะยังไม่มี daemon เพราะเครื่องนี้เคยค้างเมื่อ probe port ว่าง หากต้อง restart ให้เริ่ม daemon โดยตรงก่อน แล้ว stop/start แบบมี timeout

ROS CLI daemon ในเครื่องเราเป็นคนละ process กับ Fast DDS Discovery Server บน Robot VM ต้องตั้งค่าและรันทั้งสองฝั่งให้ถูก

เกณฑ์ผ่าน: shell syntax ผ่าน สลับ local → robot → local แล้ว environment ตรงกับ profile ไม่มีค่าหลงเหลือ และ source ซ้ำไม่ restart daemon เมื่อ profile กับ config เดิม

## Task 5: เตรียมคำสั่งตรวจเชื่อมข้ามเครื่อง

- [ ] เพิ่มคู่มือ integration ใน README หรือเอกสารย่อยที่ README ลิงก์ถึง ระบุ shell setup ของ Backend, intent, subtitle และ CLI ให้ใช้ robot profile เดียวกัน
- [ ] ตรวจ network ระหว่าง WSL ของเราและ Robot VM รวม firewall และ DDS data traffic ระหว่าง endpoints ไม่ตรวจแค่ port discovery
- [ ] ตรวจเวลาทั้งสองเครื่อง และใช้ ROS system time ตรงกันสำหรับรอบนี้ ยืนยัน heartbeat จาก Robot อัปเดต timestamp ต่อเนื่องในช่วงที่ freshness 2 วินาทียังใช้ได้
- [ ] เริ่มด้วยรับ `/robot/navigation_state` และตรวจว่า `/guide/navigate` ติดต่อได้
- [ ] เตรียมตัวอย่างส่ง Goal ผ่าน ROS CLI โดยสร้าง request ID ใหม่กับ valid_until จากเวลาปัจจุบันตาม schema ใหม่ ไม่ส่ง Goal จริงระหว่างทำแผนหรือทดสอบ local
- [ ] ทดสอบกับ integration mock ของฝั่ง Robot ก่อน ตรวจ goal status, feedback และ result หากใช้ production ที่ NOT_READY ให้แยก ABORTED/error 15 ซึ่งยืนยันการรับส่งได้ ออกจากผลสำเร็จของการนำทาง
- [ ] เมื่อ Robot mock รายงานพร้อม จึงทดสอบ intent ด้วยคำขอใหม่ ยังคง readiness check เดิม ถ้า Robot เป็น NOT_READY ให้ทดสอบ transport ด้วย direct Action แทน ห้ามแก้ intent ให้ข้าม guard เพื่อทำให้เดโมดูผ่าน
- [ ] ปิด mock_robot ในเครื่องเราเมื่อใช้ bridge ของเพื่อน ไม่เปิด server ชื่อ `/guide/navigate` สองตัวใน domain เดียวกัน

เกณฑ์ผ่านบนหลายเครื่อง: รับสถานะจริงจาก Robot ได้, ส่ง Goal ที่มี deadline ถูกต้องถึง Robot ได้, และรับ terminal result ที่จับคู่คำขอได้ เมื่อใช้ Robot mock ที่พร้อม ให้ตรวจ feedback และผลจบงานด้วย บันทึก IP, profile, schema และผลตรวจจริง

คู่มือยังต้องระบุข้อจำกัดนี้:

- Backend ยังส่ง UserRequest เข้า intent ได้ แต่คำสั่งที่ Backend ส่ง Action ตรง เช่น กลับ start ยังไม่ได้ใส่ valid_until จึงอาจถูก Robot ปฏิเสธ จนกว่าจะทำงาน Backend รอบถัดไป
- Backend ที่โหลด interface รุ่นเก่าอยู่ต้องหยุดและเริ่มใหม่หลัง rebuild ห้ามปล่อย old generated Action ค้างอยู่ใน process
- flow ของเรายังอนุญาตบูธถัดไปหลัง ARRIVED แต่ Robot ตามคู่มือกำหนดให้กลับ start ก่อน ทดสอบหนึ่ง Goal ต่อรอบหรือส่ง start โดยตรงให้กลับ HOME ก่อนรอบถัดไป ไม่แก้ policy ตอนนี้
- การรับ ABORTED/error 15 ยืนยันเส้นทาง Action แต่ไม่ได้ยืนยัน feedback หรือการเดินสำเร็จ
- ยังไม่ถือว่า VR เชื่อมสำเร็จจนกว่า receiver ของ VR จะรับ `/vr/subtitle` จริง การปรับฝั่ง VR เป็นงานแยกตามผู้ใช้กำหนด
- ยืนยันจาก timestamp ที่วิ่งจริงว่า bridge ส่ง heartbeat อย่าแก้ QoS เพื่อกลบสถานะเก่า Subscriber RELIABLE/VOLATILE ของเรารับ publisher RELIABLE/TRANSIENT_LOCAL ได้ จึงไม่บังคับแก้ QoS ในรอบนี้

## Task 6: บันทึกทางสลับกลับและงาน Backend รอบถัดไป

- [x] บันทึก `source ./setup_demo_auto_ip.sh local` สำหรับกลับ local หลังเปลี่ยน profile และเริ่ม node ใหม่ด้วย environment local
- [ ] ใช้ local mock กับ schema ที่มี valid_until ต่อได้ ไม่ต้องถอด field เพื่อทำเดโมเครื่องเดียว
- [ ] แยกการเปลี่ยน schema, adapter และ network profile เป็น diff ที่ตรวจย้อนกลับได้ ไม่แก้ไฟล์ระบบ ROS ใต้ `/opt/ros`
- [ ] หากภายหลังต้องถอด valid_until จริง ให้เปลี่ยน interface พร้อม Robot และผู้ส่ง Action ทั้งหมด แล้ว rebuild และ restart processes ร่วมกัน ห้ามใช้ runtime flag เลือกส่ง wire schema สองแบบบน Action ชื่อเดียว
- [ ] ระบุงาน Backend รอบถัดไป: เติม valid_until ให้ทุกเส้นทางส่ง Action ตรง รวม start โดยใช้ clock และ validity ที่ตกลงกัน ทดสอบแยกก่อนบอกว่าเว็บใช้งานครบ flow ได้

เกณฑ์ผ่าน: กลับ local ได้ด้วย profile โดยไม่แก้ source และมีคำอธิบายแยกชัดเจนระหว่างการสลับ config กับการ rollback shared schema

## ลำดับส่งมอบ

ทำ Task 1 → 2 → 3 → 4 → 5 → 6 ก่อนเริ่มตรวจ git diff เพื่อเก็บงาน IntentResult และ daemon setup ที่ยังไม่ commit ไว้ครบ

เตรียม code ตามเอกสารได้ก่อนเมื่อยังขาดเครื่อง Robot แต่ต้องบันทึกสิ่งที่ยังไม่ได้ยืนยัน การทดสอบ transport จริงต้องมี IP/XML/schema ของจริงและคนเปิด Robot bridge ไม่มีผล local test ใดใช้แทนหลักฐานข้ามเครื่องได้

## ผลการทำงาน

- [x] เพิ่ม `valid_until` ใน Action ตาม schema ที่ระบุในคู่มือ และเพิ่ม parameter `goal_validity_sec` ค่าเริ่มต้น 30 วินาที; adapter คำนวณ deadline ใหม่จาก ROS clock ทุกครั้งที่ส่ง
- [x] ปรับ serialization, adapter, parameter และ mock integration tests; local mock ยังคงไม่ตรวจ expiry
- [x] มี `local`/`robot` profile; ปัจจุบันใช้ `setup_demo_auto_ip.sh` ตัวเดียว โดยคง logic และ config ของตัวใหม่ที่ผู้ใช้เชื่อมสำเร็จไว้
- [x] เพิ่ม README สำหรับ setup, ตรวจ state/action, restart daemon แบบจำกัดเวลา และขั้นตอน integration
- [x] Build `ai_interfaces` และ `agent_pkg`; tests ผ่าน `243 passed, 3 deselected`
- [ ] ยังไม่ได้เทียบกับไฟล์ Action/NavigationState/XML จริงของ Robot หรือทดสอบข้ามเครื่อง; `valid_until` จึงเป็น schema ตามเอกสาร ไม่ใช่ contract ที่ยืนยันจาก peer
- [ ] Backend ที่ส่ง Action ตรงยังไม่ใส่ `valid_until`; ต้องทำรอบ Backend ภายหลังตามขอบเขตที่กำหนด
