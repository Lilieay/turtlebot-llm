# ปรับ subtitle ให้แสดงตามเหตุการณ์และอ่านทีละประโยค

สถานะ: implementation และรอบแก้ review เสร็จแล้ว ตรวจ subtitle tests 54 tests ผ่านก่อนเชื่อม Robot จริง รายการในเอกสารนี้เป็นแผนต้นทาง กติกา scene TTL ปรับให้เริ่มตอนเลือกแสดงและจำกัดด้วย source freshness ส่วนปัญหา navigation หลาย goal วันที่ 26 ตุลาคม 2026 ยังเปิดค้าง ดู README หลัก

ผู้ลงมือแก้: `gpt-6-luna` ที่ `reasoning_effort=low`

ผู้ตรวจ: agent หลัก ตรวจ diff และรันการทดสอบด้วยตนเองหลัง Luna ส่งงาน

Branch: `feature/destination-admission-subtitle`

จุดเริ่มต้น: commit `9338454` ตรวจ working tree ก่อนเริ่ม และเก็บงานเดิมของผู้ใช้ไว้

## ทำให้ได้พฤติกรรมนี้

1. แสดง subtitle ทีละประโยค เลือกข้อความตามความสำคัญ
2. แจ้งเริ่มนำทาง ถึงจุดหมาย เริ่มกลับ และกลับถึง อย่างละหนึ่งครั้งต่อเหตุการณ์จริง
3. รับ heartbeat เพื่อทราบสถานะล่าสุด โดยไม่เริ่มอายุข้อความหรือแจ้งเหตุการณ์เดิมซ้ำ
4. แสดงคำบรรยาย VLM เมื่อไม่มีข้อความที่สำคัญกว่ารอแสดง
5. เก็บกฎแปลสถานะไว้ใน catalog เพื่อเพิ่มสถานะที่ทีม Robot ตกลงภายหลังได้

ตัวอย่างที่ต้องได้เมื่อแหล่งข้อมูลยังสด:

```text
เริ่มระบบที่ HOME       พร้อมนำทางครับ
รับ NAVIGATING ไป A     กำลังพาไปจุด A ครับ
รับ ARRIVED ที่ A       ถึงจุด A แล้วครับ
หมดช่วงอ่านข้อความ     พบโต๊ะและเก้าอี้ด้านหน้าครับ
รับ RETURNING_HOME      กำลังกลับจุดรอครับ
รับ HOME หลังกลับ       กลับถึงจุดรอแล้วครับ
```

ใช้คำบรรยายภาพตามที่ VLM ส่งมา ตัวอย่างด้านบนไม่ได้กำหนดให้โปรแกรมเติมคำหรือแก้ความหมายของผล VLM

## รักษาขอบเขตของข้อมูล

- ใช้ `NavigationState`, `SceneObservation`, `IntentResult` และ `Subtitle` เดิม รวมถึง topic เดิม
- ยังไม่เพิ่ม `REPLANNING`, `OBSTACLE` หรือ field ใหม่ เพราะยังไม่ได้ตกลงรูปแบบกับทีม Robot
- อย่าให้ VLM ยืนยันว่าหุ่นหยุด หลบ วางแผนใหม่ หรือเดินต่อเพราะวัตถุใด
- คงกฎเวลา การรับ packet ที่ใหม่กว่า และการปฏิเสธ timestamp ผิดรูปแบบ
- คงการแสดงข้อความปฏิเสธคำขอจาก `REQUEST_FAILURE_MESSAGES` โดยไม่ใช้ข้อความ provider โดยตรง
- คงพฤติกรรม intent, Action, mock robot และการควบคุมหุ่น
- แก้ความกระพริบที่การแสดงผล อย่าเพิ่มค่า freshness เพื่อกลบการขาดช่วงของข้อมูล

## แยกสถานะล่าสุดออกจากเหตุการณ์ที่ต้องแสดง

แก้ `SubtitleComposer` ให้จำสถานะล่าสุดสำหรับตรวจ freshness และจำเหตุการณ์สำหรับแสดงข้อความแยกกัน

