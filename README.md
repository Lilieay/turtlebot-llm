# TurtleBot3 LLM workspace

## เครือข่ายล่าสุดที่ใช้วันงาน: LAN (30 ตุลาคม 2026)

ฝั่ง Robot เปลี่ยนจาก Tailscale มาใช้ Discovery Server `172.16.15.12:11811`, domain 30 ให้ใช้ LAN profile ให้ตรงกันทุก process การ source ใน Terminal ใหม่ไม่เปลี่ยน environment ของ Backend/Intent/Subtitle ที่เปิดค้างไว้ ต้องหยุดชุดเดิมเมื่อไม่มีงานค้างแล้วเปิดใหม่

เมื่อให้ Backend ดูแล Intent/Subtitle อัตโนมัติ เปิดเพียง Backend ไม่เปิด node ซ้อน:

```bash
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-
unset TURTLEBOT_SETUP_SCRIPT TURTLEBOT_FASTDDS_PROFILE ROBOT_SUPER_CLIENT_XML
MANAGE_AGENT_NODES=true bash booth_web_controller/run_robot.sh 172.16.15.12
```

ค่าข้างต้นไม่เขียนทับ `.env` หาก IP หน้างานเปลี่ยนให้ใช้ IP ใหม่ สคริปต์ Tailscale ด้านล่างยังเก็บไว้เป็นทางเลือก แต่ใช้เมื่อฝั่ง Robot กลับมาเปิด Tailscale profile เดียวกันเท่านั้น เลือก Friendly ใหม่หลัง restart Subtitle

ตรวจแบบไม่ส่ง Goal จาก Terminal แยก:

```bash
cd ~/ros2_ws/turtlebot-llm
unset TURTLEBOT_FASTDDS_PROFILE ROBOT_SUPER_CLIENT_XML
export TURTLEBOT_ROBOT_IP=172.16.15.12
source ./setup_demo_auto_ip.sh robot
python3 tools/robot_vm_link_probe.py --samples 10 --timeout 5 --warmup-sec 2
```

ผล probe ผ่านไม่แทนการยืนยันหุ่นเดินจริง ต้องเห็น heartbeat ใหม่, timestamp อยู่ในขอบเขต และหุ่นพร้อมด้วย


การเชื่อมหุ่นจริงหน้างานปัจจุบันใช้ **LAN** ตามหัวข้อด้านล่าง คำสั่ง Tailscale ยังเก็บไว้สำหรับกรณีฝั่ง Robot เปิด profile นั้น

ระบบ ROS 2 Jazzy สำหรับแปลคำสั่งภาษาไทยเป็นปลายทาง A/B/C/D ส่ง Action ให้ TurtleBot3 และสร้าง subtitle จากสถานะ Robot กับคำบรรยายภาพ VLM ใช้ Ubuntu 24.04, Python 3.12 และ Bash


## อัปเดตหลังงาน 31 ตุลาคม 2026

เพิ่มการสอบถามผล Action ที่ไม่แน่นอนอัตโนมัติแบบจำกัดรอบ โดยใช้ terminal outcome ของ request เดิมเท่านั้น ไม่ส่ง Goal ซ้ำและไม่ปลดล็อกจาก READY อย่างเดียว เก็บกวาดคำขออ่านผลเมื่อ timeout, งานจบ หรือปิด node มี manual recovery เดิมเป็น fallback รายละเอียดอยู่ในหัวข้อกู้ผล Action ด้านล่าง

ตัวแก้นี้ช่วยกู้จากคำตอบที่หาย ไม่ได้แก้เครือข่ายหรือนาฬิกาของทุกเครื่อง และไม่ทำให้ Bridge ที่ยังไม่ได้เปิดกลายเป็นพร้อมใช้งาน หลังอัปเดตให้ build `agent_pkg` ก่อนเปิด Intent ใหม่ตามปกติ

## รุ่นปล่อยใช้งาน 30 ตุลาคม 2026

Friendly ตอบคำคุยโดยไม่ชวนเลือกจุดทุกครั้ง ข้อมูลจุด/บูธ/วิธีสั่งใช้ข้อความระบบ ส่วนสถานะนำทางใช้ catalog โดยตรง คง Intent, Action, metadata และ TTL เดิม หลังดึงโค้ดให้ build `agent_pkg` และ restart Subtitle แล้วเลือก Friendly ใหม่ใน Staff คำสั่ง Tailscale เดิมยังใช้ได้

ชุดทดสอบซอฟต์แวร์ผ่าน 500 ข้อ และทดลองคำถามกับโมเดลจริงแล้ว รอบนี้ไม่ได้ยืนยันการเดินกับหุ่นหรือแว่น VR จริง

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


## ชุดวันงาน: release-2026-10-28

ใช้ `main` หรือ tag `release-2026-10-28` ของทั้ง LLM, Backend และ Unity ดู [รายการเปลี่ยนแปลงและผลตรวจ](docs/releases/2026-10-28.md)
คำสั่งเปิดยังเป็นสาม Terminal เดิมด้านล่าง ไม่ต้องเพิ่ม VR node หรือใช้สคริปต์ตรวจชั่วคราวใน `/tmp`

