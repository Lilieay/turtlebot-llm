# ผลตรวจ VLM

## Ubuntu VM / ROS 2 Jazzy — 24 ตุลาคม 2026

ทดสอบจริงใน UTM `Ubuntu 24.04 ROS2 VLM` บน Ubuntu 24.04.5 ARM64,
kernel `6.8.0-147-generic` โดยเก็บ VM Ubuntu 22.04 เดิมไว้ ไม่ commit/push

| การตรวจ | ผล |
| --- | --- |
| `colcon build` ของ `ai_interfaces` และ `vlm_pkg` | ผ่าน |
| `colcon test` ของ `vlm_pkg` รวม middleware จริง, flake8 และ pep257 | 83 ผ่าน, 1 ข้าม (copyright เดิม), 0 failures/errors |
| `ros2 run vlm_pkg vlm_node` ด้วยผู้ใช้ `tong` | เริ่ม node และหยุดด้วย SIGINT ได้ โดยไม่ส่งภาพจริง |
| ภาพจำลองหนึ่งภาพ → ROS Image → Groq จริง → ROS SceneObservation | ผ่าน ยืนยัน description, header เดิม, observation_id และ generated_at |
| `.env` ส่วนตัว | โหลดได้ เจ้าของเป็น `tong`, สิทธิ์ `600`, ไม่รวมใน source archive หรือ package installation |
| โหมด local / robot ของ `scripts/setup_vlm.sh` | ตรวจค่าตัวแปรผ่าน: local domain 83; robot domain 30, server 192.168.1.17:11811, SUPER_CLIENT |
| Ubuntu Desktop | บูตและล็อกอินบัญชีเดิมได้ |
| กล้องจริงใน VM | ยังไม่มี `/dev/video*` จึงไม่ได้ทดสอบ hardware |
| Bridged network ผ่าน Wi-Fi `en0` | ผ่าน รับ IP `192.168.1.124/24`; Mac ต่อ TCP/22 เข้า VM ได้; VM ใช้ DNS/HTTPS ไป Groq ได้ |
| ROS ข้ามเครื่อง / กล้องหุ่น | ยังไม่ยืนยัน `robot` profile พบเพียง `/parameter_events` และ `/rosout`; ping server ไม่ตอบ ซึ่งยังไม่พิสูจน์ว่า server ปิด |

ROS integration test ใช้คำตอบ cloud จำลองเพื่อไม่ใช้ quota ส่วนการทดสอบ
end-to-end แยกอีกหนึ่งครั้งใช้ Groq จริงกับภาพสี่เหลี่ยมสีแดงและวงกลมสีน้ำเงิน
ผลยืนยันการทำงานของเส้นทางข้อมูล ไม่ใช่การประเมินความแม่นยำกับฉากจริง

แก้ lint ของ Jazzy ที่กำหนด single quotes โดยตรวจว่า AST ของ Python ทั้ง 18 ไฟล์
เหมือนเดิม และกำหนด `ROS_LOG_DIR` ในสคริปต์ติดตั้งเพื่อให้รัน test ผ่าน system
service ที่ไม่มี HOME ได้ มี warning ของ Python 3.12 เกี่ยวกับ fork ใน flake8
แต่การทดสอบจบและไม่พบ failures

Log ใน VM: `/var/log/vlm-setup/recheck.log`, `postcheck.log` และ `network.log`
รายละเอียดการใช้งานและข้อจำกัดเครือข่าย: [VM_SETUP.md](docs/VM_SETUP.md)

## ผลเดิมบน macOS — 16 ตุลาคม 2026

ผลส่วนนี้เป็นการตรวจบน macOS ก่อนติดตั้ง VM และไม่ได้ยืนยัน ROS ในขณะนั้น

## ผลที่ทดสอบได้จริง

| การตรวจ | ผล |
| --- | --- |
| Unit tests และการทดสอบ lifecycle ด้วย ROS จำลอง | ผ่าน 80 กรณี |
| ROS integration test ผ่าน middleware จริง | ข้าม 1 กรณี เพราะไม่มี ROS 2 |
| Groq จริง โดยใช้คีย์จาก `.env` และภาพรูปทรงจำลอง | ผ่าน 1 คำขอ |
| OpenCV encode/decode JPEG จริง | ผ่าน ทั้งภาพแนวนอน แนวตั้ง และภาพแคบ |
| flake8 สำหรับ source, tests ใหม่ และ smoke script | ผ่าน |
| pydocstyle สำหรับ `vlm_pkg/` | ผ่าน |
| setuptools สร้าง sdist และ wheel พร้อม console entry point | ผ่าน |
| ตรวจ `.env` และคีย์จริงในไฟล์ที่ Git จะส่งและ staged diff | ไม่พบคีย์ |
| ตรวจ `.env` และคีย์จริงใน sdist/wheel | ไม่พบ |
| กล้องจริงหมายเลข 0 | ยังทดสอบเฟรมไม่ได้: macOS ไม่อนุญาตให้โปรเซสใช้กล้อง |
| `colcon build/test` และ ROS ข้ามเครื่อง | ยังไม่ได้ทดสอบ: เครื่องนี้ไม่มี ROS 2/colcon |