1. รับ navigation ที่ผ่านการตรวจ timestamp ตามเดิม
2. เปรียบเทียบสถานะกับ navigation ที่ยอมรับล่าสุด ใช้ `phase`, `destination_id`, `request_id` และ `error_code` เป็นข้อมูลระบุการเปลี่ยนแปลง
3. timestamp ใหม่อย่างเดียวเป็น heartbeat ไม่ใช่เหตุการณ์ใหม่
4. request ใหม่ต้องแจ้งได้ แม้ phase และจุดหมายเหมือนเที่ยวก่อน
5. เก็บประวัติการเปลี่ยนสถานะข้ามการหมดอายุข้อความและช่วงที่ source เก่าเกินกำหนด
6. เมื่อ source กลับมาด้วยสถานะเดิม อย่าแจ้ง ARRIVED หรือ HOME ซ้ำเพียงเพราะเคย clear ไปแล้ว
7. phase หรือ error ใหม่แทนเหตุการณ์ navigation เก่าที่ยังรอแสดง เก็บเฉพาะเหตุการณ์ล่าสุด

แยกตัวตนของเหตุการณ์ออกจากข้อความ การแก้ด้วยการจำแค่ข้อความล่าสุดหรือ `_last_key` จะยังทำให้เหตุการณ์เดิมกลับมาเมื่อข้อความ VLM หมดอายุ

เมื่อรับ HOME ครั้งแรก ให้ใช้ "พร้อมนำทางครับ" ใช้ "กลับถึงจุดรอแล้วครับ" เฉพาะการเปลี่ยนจาก RETURNING_HOME มา HOME ที่รับได้ตามกฎ timestamp

Robot สามารถล้าง `request_id` และ `destination_id` เมื่อถึง HOME ได้ อย่าบังคับให้ ID ของ HOME ตรงกับ RETURNING_HOME จนไม่แสดงการกลับถึงจริง

## เลือกข้อความเดียวและกำหนดช่วงแสดง

ลำดับความสำคัญมีดังนี้:

1. เหตุการณ์ขัดข้องจาก Robot ใช้กฎ fault ที่มีอยู่
2. ข้อความปฏิเสธคำขอที่ยังไม่หมดอายุ
3. เหตุการณ์นำทาง
4. คำบรรยาย VLM ล่าสุดที่ยังสดและยังไม่ได้แสดง

ลบการประกอบข้อความด้วย ` · ` ข้อความ navigation มีเฉพาะ `request_id` ข้อความ scene มีเฉพาะ `observation_id` ข้อความ notice มีเฉพาะ `request_id` ของคำขอที่ถูกปฏิเสธ

ใช้ `subtitle_max_ttl_sec` เดิมเป็นช่วงแสดงสูงสุด ไม่ต้องเพิ่ม parameter ใหม่ในงานนี้

- เริ่ม deadline ของเหตุการณ์ navigation จาก packet ที่ทำให้เกิดเหตุการณ์ ไม่เลื่อน deadline ด้วย heartbeat
- deadline ต้องไม่เกินเวลาสร้าง caption บวก max TTL หรือเวลาหมด freshness ของ source ที่ใช้
- เหตุการณ์สำคัญกว่าหรือสถานะใหม่สามารถแทน caption ที่กำลังแสดงได้ทันที เช่น ARRIVED แทน NAVIGATING
- VLM ต้องไม่แทรก navigation หรือ notice ที่ยังอยู่ในช่วงแสดง
- เมื่อ notice แทน navigation อย่านำเหตุการณ์ navigation ที่เคยแสดงแล้วกลับมาพูดซ้ำ
- ถ้าเกิด navigation ใหม่ระหว่าง notice ให้เก็บเฉพาะเหตุการณ์ใหม่นั้น และแสดงหลัง notice เฉพาะเมื่อ deadline เดิมยังไม่หมด
- fault ใหม่ล้าง notice เดิมตามพฤติกรรมปัจจุบัน และไม่ให้ notice นั้นกลับมาเมื่อ fault จบ
- แสดง fault เดิมครั้งเดียวต่อการเปลี่ยนสถานะ ระหว่างที่สถานะ fault ยังสด ให้ระงับ scene ที่อาจกลบปัญหา หลังข้อความ fault หมดเวลา สามารถปล่อย subtitle ว่างได้
- เมื่อไม่มีข้อความให้แสดง ให้ clear หนึ่งครั้งพร้อม text ว่าง, TTL ศูนย์ และ ID ว่าง
- ใน tick ที่มีข้อความถัดไปพร้อมแสดง ให้ส่งข้อความนั้นโดยตรง ไม่ส่ง clear แล้วตามด้วยข้อความใน tick เดียวกัน