1. ให้ฝั่งหุ่นเปิด VM, Discovery Server และ Robot Bridge ก่อน รวมถึงบริการหุ่นเมื่อจะทดสอบเดิน VM ออนไลน์เพียงอย่างเดียวไม่ยืนยันว่า ROS พร้อม
2. ตรวจ Tailscale ใน WSL แล้วเปิด Intent, Subtitle และ Backend อย่างละหนึ่งตัว
3. เปิดหน้า Staff ยืนยัน PIN เลือก **Friendly** และรออ่านกลับสำเร็จ หากต้องการบุคลิกคุยแบบที่ทดสอบล่าสุด โหมดกลับเป็น Standard ทุกครั้งที่ restart Subtitle
4. ให้ VR ต่อ `ws://<Backend-IP>:8000/ws/vr/subtitle` ช่องนี้เปิดพร้อม Backend ใช้ IP/port ที่แว่นเข้าถึงได้เอง ตาม [คู่มือ VR](https://github.com/charkpongpaksa/Open-House-Project/blob/main/VR-SUBTITLE-INTEGRATION.md)
5. ตรวจคำทักทายและซับกับสถานะจริงก่อนเริ่มรับผู้เข้าชม หาก VM หลุดแล้วกลับมาแต่ node เดิมไม่เชื่อม ให้ตรวจและเปิด process เดิมใหม่เมื่อไม่มีงานนำทางค้าง อย่าเปิดซ้อนหรือส่ง Goal ที่ยังไม่ทราบผลซ้ำ

Build ใหม่หลังอัปเดตโค้ดตามหัวข้อด้านล่าง ไม่ต้อง build ทุกครั้งที่เปิดวันงาน และไม่ต้อง rebuild ฝั่งหุ่นสำหรับ release นี้ เพราะ ROS interfaces ไม่เปลี่ยน

## รันผ่าน Tailscale กับ Robot จริง (วิธีใช้งานปัจจุบัน)

ใช้ Tailscale ภายใน Ubuntu WSL ที่รัน ROS และปิด Tailscale ฝั่ง Windows ตามข้อจำกัดของ WSL VM ต้องอนุญาตให้เครื่อง LLM ติดต่อได้ทั้ง discovery และ DDS data ผ่าน Tailscale

ก่อนเปลี่ยนจาก LAN ครั้งแรก รอให้ไม่มี Goal ค้างแล้วหยุด intent, subtitle และ Backend เดิม สคริปต์ไม่หยุด node ให้ และไม่ติดตั้ง Tailscale หรือเปลี่ยน firewall ให้

ก่อนเปิดชุดจริง ตรวจ `tailscale status` และ `tailscale ping 100.127.193.83` ใน WSL ให้ VM ติดต่อได้ ใช้ Tailscale ภายใน WSL และ disconnect ฝั่ง Windows ตามการตั้งค่าชุดนี้ อย่าเปิด node ซ้อนกับชุดเดิม และไม่เปิด mock Robot บน domain ของหุ่นจริง

### Google fallback เมื่อ Groq เต็มโควตา (เลือกเปิด)

ชุดนี้มี Google สำรองให้ intent/subtitle เฉพาะ Groq HTTP 429 ปิดเป็นค่าเริ่มต้น เปิดโดยเพิ่ม `GOOGLE_API_KEY` และ `GOOGLE_FALLBACK_ENABLED=true` ใน `.env` แล้วเปิดสอง node ใหม่ ใช้ `gemini-3.5-flash-lite` ตามค่าตั้งต้นในโค้ด โดย Groq สองบัญชียังแยกกันตามเดิม

ดู [รายการ env ทั้งหมด วิธีทดสอบ Google และปิด fallback](docs/google_fallback.md) ก่อนเปิดใช้งาน API key และสิทธิ์โมเดลของ Google ต้องพร้อม ไม่ต้องแก้สคริปต์รันหรือฝั่งหุ่น

### Build หลังแก้ subtitle (เครื่องที่ติดตั้งไว้แล้ว)

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source install-colcon/setup.bash
source .venv/bin/activate
colcon --log-base log-colcon build --build-base build-colcon \
  --install-base install-colcon --packages-select agent_pkg
```

ใช้ `.env` เดิม โดย intent ใช้ `GROQ_API_KEY` และ subtitle ใช้ `GROQ_SUBTITLE_API_KEY` แยกกัน ไม่ต้อง rebuild ฝั่งหุ่น เพราะ interfaces ไม่เปลี่ยน หลัง build เปิด subtitle ใหม่เพื่อโหลดโค้ดล่าสุด เครื่องใหม่ให้ติดตั้งและ build interfaces ตามหัวข้อติดตั้งด้านล่างก่อน

### ข้อมูลตรวจการส่ง Action สำหรับ Staff

Intent ส่ง `ai_interfaces/msg/IntentDispatch` บน `/guide/intent_dispatch` หลังเรียกส่ง Action หน้า Staff ของ Backend รุ่นที่รองรับจะแสดงว่าส่งแล้วหรือยังยืนยันไม่ได้ โดยไม่ต้องรอหุ่นเดิน ดู contract ใน [ai_interfaces](src/ai_interfaces/README.md#intentdispatchmsg)

หลังอัปเดตส่วนนี้ ให้ build `ai_interfaces` และ `agent_pkg` หนึ่งครั้งบนเครื่อง Backend/LLM:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source .venv/bin/activate
colcon --log-base log-colcon build --build-base build-colcon \
  --install-base install-colcon --packages-select ai_interfaces agent_pkg
```

เปิด Intent และ Backend ใหม่ด้วยคำสั่งเดิม Action และ message เดิมของ Robot กับ VR ไม่เปลี่ยน

### Terminal 1: Intent

```bash
cd ~/ros2_ws/turtlebot-llm
bash ./run_tailscale.sh intent
```

### Terminal 2: Subtitle

```bash
cd ~/ros2_ws/turtlebot-llm
bash ./run_tailscale.sh subtitle
```

### Terminal 3: Backend

```bash
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-
bash booth_web_controller/run_tailscale.sh
```

ทั้งสามสคริปต์ใช้ Discovery Server `100.127.193.83:11811`, domain 30 และไฟล์ `~/.config/tb3/ros_profile.xml` เดียวกัน สคริปต์ตรวจ Tailscale IP ของ WSL ที่ assign อยู่จริงและใช้ UDP เฉพาะ IP นี้ พร้อม datagram 1200 bytes Intent launcher ใช้ `clock_skew_sec=0.6` ชั่วคราว เปลี่ยนได้ด้วย `TURTLEBOT_CLOCK_SKEW_SEC=0.15 bash ./run_tailscale.sh intent` ค่าเริ่มต้นของ node เมื่อเปิดตรงยังเป็น 0.15

Subtitle ยอมรับ timestamp สถานะหุ่นที่นำหน้าเครื่องนี้ไม่เกิน 0.6 วินาทีผ่าน parameter `subtitle_navigation_clock_skew_sec` ตอนเริ่ม node เพื่อรองรับความคลาดเคลื่อนที่พบจริง โดยยังตรวจลำดับต้นทางและไม่ยืด TTL ของซับ

ถ้า Discovery VM เปลี่ยน Tailscale IP ให้ส่ง IP ใหม่เป็น argument สุดท้ายของทั้งสามคำสั่ง หรือ export `TURTLEBOT_TAILSCALE_SERVER_IP` ค่าเดียวกันทุก terminal อย่าใช้ IP ของ Windows แทน VM

### เลือกโหมด subtitle โดยไม่แก้สคริปต์

สคริปต์เดิมเริ่มที่ `standard` หากต้องการให้ตอบคำคุยทั่วไปอย่างเป็นมิตร เปิด Terminal เพิ่มแล้วสลับเป็น `friendly`:

```bash
cd ~/ros2_ws/turtlebot-llm
source ./setup_tailscale_ros.sh
ros2 param set /subtitle_node subtitle_mode friendly
ros2 param get /subtitle_node subtitle_mode --no-daemon --spin-time 3
```

กลับโหมดเดิมด้วย `ros2 param set /subtitle_node subtitle_mode standard` ค่านี้ไม่เก็บข้ามการ restart node จึงสลับใหม่หลังเปิด subtitle แต่ละครั้ง ไม่ต้องแก้ `.env` หรือสคริปต์รัน

ใน `friendly` คำคุย/คำถามรอ Groq ก่อน และใช้ fallback เมื่อ API ล้มเหลวหรือคำตอบไม่ผ่านกฎ ส่วนสถานะเดิน/ถึงแล้วและข้อผิดพลาดแสดงทันที การแต่งข้อความไม่เปลี่ยนผล intent หรือส่ง Goal เพิ่ม

Friendly ตอบคำถามหรือรับคำพูดของผู้ใช้โดยตรง ไม่ลงท้ายด้วยคำชวนเลือก A–D ทุกครั้ง จะถามจุดหมายเมื่อผู้ใช้ต้องการนำทางแต่ยังไม่ชัดเจนเท่านั้น คำถามว่ามีจุดอะไรหรือไปได้ที่ไหนเป็นการขอข้อมูล ให้ตอบรายการ A–D แบบสั้น ไม่ใช่ถามกลับให้เลือกจุด และไม่ถือเป็นการยืนยันเริ่มเดิน คำถามพื้นฐานเรื่องจุด/ข้อมูลบูธ/วิธีสั่งใช้ข้อความจากระบบโดยไม่เรียกโมเดล ส่วน Friendly ใช้ข้อความนำทางจาก catalog โดยตรงตลอดช่วงเดินทางและถึงจุด ไม่ให้ AI แต่งทับชื่อโซนหรือแทรกบทสนทนา ไม่ส่งประวัติสนทนาหลายรอบเข้าโมเดลในรุ่นนี้ และไม่เปลี่ยนพฤติกรรม Standard หรือสัญญา ROS
หากกลับไปใช้ข้อความสำรอง log ของ Subtitle จะระบุ request ID และสาเหตุ `empty_response`, `validation_rejected` หรือ `provider_error` โดยไม่พิมพ์คำตอบดิบหรือ API key

ข้อความ fallback มาจาก catalog ของ Subtitle แทนการคัดคำอธิบายจาก Intent ตรง ๆ และกรองคำตัวอย่างอย่าง “คำถามภาษาไทย”/“คำอธิบายภาษาไทย” จากผล AI โหมด friendly ใช้ข้อความขอให้ถามใหม่เมื่อสร้างคำตอบไม่ได้ ส่วนผล Intent เดิมยังใช้วินิจฉัยได้ตามปกติ

เปิด <http://localhost:8000> หรือ <http://localhost:8000/staff> แล้วขอสิทธิ์ควบคุมก่อนส่งคำสั่ง บนมือถือใช้ HTTPS URL เดิมที่ส่งต่อ `/ws/status` ได้

เว็บเก็บข้อความซับล่าสุดไว้จนมีข้อความใหม่มาแทน แม้ ROS ส่ง clear หลัง TTL หมด การค้างข้อความเป็นพฤติกรรมการแสดงผล ไม่ใช่การยืนยันว่าสถานะ Robot ยังสด และไม่เก็บข้อความข้ามการรีเฟรชหน้า หลังอัปเดต `app.js` ให้กด Ctrl+Shift+R

### เตรียม Tailscale ก่อนเปิดระบบ

ใช้ Tailscale ภายใน Ubuntu WSL และ Disconnect ตัวบน Windows ฝั่ง VM และ Pi ที่รับส่ง DDS ต้องออนไลน์ผ่าน Tailscale และอนุญาตการติดต่อกับเครื่อง LLM ด้วย

ตรวจสถานะจาก Ubuntu WSL ก่อนเปิด ROS:

```bash
tailscale status
tailscale ip -4
ip -4 addr show tailscale0
```

ต้องเห็น Tailscale IP ของ WSL บน `tailscale0` และเห็น VM `100.127.193.83` อยู่ในรายการ หาก Tailscale ยังไม่ได้เชื่อมต่อ:

```bash
sudo tailscale up
```

หากคำสั่งแจ้งว่าติดต่อ Tailscale daemon ไม่ได้ ให้เริ่ม service แล้วเชื่อมต่ออีกครั้ง:

```bash
sudo systemctl start tailscaled
sudo tailscale up
```

หากต้องการให้ daemon เริ่มอัตโนมัติเมื่อ Ubuntu WSL เริ่มทำงาน ให้ตั้งครั้งเดียว:

```bash
sudo systemctl enable tailscaled
```

หากมีลิงก์ login ให้เปิดและยืนยันด้วยบัญชีที่ได้รับอนุญาตเข้าถึง VM ไม่ต้อง login ใหม่ทุกครั้ง ตรวจเส้นทางไป VM ก่อนรันระบบได้ด้วย:

```bash
tailscale ping 100.127.193.83
```

การ ping สำเร็จยืนยันเส้นทาง Tailscale เท่านั้น ยังต้องตรวจ ROS ด้วย probe หรือ echo ตามคำสั่งด้านล่าง

### หลังเปลี่ยน Wi-Fi หรือ hotspot

ใช้คำสั่ง `run_tailscale.sh` เดิมได้โดยไม่ต้องเปลี่ยน IP Wi-Fi ใน config ตราบใดที่ Tailscale IP ของ VM ยังเดิมและทุกเครื่องติดต่อกันได้ ตรวจ `tailscale status` และ `tailscale ping 100.127.193.83` ก่อน หาก ROS ไม่กลับมาเชื่อมเอง ให้ยืนยันว่าไม่มี Goal ค้างและหุ่นอยู่ในสถานะที่เหมาะสมก่อนหยุดชุดเดิม แล้วเปิด intent, subtitle และ Backend ใหม่ด้วยคำสั่ง Tailscale ด้านบน อย่าเปิด node ซ้อนหรือ source สคริปต์ LAN ทับ

### Terminal 4: ตรวจการเชื่อมต่อ

```bash
cd ~/ros2_ws/turtlebot-llm
source ./setup_tailscale_ros.sh
python3 tools/tailscale/robot_vm_link_probe.py \
  --samples 10 --timeout 5 --warmup-sec 2 \
  --output /tmp/llm_vm_tailscale_link.json
ros2 param get /intent_node clock_skew_sec --no-daemon --spin-time 10
```

ห้าม source `setup_demo_auto_ip.sh` ทับหลัง setup Tailscale และห้ามใช้ `run_robot.sh` สำหรับชุด Tailscale เพราะเป็นสคริปต์ LAN เมื่อต้องการกลับ LAN ให้หยุดชุด Tailscale เมื่อไม่มี Goal ค้าง แล้วเปิด terminal ใหม่ด้วยคำสั่ง LAN เดิม

สคริปต์สร้าง `~/.config/tb3/network.json` กับ `ros_profile.xml` และสำรองไฟล์ก่อนเปลี่ยนด้วย suffix `.before-network-*` หาก IP/profile เปลี่ยนขณะ node ยังรัน สคริปต์ปฏิเสธการเปลี่ยนและให้หยุดชุดเดิมก่อน การเปลี่ยน Wi-Fi มักไม่เปลี่ยน Tailscale IP แต่ไม่ได้รับประกันว่า ROS session จะไม่หลุด

### Terminal สำหรับ echo ข้อมูล ROS ผ่าน Tailscale

เปิดแต่ละคำสั่งใน terminal แยกกัน ทุก terminal ต้องโหลด Tailscale setup ก่อน ไม่ source `setup_demo_auto_ip.sh` ทับ หากใช้ VM IP ที่ต่างจากค่าเริ่มต้น ให้ระบุ IP เดียวกับชุดที่รันอยู่หลัง `setup_tailscale_ros.sh`

#### ดูคำขอจาก Frontend

```bash
cd ~/ros2_ws/turtlebot-llm
source ./setup_tailscale_ros.sh
ros2 topic echo /guide/user_request ai_interfaces/msg/UserRequest --no-daemon
```

#### ดูผลตีความ intent

```bash
cd ~/ros2_ws/turtlebot-llm
source ./setup_tailscale_ros.sh
ros2 topic echo /guide/intent_result ai_interfaces/msg/IntentResult --no-daemon
```

#### ดูสถานะ Robot

```bash
cd ~/ros2_ws/turtlebot-llm
source ./setup_tailscale_ros.sh
ros2 topic echo /robot/navigation_state ai_interfaces/msg/NavigationState \
  --no-daemon --qos-reliability reliable --qos-durability volatile
```

ใช้ volatile เพื่อรับสถานะใหม่และรองรับ publisher ทั้ง volatile และ transient-local หากยืนยันแล้วว่า Robot publisher เป็น transient-local และต้องการรับสถานะที่เก็บไว้ทันที ให้เปลี่ยนเป็น `--qos-durability transient_local`

#### ดู Subtitle

```bash
cd ~/ros2_ws/turtlebot-llm
source ./setup_tailscale_ros.sh
ros2 topic echo /vr/subtitle ai_interfaces/msg/Subtitle --no-daemon
```

คำสั่งเหล่านี้อ่านข้อมูลและไม่ส่ง Goal ใช้ `request_id` จับคู่คำขอ ผล intent และสถานะ Robot ผล `NAVIGATE` ยืนยันการตีความเท่านั้น ต้องดู NavigationState และ Action terminal result ใน log intent ร่วมกันเพื่อยืนยันผลการนำทาง

## สถาปัตยกรรม

```mermaid
flowchart LR
    Web[หน้าเว็บ] -->|ข้อความหรือเสียง| Backend[Backend: session และ STT]
    Backend -->|/guide/user_request| Intent[intent_node + Groq]
    Intent -->|/guide/intent_result| Backend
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

| ส่วน | หน้าที่ |
| --- | --- |
| Backend ในอีก repo | รับข้อความและเสียง จัดการ session เรียก STT แสดงผล และส่ง Staff/Auto-return Action |
| `src/agent_pkg` | แปล intent ตรวจ readiness ส่งและติดตาม Action เลือกข้อความ subtitle |
| `src/ai_interfaces` | นิยาม messages และ `GuideToDestination` Action ที่ทุกเครื่องใช้ร่วมกัน |
| `src/vlm_pkg` | เลือกภาพจากกล้อง เรียกโมเดลภาพ และส่ง SceneObservation |
| Robot Bridge / Nav2 | แปลง destination ID เป็นพิกัด ควบคุมการเดิน และรายงานสถานะจริง |

ภายใน `agent_pkg` แบ่งหน้าที่ดังนี้:

- `intent_node.py` เชื่อม ROS กับ `intent_logic/controller.py` ซึ่งจัดการคำขอและผล Action
- `intent_logic/policy.py` ตรวจ timestamp, freshness และ readiness ก่อนส่ง goal
- `catalog/destinations.py` รวมชื่อปลายทาง คำเรียกแทน และ Robot ID ส่วน `groq/` สร้าง prompt และเรียกโมเดล
- `subtitle_logic/` เลือกข้อความ กำหนด TTL และกันข้อความซ้ำ ส่วน `subtitle_node.py` แปลงและ publish ROS messages
- `testing/` มี mock Robot กับตัวส่งข้อความทดลอง ส่วน `test/` เก็บชุดทดสอบ

### กติกา intent และ Robot

ปลายทาง Robot ใช้ `A`, `B`, `C`, `D` คำว่า "กลับจุดเริ่มต้น" หรือ "กลับ start" จากผู้ใช้ตีความเป็น D ส่วน Staff/Auto-return ต้องตั้ง `START_BOOTH_ID=D` ใน Backend เช่นกัน พิกัดและทิศหันของแต่ละจุดอยู่ฝั่ง Robot

ลำดับหลักคือ `READY` → `NAVIGATING` → `ARRIVED` การกลับ D ใช้ลำดับเดียวกัน ไม่ต้องรอ HOME ระหว่างจุด หลัง Action เดิมจบ intent ต้องได้รับสถานะที่มี source timestamp ใหม่กว่าเวลาปล่อยงานเดิม พร้อม `ready_for_goal=true` และ `error_code=0` ก่อนส่งงานถัดไป ค่า freshness เริ่มต้น 2 วินาที

`/guide/intent_result` รายงานการตีความ ผล NAVIGATE ยังไม่ยืนยันว่า Robot รับ goal หรือเคลื่อนที่ ต้องดู Action result และ NavigationState ร่วมกัน หากผล Action ยังไม่แน่นอน controller จะไม่ส่งงานซ้ำเอง

Action Goal มี `request_id`, `destination_id`, `valid_until` ทุกคำขอใช้ request ID ใหม่และ deadline ที่ยังไม่หมดอายุ นาฬิกาของเครื่อง LLM และ Robot ต้องตรงกัน

### พฤติกรรม subtitle

แยกบัญชี Groq ได้ใน `.env` ของ repo LLM โดยไม่เปลี่ยนสคริปต์:

```dotenv
GROQ_API_KEY=คีย์บัญชีสำหรับ_intent
GROQ_SUBTITLE_API_KEY=คีย์อีกบัญชีสำหรับ_subtitle
```

แยกบัญชี Groq เด็ดขาด: intent ใช้ `GROQ_API_KEY` ส่วน subtitle ใช้ `GROQ_SUBTITLE_API_KEY` ไม่ย้อนใช้บัญชี Groq ของ intent ถ้าคีย์ subtitle ว่าง/ไม่ได้ตั้ง จะไม่เรียก subtitle API ใด ๆ ถ้าเปิด Google fallback สามารถสำรองด้วย Google เฉพาะ Groq HTTP 429 ตาม [คู่มือ fallback](docs/google_fallback.md) มิฉะนั้นใช้ข้อความสำรอง หลังแก้ `.env` ให้เปิด node ใหม่ ไม่ commit คีย์จริง


แสดงข้อความเดียวตามลำดับ fault, ข้อความปฏิเสธคำขอ, navigation event และ scene จาก VLM แจ้งเริ่มเดินและถึงจุดหมายครั้งเดียวต่อเหตุการณ์ Heartbeat ไม่ทำให้พูดซ้ำหรือยืด deadline เหตุการณ์เริ่มเดิน/ถึงแล้ว/ยกเลิกที่ใหม่กว่าจะแทนข้อความคุย CLARIFY/UNSUPPORTED เก่าในทันที ไม่รอข้อความคุยหมดอายุ ส่วนคำคุยใหม่ระหว่างทางยังตอบได้ตามปกติ

Scene รอข้อความสำคัญกว่า เก็บเฉพาะภาพล่าสุด และกรองข้อความซ้ำหลัง normalize whitespace อายุภาพอ้างอิงเวลาถ่าย ไม่ใช่เวลาที่ API ตอบ Backend ส่งค่าว่างเมื่อถึง `stamp + ttl` แต่เว็บค้างข้อความล่าสุดไว้ ส่วน VR ขึ้นกับการจัดการ TTL ของตัวรับ ส่วน message ว่างกับ TTL ศูนย์ใช้ clear ซับ

Subtitle ใช้ตัวเรียก Groq แยกจาก intent โดยใช้เฉพาะ `GROQ_SUBTITLE_API_KEY` เพื่อแยกโควตาจาก intent โมเดล `openai/gpt-oss-20b`, reasoning `low`, completion budget 1,024 tokens (รวม reasoning), timeout 2 วินาทีและไม่ retry คำตอบที่สร้างจำกัดหนึ่งประโยค/หนึ่งบรรทัด ไม่เกิน 80 ตัวอักษร; หน้าจอแคบยังอาจตัดบรรทัดได้ ตัวตนคือ TurtleBot3 รุ่น Burger ยังไม่มีชื่อเล่น ใช้ worker เดียวและ pending ล่าสุดหนึ่งงาน ผลที่เก่ากว่าสถานะปัจจุบันถูกทิ้ง

เดโมนี้ใช้ปลายทาง A/B/C/D ไม่มีภาพกล้องหรือ VLM จึงไม่อ้างว่าเห็นสิ่งกีดขวางหรือกำลังเปลี่ยนเส้นทาง ความสามารถ VLM ในเอกสารเป็นตัวเลือกสำหรับอนาคต

รายละเอียดอยู่ใน [agent_pkg](src/agent_pkg/README.md), [ai_interfaces](src/ai_interfaces/README.md) และ [VLM](src/vlm_pkg/README.md)

## ติดตั้งและ build

### 1. เตรียม ROS และ clone

ติดตั้ง [ROS 2 Jazzy บน Ubuntu](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html) ก่อน แล้วรัน:

```bash
sudo apt update
sudo apt install -y git build-essential python3-dev python3-venv python3-pip \
	ros-dev-tools ros-jazzy-rmw-fastrtps-cpp
mkdir -p ~/ros2_ws
cd ~/ros2_ws
git clone --branch feat/llm-subtitle-dialogue https://github.com/Lilieay/turtlebot-llm.git
git clone --branch feat/persistent-subtitle-display https://github.com/sirkrid10/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-.git
```

ข้าม clone สำหรับ repo ที่มีอยู่แล้ว วางทั้งสอง repo ไว้ข้างกันตามตัวอย่าง

### 2. ติดตั้ง dependencies ฝั่ง LLM

รัน `sudo rosdep init` เฉพาะเครื่องที่ยังไม่เคยตั้งค่า rosdep จากนั้นรัน:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
rosdep update
rosdep install --from-paths src/ai_interfaces src/agent_pkg \
	--ignore-src --rosdistro jazzy -y
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install groq 'anyio<4' python-dotenv pytest
cp -n .env.example .env
nano .env
```

ตั้ง `GROQ_API_KEY` ใน `.env` ของ workspace การแปล intent เรียก Groq จริง ส่วน dependencies กล้องและ VLM ดู [คู่มือ VLM](src/vlm_pkg/README.md)

### 3. Build ลง install-colcon

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source .venv/bin/activate
colcon --log-base log-colcon build --build-base build-colcon \
	--install-base install-colcon --packages-select ai_interfaces agent_pkg \
	--cmake-args -DAMENT_CMAKE_SYMLINK_INSTALL=OFF
```

Setup ใช้ `install-colcon` ต้อง build ซ้ำเมื่อแก้ Python source หรือ interface และเปิด node ใหม่เพื่อโหลดโค้ดใหม่ Build เดิมใช้ copy จึงไม่เพิ่ม `--symlink-install` หากเปลี่ยน interface ให้ rebuild เครื่องที่ใช้ชนิดข้อความนั้นด้วย

### 4. เตรียม Backend

```bash
python3 -m venv --system-site-packages ~/booth_web_venv
source ~/booth_web_venv/bin/activate
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-/booth_web_controller
python -m pip install -r requirements.txt
cp -n .env.example .env
nano .env
```

ตั้ง API key ของ Backend, Staff PIN และ `START_BOOTH_ID=D` ใน `.env` ของ Backend แยกจาก `.env` ฝั่ง LLM ไม่ commit API key

## เลือก ROS profile

| Profile | Domain | Discovery | ใช้กับ |
| --- | --- | --- | --- |
| Tailscale (`setup_tailscale_ros.sh`) | 30 | SUPER_CLIENT ผ่าน Tailscale IP | Robot จริงที่ใช้ Tailscale |
| LAN (`setup_demo_auto_ip.sh robot`) | 30 | SUBNET, Fast DDS SUPER_CLIENT, Discovery Server `IP:11811` | Robot จริงหลายเครื่อง |
| `local` | 83 | LOCALHOST, UDPv4 | mock Robot บนเครื่องเดียวกัน |

ทุก process ที่ต้องสื่อสารกันต้องใช้ profile, Discovery Server และ interface version เดียวกัน Source ใน terminal หนึ่งไม่เปลี่ยน process หรือ terminal อื่น

`setup_demo_auto_ip.sh` โหลด ROS Jazzy, `install-colcon` และ `.venv` พร้อมเปลี่ยน directory กลับ repo LLM หากไม่ใส่ profile จะใช้ local จึงต้องระบุ `robot` เมื่อเชื่อมหุ่นจริง

## ทางเลือก: รัน Robot ผ่าน LAN แยกแต่ละ terminal

ให้ฝั่ง Robot เปิด Discovery Server, Robot Bridge และ Nav2 พร้อม map จุด A/B/C/D ก่อน คำสั่งเปิดบริการเหล่านี้อยู่ในโปรเจกต์ Robot ไม่เปิด `mock_robot` ซ้อนใน domain ของหุ่นจริง

ตัวอย่างใช้ IP `10.202.238.194` ให้เปลี่ยนเป็น IP ปัจจุบันของ Robot VM ในทุก terminal

### Terminal 1: intent

```bash
export TURTLEBOT_ROBOT_IP=10.202.238.194
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
ros2 run agent_pkg intent_node
```

### Terminal 2: subtitle

```bash
export TURTLEBOT_ROBOT_IP=10.202.238.194
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
ros2 run agent_pkg subtitle_node
```

### Terminal 3: Backend และหน้าเว็บ

```bash
export TURTLEBOT_ROBOT_IP=10.202.238.194
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-/booth_web_controller
ROS_PROFILE=robot USE_MOCK_ROS2=false HOST=0.0.0.0 PORT=8000 bash ./run_booth.sh
```

เปิด <http://localhost:8000> สำหรับผู้ใช้ หรือ <http://localhost:8000/staff> สำหรับเจ้าหน้าที่ บนมือถือใช้ HTTPS URL ที่ส่งต่อ WebSocket `/ws/status` ด้วยเพื่อให้ใช้ไมค์ได้ กดขอสิทธิ์ควบคุมก่อนพูดหรือพิมพ์ "ไปจุด B"

### Terminal 4: ดูคำขอจากเว็บ

```bash
export TURTLEBOT_ROBOT_IP=10.202.238.194
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
ros2 topic echo /guide/user_request ai_interfaces/msg/UserRequest \
	--no-daemon --qos-reliability reliable
```

### Terminal 5: ดูสถานะ Robot

```bash
export TURTLEBOT_ROBOT_IP=10.202.238.194
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
ros2 topic echo /robot/navigation_state ai_interfaces/msg/NavigationState \
	--no-daemon --qos-reliability reliable --qos-durability transient_local
```

ตรวจว่า `stamp` อัปเดตต่อเนื่อง การรับสถานะค้างจาก TRANSIENT_LOCAL เพียงครั้งเดียวไม่ยืนยันว่า heartbeat ยังทำงาน

ถ้า Backend ได้ `READY` ใหม่ แต่ Intent ตอบ `robot_state_unknown` ให้ดู log
`source_age_sec` และ `receive_age_sec` ของ Intent ด้วย เพราะเป็นคนละ subscription กัน
Intent จะสร้าง reader ของ `/robot/navigation_state` ใหม่เมื่อไม่มีข้อความเข้า 5 วินาที
และเว้นการลองใหม่อย่างน้อย 10 วินาที โดยไม่รีสตาร์ท process หรือทิ้ง Action ที่ติดตามอยู่
ระหว่างขาดข้อมูลยังไม่ส่ง Goal จนกว่าจะรับสถานะที่มี source timestamp สดจริง
log `Navigation subscription receiving again` ยืนยันเพียงว่าข้อมูลกลับเข้า reader แล้ว
ส่วน `First fresh Robot state` ยืนยันการรับสถานะสดครั้งแรกของ controller
หากข้อมูลเข้าต่อเนื่องแต่ timestamp ล้ำหน้า ให้ซิงก์เวลาทั้ง Windows/WSL และฝั่งหุ่นก่อน
อย่าเพิ่ม freshness หรือ clock skew เพื่อข้ามการตรวจสถานะ

### หน้าเว็บขึ้น READY แต่สั่งไม่ได้

เปิดหน้า Staff แล้วดูทั้งสถานะ Robot และ log ของ Intent เพราะ Backend กับ Intent รับ heartbeat คนละ subscription

| อาการ | วิธีตรวจและแก้ |
| --- | --- |
| `robot_state_unknown` และอายุข้อมูลสูง | รอ reader เชื่อมกลับประมาณ 10–20 วินาที ดู log `Navigation subscription receiving again` แล้วลองใหม่เมื่อสถานะสด |
| Backend รับข้อมูลสด แต่ Intent ยังไม่ได้ข้อมูล | หากยังไม่ฟื้น ให้ตรวจว่าหุ่นหยุดและไม่มีงานนำทางค้าง แล้วกด Restart Intent ใน Staff การรีสตาร์ทระหว่างนำทางทำให้สูญเสียการติดตาม Action เดิม |
| Backend และ Intent ไม่มี heartbeat ใหม่ทั้งคู่ | ตรวจ process `robot_bridge`, หุ่น, VM, Tailscale และ ROS discovery |
| `robot_busy` | รอ Action เดิมจบและได้รับ heartbeat พร้อมรับงานใหม่ก่อนสั่งต่อ |
| timestamp ของหุ่นล้ำหน้าเวลารับเกิน `clock_skew_sec` | เทียบเวลากับ NTP แล้วซิงก์เครื่องที่คลาดเคลื่อน รวมถึง Windows host เมื่อใช้ WSL |

หาก Windows คลาดเคลื่อน ให้เปิด PowerShell แบบ Administrator แล้วรัน:

```powershell
w32tm /resync /rediscover
w32tm /query /status
```

จากนั้นตรวจใน WSL ด้วย `timedatectl status` และตรวจ timestamp ที่รับจากหุ่นอีกครั้ง
หากเปิด NTP ใน WSL อยู่ ใช้ `timedatectl timesync-status` ดูค่า offset ด้วย
อย่าตัดสินจาก `System clock synchronized: yes` หรือข้อความ READY บนเว็บเพียงอย่างเดียว
หาก resync ไม่สำเร็จ ให้แก้การเข้าถึง time server ก่อนเพิ่มค่า tolerance

รอบตรวจ 29 ตุลาคม 2026 พบทั้งเวลาเครื่องคลาดเคลื่อนประมาณ 1.1 วินาทีและ reader ของ Intent ค้าง
การสร้าง reader ใหม่ช่วยกู้การรับข้อมูลกลับมา แต่ยังไม่ได้ยืนยันสาเหตุลึกของ ROS/DDS ที่ทำให้ reader เดิมหยุดรับ
หลังแก้ ยืนยัน A และ B จบสำเร็จ และส่งคำสั่ง D ต่อได้ใน Intent process เดิม

### Terminal 6: ดูผล intent

```bash
export TURTLEBOT_ROBOT_IP=10.202.238.194
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
ros2 topic echo /guide/intent_result ai_interfaces/msg/IntentResult --no-daemon
```

### Terminal 7: ดู subtitle

```bash
export TURTLEBOT_ROBOT_IP=10.202.238.194
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
ros2 topic echo /vr/subtitle ai_interfaces/msg/Subtitle --no-daemon
```

### Terminal 8: VLM จากกล้อง Robot เมื่อใช้งาน

```bash
export TURTLEBOT_ROBOT_IP=10.202.238.194
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
ros2 run vlm_pkg vlm_node --ros-args \
	-p use_webcam:=false -p image_topic:=/camera/image_raw -p interval_sec:=30.0
```

ติดตั้ง dependencies และ build `vlm_pkg` ตามคู่มือก่อน เปลี่ยน image topic ให้ตรงกับกล้อง Robot การนำทางและ subtitle จาก Robot ทำงานได้โดยไม่เปิด VLM

### เปิด intent กับ subtitle ด้วยสคริปต์เดียว

ใช้แทน Terminal 1 และ 2:

```bash
bash ~/ros2_ws/turtlebot-llm/run_robot.sh 10.202.238.194
```

สคริปต์เลือก robot profile ให้ทั้งสอง node หาก node ใดจบจะหยุดอีก node กด Ctrl+C เพื่อหยุดทั้งคู่ ส่วน Backend เปิดแยกตาม Terminal 3

หากมี `booth_web_controller/run_robot.sh` ใน Backend รุ่นที่ติดตั้ง สามารถใช้แทนชุดคำสั่ง Terminal 3:

```bash
bash ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-/booth_web_controller/run_robot.sh 10.202.238.194
```

## ทดสอบอัตโนมัติ

ตรวจ subtitle ใน profile local ด้วยโมเดลจำลอง ไม่เรียก Groq จริง (ต้อง source ROS เพื่อให้ชุด ROS integration ไม่ถูกข้าม):

```bash
TURTLEBOT_START_ROS_DAEMON=0 source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
export PYTHONPATH="$PWD/src/agent_pkg${PYTHONPATH:+:$PYTHONPATH}"
export ROS_LOG_DIR=/tmp/turtlebot-tests
python -m pytest src/agent_pkg/test/test_subtitle_composer.py \
  src/agent_pkg/test/test_subtitle_dialogue.py \
  src/agent_pkg/test/test_subtitle_boundary.py \
  src/agent_pkg/test/test_subtitle_node.py -q
```

หาก environment ไม่อนุญาต UDP socket ให้ทดสอบเฉพาะ logic โดยแยก ROS integration ที่ต้องใช้เครือข่ายออก ผลทดสอบอัตโนมัติไม่ยืนยันการเดินของหุ่นจริง

## ปัญหาที่พบและคำสั่งแก้ไข

### หน้าเว็บส่งคำขอแล้ว intent ไม่รับ

หาก Backend publish ได้แต่ `Subscription count: 0` ตรวจ domain และ discovery ใน terminal ของทั้งสองฝั่ง:

```bash
printenv ROS_DOMAIN_ID RMW_IMPLEMENTATION ROS_AUTOMATIC_DISCOVERY_RANGE \
	ROS_DISCOVERY_SERVER FASTRTPS_DEFAULT_PROFILES_FILE
ros2 topic info /guide/user_request --verbose --no-daemon
```

เคยพบ intent ใช้ domain 30/SUBNET แต่ Backend ใช้ domain 83/LOCALHOST ให้หยุด process เดิม แล้วเปิดใหม่ด้วยคำสั่งใน Terminal 1–3 ของชุด Robot จริง Graph ต้องเห็น subscriber `intent_node` ส่งคำขอใหม่หลัง discovery พร้อม เพราะ UserRequest ใช้ VOLATILE ไม่ส่งย้อนหลังให้ node ที่เพิ่งเปิด

### แก้ source แล้วตัวรันยังใช้ catalog หรือ policy เก่า

Build ลง install-colcon ใหม่ตามหัวข้อ build แล้วตรวจ import:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source install-colcon/setup.bash
python3 -c 'import agent_pkg.intent_logic.policy as p; from agent_pkg.catalog.destinations import DESTINATION_IDS; print(p.__file__); print(DESTINATION_IDS)'
```

Path ต้องชี้แพ็กเกจที่ติดตั้งใน install-colcon และ catalog ต้องมี A/B/C/D หยุดและเปิด Python node ใหม่หลัง build เพราะ process เดิมยังถือโมดูลเก่าในหน่วยความจำ

### หา hostname ของ Robot ไม่เจอ หรือเปลี่ยนเครือข่ายแล้วต่อไม่ได้

ระบุ IP ปัจจุบันโดยตรงแล้วเปิด process ใหม่:

```bash
export TURTLEBOT_ROBOT_IP=10.202.238.194
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
```

Setup ตั้ง `ROS_DISCOVERY_SERVER=IP:11811` และอัปเดต RemoteServer address ใน XML ให้อัตโนมัติ หากต้องการกลับไป resolve hostname ให้รัน `unset TURTLEBOT_ROBOT_IP` หากชื่อเครื่องต่างจาก default ให้ตั้ง `TURTLEBOT_ROBOT_HOST` ก่อน source

### Echo ได้แต่ topic list ไม่เห็น

แยกตรวจ daemon กับ ROS graph:

```bash
timeout 12s ros2 topic list --no-daemon --spin-time 5 -t
ros2 daemon stop
ros2 daemon start
```

รันหลัง source profile ที่ใช้งานจริง Setup จัดการ daemon ให้อยู่ใน environment เดียวกันได้ หากต้องการข้าม daemon ระหว่างทดสอบ ให้ตั้ง `TURTLEBOT_START_ROS_DAEMON=0` ก่อน source

หากไม่พบ endpoint ข้ามเครื่อง ให้ตรวจ firewall และเส้นทาง DDS ทั้งสองทิศทางด้วย Discovery Server ช่วยค้นหา endpoint แต่ข้อมูลยังต้องวิ่งระหว่างเครื่องโดยตรง

### สั่งครั้งแรกได้ แต่ครั้งถัดไปไม่เดิน

อาการนี้ยังไม่มี root cause ที่ยืนยัน ตรวจสาม topic ใน Terminal 4–6 ร่วมกับ log intent และ Robot โดยจับคู่ request ID ของแต่ละคำขอ:

1. intent ต้องพิมพ์ `Received request` และรายงานผลการตีความ ถ้าเป็น FAILED ให้อ่าน error_code ก่อน
2. Action ก่อนหน้าต้องมี terminal result ถ้ายังค้างหรือ UNCERTAIN controller จะไม่ส่งซ้ำเอง
3. หลัง terminal result ต้องมี heartbeat ใหม่ โดย `ARRIVED`, `ready_for_goal=true`, `error_code=0` และ source stamp ยังสด
4. Robot ต้องปล่อย active goal/reservation เดิม และ goal ใหม่ต้องมี ID ใหม่กับ valid_until ที่ยังไม่หมดอายุ

ตรวจเวลาบนเครื่อง LLM และ Robot ด้วยคำสั่งเดียวกัน:

```bash
date -u
python3 -c 'import time; print(time.time_ns())'
```

อย่าเพิ่ม freshness หรือข้าม readiness เพื่อกลบอาการ ต้องตรวจ Action result, heartbeat และ Nav2 log ให้รู้จุดที่ค้างก่อน

### เมื่อ Windows/WSL เวลาช้าจน Robot state ถูกปฏิเสธ

หาก Intent แสดง `robot_state_unknown; source_age_sec=None` ทั้งที่ Backend รับ Robot state สดอยู่ ให้เทียบเวลาที่รับกับ source stamp ด้วย อย่าดู `System clock synchronized: yes` อย่างเดียว WSL อาจแสดงค่านี้ขณะ NTP service ไม่ทำงาน และ Windows อาจ sync ครั้งล่าสุดนานแล้ว

ตรวจจาก PowerShell ด้วย `w32tm /query /status` และ `w32tm /stripchart /computer:time.windows.com /samples:3 /dataonly` หากพบ offset เกิน tolerance ให้เปิด PowerShell แบบ Administrator แล้วรัน `w32tm /resync` จากนั้นใน WSL รัน `sudo hwclock -s` (หากไม่มีคำสั่ง ให้ติดตั้ง `sudo apt install util-linux-extra` ก่อน) รอ heartbeat ใหม่และตรวจ source age ซ้ำ หากคำสั่งล้มเหลวให้ตรวจ Windows Time/NTP แทนการเพิ่ม tolerance หากเวลายังคลาด ให้ตรวจ `timedatectl timesync-status` และบริการ NTP ของ WSL แยกจาก Windows; เปิดได้ด้วย `sudo timedatectl set-ntp true` แล้วตรวจค่ากับ heartbeat ใหม่อีกครั้ง ห้ามเปลี่ยนเวลาย้อนหลังระหว่างงานนำทาง

นาฬิกาตรงกันไม่ได้แปลว่าหุ่นพร้อมเดิน: ต้องได้รับสถานะพร้อมใหม่และมี Action server ด้วย ถ้า source phase เป็น NOT_READY ให้ทีม Robot ตรวจ Bridge/Nav2 ต่อ ไม่ข้าม readiness

### เลือก clock skew tolerance ตอนเริ่ม node

ค่าเริ่มต้นคือ 0.15 วินาที หากต้องการใช้ 0.6 วินาทีชั่วคราว ให้หยุดชุดเดิมเมื่อไม่มี Goal ค้าง แล้วเปิดแทนด้วยคำสั่งเดียว:

```bash
TURTLEBOT_CLOCK_SKEW_SEC=0.6 bash ./run_robot.sh
```

หากเปิด intent_node แยกเอง ให้เพิ่ม `--ros-args -p clock_skew_sec:=0.6` ในคำสั่งเดิม ห้ามเปิดซ้อนกับ `run_robot.sh` ตรวจจากอีก terminal ที่ source profile robot แล้ว:

```bash
ros2 param get /intent_node clock_skew_sec
```

ต้องได้ `0.6` พารามิเตอร์นี้เป็น read-only และรับค่า 0 ถึง 0.6 วินาที จึงต้อง restart เพื่อเปลี่ยนค่า ตัวเลือกนี้ยอมรับ timestamp จาก VM ที่นำหน้าเวลาของ LLM มากขึ้น ไม่ได้ซิงก์นาฬิกาหรือแก้ network latency การตรวจข้อมูลเก่า 2 วินาที, replay และ local clock ย้อนหลังเกิน 150 ms ยังทำงานตามเดิม เมื่อเวลาซิงก์นิ่งให้กลับค่า 0.15

### ตรวจการเชื่อม VM และกู้ผล Action ที่ค้าง

หลัง build `agent_pkg` ใหม่และเริ่ม intent_node ใหม่ ค่า `action_result_timeout_sec` ต้องเป็น 210 วินาที (เผื่อ VM budget 180 วินาที) ใช้ terminal ตรวจระบบที่ source profile robot แล้ว:

```bash
ros2 param get /intent_node action_result_timeout_sec
python3 tools/robot_vm_link_probe.py --samples 10
```

Probe อ่าน `/robot/navigation_outcome` โดยไม่ส่ง Goal ฝั่ง VM ต้องรองรับ service นี้ ผล clock offset เป็นช่วงประมาณที่รวม round trip; หากคลาดเกิน tolerance ที่เลือก (ค่าเริ่มต้น 150 ms) ให้ตรวจ time synchronization บน LLM, VM และ Pi สถานะหุ่นถูกตรวจทั้ง source stamp และอายุหลังรับด้วย monotonic clock

ขอยกเลิกเฉพาะงานที่ intent_node ตัวนี้ส่ง:

```bash
ros2 service call /guide/cancel_navigation std_srvs/srv/Trigger '{}'
```

ข้อความตรงตัว `หยุด`, `หยุดก่อน`, `หยุดหุ่น`, `stop`, `cancel`, `ยกเลิก` ข้าม inference และขอยกเลิกเช่นกัน ต้องรอ terminal result ยืนยัน การส่งคำขอยกเลิกไม่ได้ยืนยันว่าหุ่นหยุดแล้ว และไม่ใช่ hardware emergency stop

หาก controller เป็น UNCERTAIN เพราะคำตอบรับหรือผล Action หาย ระบบจะเริ่มอ่าน `/robot/navigation_outcome` อัตโนมัติหลัง 2 วินาที สูงสุด 6 ครั้ง เว้นระยะ 10, 20 แล้วไม่เกิน 30 วินาทีต่อครั้ง แต่ละ query รอไม่เกิน 5 วินาที การกู้ผลไม่ส่ง Goal ซ้ำ ไม่สั่ง cancel และปลดงานเฉพาะ terminal outcome ของ request เดิมเมื่อ VM ไม่มี active navigation จากนั้นต้องรอ readiness ใหม่ หากครบจำนวนแล้วยังยืนยันไม่ได้ จะคงล็อกไว้และใช้ manual recovery ได้ตามเดิม

หลังอัปเดตให้ build `agent_pkg` และ restart เฉพาะ Intent เมื่อยืนยันว่าไม่มีงานค้าง คำสั่งรัน Tailscale เดิมไม่เปลี่ยน

หากต้องการสอบถามผลเดิมด้วยมือ:

```bash
ros2 service call /guide/recover_navigation std_srvs/srv/Trigger '{}'
# รอ query ตอบ แล้วเรียกซ้ำเพื่ออ่านสถานะการกู้ผล
ros2 service call /guide/recover_navigation std_srvs/srv/Trigger '{}'
```

ครั้งแรกอาจตอบ `success=false` เพราะเริ่ม query แล้ว ระบบปลดงานเฉพาะเมื่อพบ terminal outcome ที่ request ID ตรงและ VM ไม่มี active navigation จากนั้นต้องรอ readiness ใหม่ ไม่มีการ resend Goal อัตโนมัติ และ READY อย่างเดียวไม่ปลด UNCERTAIN หากไม่มีหลักฐาน terminal ให้ตรวจ Bridge และ Nav2 ก่อน

### ทดสอบ Action ตรงเพื่อแยกปัญหาจาก frontend และ intent

หลัง source profile robot แล้ว ตรวจ Action server:

```bash
ros2 action info /guide/navigate
```

คำสั่งต่อไปนี้ส่ง goal B จริงและทำให้หุ่นเคลื่อนที่ ใช้เมื่อพื้นที่และ Robot พร้อม:

```bash
GOAL="$(python3 -c 'import json,time,uuid; print(json.dumps({"request_id":"llm-test-"+str(uuid.uuid4()),"destination_id":"B","valid_until":{"sec":int(time.time())+120,"nanosec":0}}))')"
ros2 action send_goal /guide/navigate \
	ai_interfaces/action/GuideToDestination "$GOAL" --feedback
```

หาก Action ตรงทำงานแต่จากเว็บไม่ทำงาน ให้ย้อนตรวจ UserRequest, IntentResult และ environment ของแต่ละ process ผล NAVIGATE อย่างเดียวไม่ยืนยันว่า Action สำเร็จ

### กล้องเปิดไม่ได้เพราะ permission

ตรวจ device แล้วเพิ่ม user ในกลุ่ม video:

```bash
ls -l /dev/video*
sudo usermod -aG video "$USER"
newgrp video
```

รันกล้องใน shell ที่ได้สิทธิ์ใหม่ หรือ logout/login ก่อนเปิด node

### ใช้ iPhone ทดสอบกล้องผ่าน Windows และ WSL

กล้องจริงรับจาก TurtleBot3 ผ่าน ROS image topic ส่วน iPhone/Camo ใช้ทดสอบ การเชื่อม HTTP จาก Windows เข้า WSL ในเครื่องที่ทดสอบใช้ `127.0.0.1` แทน `localhost` เพื่อหลีกเลี่ยงการเชื่อมช้าจนภาพถูกปฏิเสธว่า stale

หากคัดลอกไฟล์แล้วไม่พบ ให้ตรวจ distro เพราะ WSL default อาจไม่ใช่ Ubuntu ที่รัน ROS:

```powershell
wsl.exe -l -v
wsl.exe -d Ubuntu-24.04 -e ls /tmp/iphone-vlm/
```

ตัวเชื่อมกล้องใน `/tmp/iphone-vlm` เป็นไฟล์ทดลอง ไม่ได้ติดตั้งมาพร้อม repo นี้

### Groq VLM ตอบ HTTP 429

429 ระบุว่าชนลิมิต แต่ต้องดู response เพิ่มเพื่อแยก requests/tokens และช่วงเวลา Node รองรับ Retry-After ให้รอตาม log เช่น `retry in 347s` การเพิ่ม interval ลดความถี่ แต่ไม่รับประกันว่าจะไม่ชนลิมิต:

```bash
ros2 run vlm_pkg vlm_node --ros-args \
	-p use_webcam:=false -p image_topic:=/camera/image_raw -p interval_sec:=30.0
```

เปิด VLM แยกจาก intent/subtitle เพื่อให้การนำทางและข้อความสถานะ Robot ทำงานต่อได้เมื่อไม่ได้ใช้คำบรรยายภาพ

## รันเดโมกับ Backend

ใช้ profile local ทั้งชุด แยกแต่ละคำสั่งใน terminal ตามด้านล่าง ไม่เปิดร่วมกับชุด Robot จริง

### Terminal 1: mock Robot

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
ros2 run agent_pkg mock_robot --ros-args -p trip_duration_sec:=20.0
```

### Terminal 2: intent

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
ros2 run agent_pkg intent_node
```

### Terminal 3: subtitle

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
ros2 run agent_pkg subtitle_node
```

### Terminal 4: Backend

```bash
source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh local
cd ~/ros2_ws/Mobile-Web-Voice-Text-Controller-Physical-and-Immersive-AI-/booth_web_controller
ROS_PROFILE=local USE_MOCK_ROS2=false HOST=0.0.0.0 PORT=8000 bash ./run_booth.sh
```

`USE_MOCK_ROS2=false` ใช้ ROS จริงกับ mock Robot ที่รันแยก หากตั้ง true จะใช้ standalone simulation ภายใน Backend และไม่ผ่าน intent/subtitle ใน terminal อื่น

ทดลองส่ง A, B, C, D จากเว็บ ตรวจ request ID และ terminal Action result ของแต่ละเที่ยว หากต้องดู ROS topics ให้ใช้คำสั่ง echo ด้านบนโดยเปลี่ยน setup เป็น local หยุดแต่ละ terminal ด้วย Ctrl+C
