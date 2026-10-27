# ผลทดสอบ YOLO — 26 ตุลาคม 2026

ใช้ YOLOE-26n text-prompt checkpoint `yoloe-26n-seg.pt`
รายการวัตถุเริ่มต้น 7 ประเภท, CPU, image_size 640, confidence 0.35,
uncertain_below 0.55 และตรวจต่อเนื่อง (`interval_sec=0.0`)
เฉพาะ YOLO เปลี่ยนเป็นโหมดนี้ ส่วน VLM Cloud ยังคงพัก 5 วินาที

## สภาพแวดล้อมที่ทดสอบจริง

| สภาพแวดล้อม | รายละเอียด |
| --- | --- |
| Mac | arm64, Python 3.9.6, torch 2.8.0, torchvision 0.23.0 |
| VM | UTM `Ubuntu 24.04 ROS2 VLM`, Ubuntu 24.04 ARM64, ROS 2 Jazzy, Python 3.12 |
| VM workspace | `/home/tong/ros2_ws/turtlebot-llm/YOLO` |
| dependencies | ultralytics 8.4.189, NumPy 1.26.4, OpenCV 4.11.0 |
| tokenizer | Ultralytics/CLIP commit `7ffa84b3bfa40c42ecc1c77147a855e69cb2dd40` |

Mac และ VM มี venv แยกใน `YOLO/.venv` และมี weights/encoder ที่ cache แล้ว
VM ใช้ CPU wheels ของ PyTorch และ build ROS executable ด้วย Python ใน venv
ไม่เรียก Groq/Gemini และไม่ใช้ API key ระหว่างทดสอบ

## ผลทดสอบ

| การตรวจ | ผล |
| --- | --- |
| Mac: pytest รวมโหมดต่อเนื่อง | 41 passed, 2 skipped เพราะไม่มี ROS ใน Mac interpreter |
| VM: pytest รวม ROS middleware จริง | 43 passed, 0 skipped |
| ROS package discovery | colcon พบ `yolo_pkg` ใน `YOLO/` |
| ROS build | สำเร็จ พบ executable `yolo_node` และ `yolo_camera` |
| Python dependencies | pip check ผ่านใน Mac venv และ VM venv |
| Static checks | Ruff E/F ผ่าน, Python parse/compile ผ่าน, git diff --check ผ่าน |
| ตัวอย่าง shell ในคู่มือ | bash -n ผ่าน 20 blocks |
| Git/secret hygiene | ไม่พบรูปแบบ API key ในไฟล์ใหม่; env, venv, weights และ encoder ถูก ignore |

pytest ตรวจ settings ผิดรูปแบบ, label mapping, normalized boxes,
คะแนน confidence, ความไม่แน่ใจ, ข้อความกรณีไม่พบวัตถุ,
schema JSON, การเริ่มงานถัดไปทันทีในโหมดต่อเนื่อง, ไม่ซ้อน inference,
การตั้งพักแบบทศนิยม/5 วินาทีเมื่อผู้รันเลือกเอง และการข้ามภาพเก่า

เพิ่ม regression tests หลังผู้ใช้รายงานอ่านภาพกล้องได้ครั้งแรกแล้วเกิด
`Webcam frame unavailable`: จำลองการอ่านสะดุดแล้วกลับมาได้,
การปิด/เปิดกล้องหมายเลขเดิม, กล้องเปิดใหม่ไม่สำเร็จ, หยุดเมื่อครบ timeout,
ภาพว่าง, การคืนทรัพยากร และการรับผล inference ที่ค้างอยู่ระหว่างกล้องสะดุด
ส่วน regression tests ใช้กล้องจำลอง; ผลกล้องจริงแยกอยู่ด้านล่าง
การแก้นี้อยู่ใน standalone CLI; ROS camera path เดิมไม่ได้ใช้ recovery class นี้

หลังผู้ใช้รายงานหน้าจอว่างระหว่างเริ่มโปรแกรม ได้ตรวจต่อบน Mac จริง:

- ไม่พบโปรเซส yolo_pkg.cli เก่าที่ยังค้างอยู่ขณะตรวจ
- โหลด Detector ได้ประมาณ 1.69 วินาทีในรอบที่วัด
- เปิดกล้อง 0 และอ่านภาพได้ 12 frame ต่อเนื่อง ขนาด 1920×1080
- รอบก่อนเปลี่ยนค่าเริ่มต้น (พัก 5 วินาที): รัน CLI พร้อม preview 18 วินาที ได้ผลตรวจ 3 รอบ
  จบด้วย SIGINT แบบเดียวกับ Ctrl+C, exit status 0 และคืนกล้อง
- ไม่บันทึกภาพ/วิดีโอจากกล้องจริงและไม่ส่งภาพไปบริการภายนอก
- ยังทำซ้ำอาการหน้าจอว่างค้างไม่ได้ จึงไม่ยืนยันสาเหตุของรอบที่ผู้ใช้พบ
- เพิ่มสถานะก่อนโหลดโมเดล ก่อนเปิดกล้อง และหลังได้ frame แรก
  พร้อม tests ว่าสถานะถูกแสดงก่อนขั้นตอนที่อาจรอ และ Ctrl+C จบได้ในขั้นตอนจำลอง

ตัวนับ timeout ของกล้องเริ่มเมื่อ native read คืนผลว่าอ่านไม่ได้
ไม่ได้รับประกันว่าจะขัดจังหวะ VideoCapture/open/read ที่ค้างอยู่ใน native driver ได้

## โหมดต่อเนื่อง: กล้องจริงบน Mac

หลังเปลี่ยน YOLO เป็น interval 0 รัน CLI พร้อมหน้าต่างกรอบวัตถุเดียว
ใช้กล้อง 0 ขนาด 1920×1080 และ CPU เช่นเดิม ตั้ง SIGINT ให้หยุดอัตโนมัติหลัง 12 วินาที

- ได้ผลตรวจ 120 รอบ รวมช่วงเริ่มต้นโหลดโมเดลและเปิดกล้อง
- median ช่วงห่างระหว่างผล 0.067 วินาที หรือประมาณ 15 ผล/วินาทีขณะตรวจต่อเนื่อง
- median inference 26.87 ms
- exit status 0; ปิดกล้อง/หน้าต่างหลังทดสอบ ไม่บันทึกภาพ/วิดีโอ
- ไม่เรียก Cloud และไม่ใช้ API key

ความถี่นี้เป็นผลรอบทดสอบบนเครื่องนี้ ไม่รับประกัน 15 FPS ทุกเครื่องหรือทุกสภาพแสง
CLI วาดกรอบบน source frame ของผลที่เสร็จแต่ละชุด และข้าม frame ระหว่างที่ worker ยังไม่พร้อม
ทดสอบ CLI ด้วย frame จำลองเพิ่มว่าผลหลายรอบอัปเดตหน้าต่างเดียว
และกรอบไม่ถูกนำไปแปะบนภาพคนละรอบ
ตรวจ `git diff -- src/vlm_pkg` แล้วไม่มีการเปลี่ยนไฟล์ VLM

ROS integration test ใช้ detector จำลองกับ middleware จริง เพื่อยืนยันว่า:

- รับ `sensor_msgs/Image` ผ่าน subscriber ได้
- ส่ง `SceneObservation` และ `std_msgs/String` JSON ได้จริง
- รักษา timestamp และ frame_id ของภาพเดิม
- ใช้ observation_id เดียวกันในสอง topic และสร้างรหัสใหม่ต่อผล
- ส่ง demo flag และคะแนนของวัตถุครบ
- โหมด interval 0 รับภาพถัดไปและส่งผลต่อเนื่องโดยไม่ต้องรอ 5 วินาที
- โหมด interval 5 ที่ระบุเอง ยังรอครบช่วงพักก่อนรับงานถัดไป
- ภาพเก่าจากต้นทางถูกข้าม และไม่มีการประมวลผลภาพที่ใช้ไปแล้วซ้ำ

## โมเดลจริงแบบไม่ใช้ Cloud