Coverage ของ source `vlm_pkg` ในชุดทดสอบนี้คือ 100% ของ statements และ branches
แต่ node ใช้ ROS doubles จึงไม่ยืนยันพฤติกรรม DDS, cv_bridge จริง หรือฮาร์ดแวร์
การ build ข้างต้นเป็น setuptools ไม่ใช่ `colcon build`

Groq ตอบเป็นภาษาไทยและระบุสี่เหลี่ยมสีแดงกับวงกลมสีน้ำเงินได้ การทดสอบหนึ่งภาพ
ยืนยันการเรียก API และผลเบื้องต้นเท่านั้น ไม่ใช่การประเมินความแม่นยำกับภาพจริง
หรือการรับประกันว่าจะไม่มีคำบรรยายผิด

## จุดที่แก้ระหว่างตรวจ

- แยก client Groq และการโหลด dotenv ออกจาก ROS เพื่อทดสอบได้โดยไม่ติดตั้ง ROS
- กำหนด prompt ให้บอกสิ่งที่เห็น ไม่ประเมินอันตรายหรือสั่งหลบ/เคลื่อนที่
- ทิ้งภาพที่รอเกินอายุและผลวิเคราะห์ที่เก่าเกินไป (ค่าเริ่มต้น 30 วินาที)
- เก็บ header ต้นฉบับ รหัส observation ไม่ซ้ำ และเวลาสร้างคำบรรยาย
- ไม่ส่ง message จากคำตอบว่าง รูปแบบผิด ถูกตัด หรือคำขอที่ล้มเหลว
- เคารพ Retry-After สำหรับข้อผิดพลาดชั่วคราว และหยุดเรียกซ้ำเมื่อคีย์/โมเดลผิด
- ไม่เขียน exception body ที่อาจมีคีย์หรือภาพลง log
- คืนกล้อง executor และ ROS node เมื่อเริ่มต้นล้มเหลวหรือปิดโปรแกรม
- แสดงคำเตือนเมื่ออ่านกล้องไม่ได้ โดยไม่แสดงถี่ทุก frame
- ตรวจค่า interval, อายุภาพ และชื่อโมเดลก่อนเริ่มเรียก API

## ขอบเขตชุดทดสอบ

ครอบคลุม dotenv จาก workspace/current directory/explicit path/source fallback,
ลำดับความสำคัญของ environment, คีย์ว่างหรือ placeholder, header ของภาพ,
การคงอัตราส่วนภาพ, JPEG encode ล้มเหลว, response JSON เสีย, คำตอบว่างและถูกตัด,
HTTP 400/401/403/404/413/422/429/500/502/503, network timeout/connection error,
Retry-After ทั้งจำนวนวินาทีและ HTTP date, การรอโดยไม่ส่งซ้ำ, ไม่เรียก cloud
มากกว่าหนึ่งคำขอพร้อมกัน, เลือกภาพล่าสุด, ทิ้งผลเก่า, webcam ใช้ไม่ได้,
startup/shutdown, background thread จริงที่ไม่บล็อก callback และการแปลง ROS image ผ่าน cv_bridge double

## สิ่งที่ยังต้องตรวจกับหุ่นและเครื่องเพื่อน

1. เชื่อมเครือข่ายให้ peer เข้าถึง IP ของ VM ได้ และตรวจ Discovery Server จริง
2. เปิด topic กล้องจริง หรือใช้ `use_webcam:=true` บนเครื่องที่มีกล้อง
3. ตรวจ `/vlm/scene` บนเครื่องเพื่อนว่าเป็น `ai_interfaces/msg/SceneObservation`
4. ตั้ง ROS_DOMAIN_ID เดียวกันและซิงก์เวลา
5. ตรวจคำบรรยายกับฉากจริงหลายแบบ รวมถึงคนเดิน แสงน้อย และกล้องหลุด

Host Python 3.9 มีคำเตือน urllib3/LibreSSL แต่คำขอ Groq จริงสำเร็จ
Jazzy บน Ubuntu ใช้ Python ของ ROS ซึ่งต้องทดสอบแยกกัน
เอกสารอ้างอิง API: https://console.groq.com/docs/model/qwen/qwen3.8-27b