Backend ล้าง subtitle ที่ `stamp + ttl` อยู่แล้ว Composer ต้องถือว่า caption จบเมื่อถึง deadline จริง ห้ามรอจน source หมด freshness แล้วค่อยเริ่มเลือกข้อความถัดไป

## เก็บ VLM เฉพาะภาพล่าสุดและกรองข้อความซ้ำ

1. ตรวจ freshness จาก `SceneObservation.header.stamp` ตามเดิม อย่าใช้ `generated_at` ต่ออายุภาพ
2. ระหว่างรอ navigation หรือ notice ให้แทน scene ที่รอด้วยภาพล่าสุด ไม่สร้างคิวภาพย้อนหลัง
3. ภาพที่หมด freshness ขณะรอต้องถูกทิ้ง
4. เทียบข้อความหลัง trim และยุบ whitespace ก่อนตัดสินว่าเหมือนข้อความภาพที่แสดงล่าสุดหรือไม่
5. `observation_id` ใหม่ที่มีข้อความเหมือนเดิมต้องไม่ทำให้แสดงซ้ำ รวมถึงหลัง clear หรือแสดง navigation คั่น
6. เก็บ ID ของ source ที่ใช้แสดงจริง อย่าเปลี่ยน ID ของ caption เดิมเงียบ ๆ เมื่อรับภาพซ้ำ
7. scene ใหม่ที่มีข้อความต่างกันให้รอจน scene ที่แสดงอยู่ครบช่วงอ่าน ถ้ามีหลายภาพเข้ามาให้เก็บเฉพาะภาพล่าสุด
8. scene ว่างล้าง scene ที่รอ และยุติ caption scene เดิม โดยไม่ล้าง navigation หรือ notice ที่กำลังแสดง

การกรองครั้งนี้เป็นการเทียบข้อความ ไม่เพิ่ม LLM อีกตัวหรือการเดาความหมายของวัตถุ

## แก้ไฟล์ตามหน้าที่เดิม

| ไฟล์ | งาน |
| --- | --- |
| `src/agent_pkg/agent_pkg/subtitle_logic/composer.py` | จำเหตุการณ์ เลือกข้อความ กำหนด deadline และกันการเล่นซ้ำ |
| `src/agent_pkg/agent_pkg/subtitle_logic/models.py` | เพิ่มชนิดข้อมูลภายในเฉพาะที่ทำให้สถานะของ composer ชัดเจน |
| `src/agent_pkg/agent_pkg/subtitle_logic/formatting.py` | แปลงสถานะเป็นข้อความ และรองรับ HOME ตามบริบท |
| `src/agent_pkg/agent_pkg/catalog/subtitles.py` | รวมคำพูด เช่น "ถึงจุด A แล้วครับ" และข้อความ HOME เริ่มต้น |
| `src/agent_pkg/agent_pkg/subtitle_node.py` | ปรับเฉพาะ adapter ที่จำเป็น คงการตรวจเวลาและการแปลง ROS |
| `src/agent_pkg/test/test_subtitle_composer.py` | เปลี่ยนการทดสอบการต่อข้อความเป็นพฤติกรรมใหม่ และเพิ่มกรณีขอบเขต |
| `src/agent_pkg/test/test_subtitle_node.py` | ตรวจข้อความและ TTL ผ่าน ROS จริง |
| `src/agent_pkg/README.md` | อธิบายลำดับข้อความและความหมายของ HOME ตามพฤติกรรมใหม่ |

เริ่มจาก state ภายใน composer ที่เล็กที่สุด อย่าเพิ่ม framework สำหรับ queue หรือ event bus

## ทดสอบให้ครบก่อนส่งตรวจ

ใช้เวลาจำลองใน composer tests ไม่ใช้ sleep เพื่อพิสูจน์กรณีต่อไปนี้:

- HOME ตอนเปิดระบบแสดงพร้อมนำทาง และ heartbeat ไม่แสดงซ้ำ
- RETURNING_HOME เปลี่ยนเป็น HOME แสดงกลับถึงครั้งเดียว แม้ HOME ล้าง ID
- ARRIVED ตามด้วย heartbeat ต่อเนื่องแสดงถึงจุดหมายครั้งเดียว
- ARRIVED หมดอายุ source แล้วกลับมาด้วยสถานะเดิม ไม่แสดงถึงจุดหมายใหม่
- request ใหม่ไปจุดเดิมยังแจ้งได้
- ไม่มี caption ที่ต่อ navigation กับ scene
- VLM เข้ามาระหว่าง navigation ต้องรอ และใช้เฉพาะภาพล่าสุดที่ยังสด
- ภาพเดียวกันหรือข้อความเดียวกันที่เปลี่ยน observation ID ไม่แสดงซ้ำ
- ข้อความภาพต่างกันไม่แทรก scene ที่ยังอ่านไม่จบ
- ภาพว่างยุติเฉพาะ scene และไม่กระทบข้อความ Robot
- notice ซ้ำของคำขอเดิมไม่ยืดอายุ และ notice ของคำขอใหม่ยังแสดงได้
- fault แทรก notice และไม่ทำให้ notice เดิมกลับมา
- ข้อความที่เคยแสดงแล้วไม่กลับมาหลังข้อความสำคัญกว่าหมดอายุ
- timestamp เก่า ย้อนลำดับ ซ้ำ อนาคต และผิดรูปแบบไม่แทนแหล่งข้อมูลที่ใช้ได้
- ทุก caption หมดอายุไม่เกิน source ที่ใช้ และ heartbeat ไม่ต่ออายุเหตุการณ์
- เมื่อจบข้อความสุดท้าย clear เพียงครั้งเดียว ไม่มี clear แล้วเด้งข้อความเดิมกลับ

เพิ่ม ROS integration test ที่ส่ง navigation, heartbeat และ scene ผ่าน `SubtitleNode` จริง ตรวจลำดับข้อความ, ID, deadline และการ clear

## ส่งงานให้ agent หลักตรวจ

Luna ส่งรายชื่อไฟล์ที่เปลี่ยน สรุปการตัดสินใจ ผล tests และข้อจำกัดที่ตรวจไม่ได้ อย่า commit หรือ push ระหว่างการส่งตรวจ

agent หลักต้องทำสิ่งต่อไปนี้ก่อนรายงานว่าเสร็จ:

1. ตรวจ diff ทุกไฟล์ เทียบกับพฤติกรรมในแผน และตรวจว่ากฎ source freshness ยังอยู่
2. ไล่กรณี ARRIVED ขาด heartbeat แล้วกลับมา และ VLM ที่ข้อความเหมือนเดิมด้วยตนเอง
3. ตรวจว่า tests ยืนยันผลที่ผู้ใช้เห็น ไม่ลดการตรวจเพื่อให้ผ่าน
4. รัน subtitle unit tests และ ROS integration tests ด้วยตนเอง
5. ตรวจว่า Backend ยังใช้สัญญา `Subtitle.stamp + ttl` ได้ โดยไม่ต้องแก้ message
6. Build `ai_interfaces` และ `agent_pkg` ลง `install-colcon` ที่สคริปต์เดโมใช้อยู่
7. ตรวจ import จากแพ็กเกจที่ติดตั้งจริง เพื่อไม่ให้ source ใหม่กับตัวรันเป็นคนละรุ่นอีก

คำสั่งเริ่ม environment สำหรับการทดสอบ โดยไม่ต้องเปิดกล้องหรือเรียก Groq:

```bash
cd /home/lilieay/ros2_ws/turtlebot-llm
TURTLEBOT_START_ROS_DAEMON=0 source setup_demo_auto_ip.sh local
export PYTHONPATH="$PWD/src/agent_pkg${PYTHONPATH:+:$PYTHONPATH}"
export ROS_LOG_DIR=/tmp/subtitle-events-ros-logs
python3 -m pytest src/agent_pkg/test/test_subtitle_composer.py src/agent_pkg/test/test_subtitle_node.py -q
```

คำสั่ง build หลังตรวจและทดสอบ:

```bash
source /opt/ros/jazzy/setup.bash
colcon --log-base log-colcon build --build-base build-colcon --install-base install-colcon --packages-select ai_interfaces agent_pkg --cmake-args -DAMENT_CMAKE_SYMLINK_INSTALL=OFF
```

โฟลเดอร์ build เดิมใช้แบบ copy อย่าเพิ่ม `--symlink-install` ในคำสั่งนี้