ทดสอบด้วยภาพ `bus.jpg` ที่มากับแพ็กเกจ Ultralytics และภาพดำที่สร้างในเครื่อง
สคริปต์ `scripts/smoke_local.py` บล็อก Python TCP connect/connect_ex
ตั้งแต่ก่อนสร้าง Detector และนับความพยายามเชื่อมต่อ

| สภาพแวดล้อม | TCP connect attempts | คนที่ตรวจพบในตัวอย่าง | วัตถุในภาพดำ | median 6 รอบ |
| --- | --- | --- | --- | --- |
| Mac CPU | 0 | 4 | 0 | 29.01 ms |
| Ubuntu VM CPU | 0 | 4 | 0 | 92.87 ms |

Mac 6 รอบอยู่ในช่วง 28.73–83.69 ms; VM อยู่ในช่วง 92.76–132.10 ms
เวลาเป็น prediction รวม preprocessing/postprocessing หลังโหลดโมเดลแล้ว
ไม่รวมเวลาตั้งต้น/ดาวน์โหลด และไม่ใช่การรับประกันความเร็วทุกภาพหรือทุกเครื่อง
ภาพดำไม่ใช่ชุดทดสอบ false positives ที่ครอบคลุม

ตรวจภาพตัวอย่างเดิมใน VLM-test บน Mac เพิ่มด้วย:
ภาพโต๊ะ/แล็ปท็อปไม่มี detections ในรายการเริ่มต้น
แล็ปท็อปไม่ได้อยู่ใน prompt list จึงไม่ได้ใช้ผลนี้สรุปว่าโมเดลตรวจวัตถุทั่วไปไม่ได้
ไม่ส่งภาพนี้ออกจากเครื่อง

## ภาพ → โมเดลจริง → ROS จริง

รัน `scripts/smoke_ros.py` ใน Ubuntu VM โดยใช้ domain 91 และ discovery ภายในเครื่อง
สร้าง image publisher กับ subscriber สองผลลัพธ์บน topic ชื่อสุ่มเฉพาะการทดสอบ

ผลจริง:

- ภาพตัวอย่างถูกวิเคราะห์ด้วย YOLOE จริง ตรวจพบคน 4 รายการ
- คำบรรยาย `ในภาพ: พบคน 4 รายการ` ออกทั้ง SceneObservation และ JSON
- observation_id ตรงกัน, header ตรงกับภาพเข้า และ `is_demo=true`
- เวลา inference ในการทดสอบ ROS รอบแรก 182.2 ms; รอบหลังปรับโหมดต่อเนื่อง 189.98 ms
- สคริปต์จบด้วย exit status 0 และปิด node หลังทดสอบ

ทดสอบนี้ไม่ใช้กล้องหุ่น ไม่เชื่อม Robot/Nav2 และไม่เรียก Bridge/Unity

## ขอบเขตที่ยังไม่ยืนยัน

- เว็บแคม Mac ทดสอบสั้น ๆ ตามด้านบนแล้ว; ยังไม่ได้วัดความเสถียรระยะยาว
- กล้องหุ่น/USB passthrough เข้า VM ยังไม่ได้ทดสอบ
- ความแม่นยำกับกล่องกระดาษ กรวย และสภาพแสง/มุมในสนามจริง ยังไม่มี labeled evaluation
- ความเสถียรระยะยาว การเคลื่อนไหว ภาพเบลอ และวัตถุถูกบัง ยังไม่ได้วัด
- เครือข่ายกล้องต่างเครื่อง → YOLO → Bridge → Unity ยังต้องทดสอบกับทีม
- การแปลงกรอบภาพเป็นตำแหน่งบนสนาม/โลก 3D ต้องมีข้อมูลเพิ่ม โค้ดนี้ยังไม่ทำ
- คะแนน confidence ไม่ใช่เปอร์เซ็นต์ความถูกต้องที่ปรับเทียบแล้ว

คำสั่งติดตั้ง รันซ้ำ และ flow อยู่ใน [README_TH.md](README_TH.md)
