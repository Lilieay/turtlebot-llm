# การแก้ไขเมื่อเกิดปัญหา (Troubleshooting)

เอกสารนี้รวมอาการที่พบบ่อย วิธีตรวจสอบ และคำสั่งแก้ไขสำหรับระบบ ROS 2 บน `main` สำหรับภาพรวมระบบดูที่ [README หลัก](../README.md) และวิธีเปิดระบบดูที่ [คู่มือการติดตั้งและใช้งาน](usage.md)

## สารบัญ

- [หน้าเว็บขึ้น READY แต่สั่งไม่ได้](#หน้าเว็บขึ้น-ready-แต่สั่งไม่ได้)
- [หน้าเว็บส่งคำขอแล้ว intent ไม่รับ](#หน้าเว็บส่งคำขอแล้ว-intent-ไม่รับ)
- [สั่งครั้งแรกได้ แต่ครั้งถัดไปไม่เดิน](#สั่งครั้งแรกได้-แต่ครั้งถัดไปไม่เดิน)
- [เวลา Windows/WSL คลาดเคลื่อนจนสถานะหุ่นถูกปฏิเสธ](#เวลา-windowswsl-คลาดเคลื่อนจนสถานะหุ่นถูกปฏิเสธ)
- [ปรับ clock skew tolerance ตอนเริ่ม node](#ปรับ-clock-skew-tolerance-ตอนเริ่ม-node)
- [ตรวจเชื่อม VM, ยกเลิกงาน และกู้ผล Action ที่ค้าง (UNCERTAIN)](#ตรวจเชื่อม-vm-ยกเลิกงาน-และกู้ผล-action-ที่ค้าง-uncertain)
- [ทดสอบ Action ตรงเพื่อแยกปัญหาจาก Frontend/Intent](#ทดสอบ-action-ตรงเพื่อแยกปัญหาจาก-frontendintent)
- [แก้ source แล้วตัวรันยังใช้ catalog หรือ policy เก่า](#แก้-source-แล้วตัวรันยังใช้-catalog-หรือ-policy-เก่า)
- [หา hostname ของ Robot ไม่เจอ หรือเปลี่ยน Wi-Fi/เครือข่ายแล้วต่อไม่ได้](#หา-hostname-ของ-robot-ไม่เจอ-หรือเปลี่ยน-wi-fiเครือข่ายแล้วต่อไม่ได้)
- [Echo ได้แต่ topic list ไม่เห็น](#echo-ได้แต่-topic-list-ไม่เห็น)
- [ปัญหากล้องและ VLM (Permission / iPhone WSL / HTTP 429)](#ปัญหากล้องและ-vlm-permission--iphone-wsl--http-429)

---

## หน้าเว็บขึ้น READY แต่สั่งไม่ได้

เปิดหน้า Staff แล้วดูทั้งสถานะ Robot และ log ของ Intent เพราะ Backend กับ Intent รับ heartbeat คนละ subscription

| อาการ | วิธีตรวจและแก้ |
| --- | --- |
| `robot_state_unknown` และอายุข้อมูลสูง (`source_age_sec` / `receive_age_sec`) | `intent_node` จะสร้าง reader `/robot/navigation_state` ใหม่เองเมื่อเงียบเกิน 5 วินาที (เว้นอย่างน้อย 10 วินาทีต่อรอบ) รอประมาณ 10–20 วินาที ดู log `Navigation subscription receiving again` และ `First fresh Robot state` แล้วลองใหม่ |
| Backend รับข้อมูลสด แต่ Intent ยังไม่ได้ข้อมูล | ตรวจว่าหุ่นหยุดและไม่มีงานนำทางค้าง แล้วกด Restart Intent ในหน้า Staff (การรีสตาร์ทระหว่างนำทางจะเสียการติดตาม Action เดิม) |
| Backend และ Intent ไม่มี heartbeat ใหม่ทั้งคู่ | ตรวจ process `robot_bridge`, หุ่น, VM, LAN/Tailscale และ ROS Discovery Server |
| `robot_busy` | รอ Action เดิมจบและได้รับ heartbeat ใหม่ (`ready_for_goal=true`) ก่อนสั่งต่อ |
| timestamp ของหุ่นล้ำหน้าเวลารับเกิน `clock_skew_sec` | เทียบเวลากับ NTP แล้วซิงก์เครื่องที่คลาดเคลื่อน (ดูหัวข้อเวลาคลาดเคลื่อนด้านล่าง) |

---

## หน้าเว็บส่งคำขอแล้ว intent ไม่รับ

หาก Backend publish ได้แต่ `Subscription count: 0` ให้ตรวจ domain และ discovery ใน terminal ของทั้งสองฝั่ง:

```bash
printenv ROS_DOMAIN_ID RMW_IMPLEMENTATION ROS_AUTOMATIC_DISCOVERY_RANGE \
  ROS_DISCOVERY_SERVER FASTRTPS_DEFAULT_PROFILES_FILE
ros2 topic info /guide/user_request --verbose --no-daemon
```

เคยพบกรณี `intent_node` ใช้ domain 30/SUBNET แต่ Backend ใช้ domain 83/LOCALHOST ให้หยุด process เดิมแล้วเปิดใหม่ด้วย profile เดียวกัน Graph ต้องเห็น subscriber `intent_node` แล้วจึงส่งคำขอใหม่ (เพราะ `UserRequest` ใช้ `VOLATILE` ไม่ส่งย้อนหลังให้ node ที่เพิ่งเปิด)

---

## สั่งครั้งแรกได้ แต่ครั้งถัดไปไม่เดิน

ตรวจ topic `/guide/user_request`, `/guide/intent_result` และ `/robot/navigation_state` ร่วมกับ log ของ Intent และ Robot โดยจับคู่ `request_id`:

1. `intent_node` ต้องพิมพ์ `Received request` และรายงานผลตีความ ถ้าเป็น `FAILED` ให้อ่าน `error_code` ก่อน
2. Action ก่อนหน้าต้องได้รับ terminal result หากยังค้างหรือเป็น `UNCERTAIN` ตัว controller จะไม่ส่งคำสั่งซ้ำเอง
3. หลัง terminal result ต้องมี heartbeat ใหม่ที่ `ARRIVED` (หรือ `READY`), `ready_for_goal=true`, `error_code=0` และ source stamp ยังสด (ไม่เกิน 2 วินาที)
4. ฝั่ง Robot ต้องปล่อย active goal เดิม และ goal ใหม่ต้องมี `request_id` ใหม่พร้อม `valid_until` ที่ยังไม่หมดอายุ

เทียบเวลาบนเครื่อง LLM และ Robot ด้วยคำสั่งเดียวกัน:

```bash
date -u
python3 -c 'import time; print(time.time_ns())'
```

อย่าเพิ่ม freshness หรือข้ามการตรวจ readiness เพื่อกลบอาการ

---

## เวลา Windows/WSL คลาดเคลื่อนจนสถานะหุ่นถูกปฏิเสธ

หาก Intent แสดง `robot_state_unknown; source_age_sec=None` ทั้งที่ Backend รับ Robot state สดอยู่ อย่าดูแค่ `System clock synchronized: yes` เพราะ WSL อาจแสดงค่านี้ขณะเวลาคลาดเคลื่อนจริง

1. ตรวจจาก PowerShell:
   ```powershell
   w32tm /query /status
   w32tm /stripchart /computer:time.windows.com /samples:3 /dataonly
   ```
2. หากพบ offset เกิน tolerance ให้เปิด PowerShell แบบ **Administrator**:
   ```powershell
   w32tm /resync /rediscover
   w32tm /query /status
   ```
3. ใน WSL ซิงก์นาฬิกาและตรวจ offset:
   ```bash
   sudo hwclock -s
   timedatectl status
   timedatectl timesync-status
   ```
   *(หากไม่มี `hwclock` ติดตั้งด้วย `sudo apt install util-linux-extra` และหากต้องเปิด NTP ของ WSL ใช้ `sudo timedatectl set-ntp true` ห้ามเปลี่ยนเวลาย้อนหลังระหว่างมีงานนำทาง)*

---

## ปรับ `clock_skew_sec` ตอนเริ่ม node

ค่าเริ่มต้นของ `intent_node` คือ `0.15` วินาที (read-only รับได้ `0` ถึง `0.6` วินาที) หากจำเป็นต้องใช้ `0.6` ชั่วคราว ให้หยุดชุดเดิมเมื่อไม่มี Goal ค้างแล้วเปิดใหม่:

```bash
TURTLEBOT_CLOCK_SKEW_SEC=0.6 bash ./run_robot.sh
```

หรือเปิด `intent_node` แยกพร้อม `--ros-args -p clock_skew_sec:=0.6` แล้วตรวจค่า:

```bash
ros2 param get /intent_node clock_skew_sec
```

ตัวเลือกนี้รับ timestamp ของหุ่นที่นำหน้ามากขึ้นเท่านั้น ไม่ได้ซิงก์นาฬิกา เมื่อซิงก์เวลาได้นิ่งแล้วให้กลับค่า `0.15`

---

## ตรวจเชื่อม VM, ยกเลิกงาน และกู้ผล Action ที่ค้าง (`UNCERTAIN`)

### ตรวจลิงก์และ timeout

ค่า `action_result_timeout_sec` ของ `intent_node` คือ `210` วินาที (เผื่อ VM budget 180 วินาที):

```bash
ros2 param get /intent_node action_result_timeout_sec
python3 tools/robot_vm_link_probe.py --samples 10
```

### ขอยกเลิกงานที่ `intent_node` ส่ง

```bash
ros2 service call /guide/cancel_navigation std_srvs/srv/Trigger '{}'
```

คำพูดตรงตัว `หยุด`, `หยุดก่อน`, `หยุดหุ่น`, `stop`, `cancel`, `ยกเลิก` จะข้าม LLM และขอยกเลิกเช่นกัน (ต้องรอ terminal result ยืนยัน และไม่ใช่ hardware emergency stop)

### การกู้ผล Action อัตโนมัติและด้วยมือ

- **อัตโนมัติ:** หากคำตอบรับหรือผล Action หายจน controller เป็น `UNCERTAIN` ระบบจะสอบถาม `/robot/navigation_outcome` แบบ read-only อัตโนมัติหลัง 2 วินาที สูงสุด 6 ครั้ง (เว้นระยะ 10, 20 และไม่เกิน 30 วินาที) โดยไม่ส่ง Goal ซ้ำ และปลดล็อกเฉพาะเมื่อพบ terminal outcome ของ `request_id` เดิมพร้อมไม่มีงานค้าง
- **ด้วยมือ (fallback):**
  ```bash
  ros2 service call /guide/recover_navigation std_srvs/srv/Trigger '{}'
  # รอ query ตอบ แล้วเรียกซ้ำเพื่ออ่านสถานะการกู้ผล
  ros2 service call /guide/recover_navigation std_srvs/srv/Trigger '{}'
  ```
  `READY` อย่างเดียวไม่ปลดสถานะ `UNCERTAIN` หากไม่มีหลักฐาน terminal ให้ตรวจ Robot Bridge และ Nav2 ก่อน

---

## ทดสอบ Action ตรงเพื่อแยกปัญหาจาก Frontend/Intent

หลัง source profile `robot` แล้ว ตรวจ Action server:

```bash
ros2 action info /guide/navigate
```

คำสั่งต่อไปนี้ส่ง Goal ไปจุด `B` จริงและทำให้หุ่นเคลื่อนที่ (ใช้เมื่อพื้นที่และหุ่นพร้อมเท่านั้น):

```bash
GOAL="$(python3 -c 'import json,time,uuid; print(json.dumps({"request_id":"llm-test-"+str(uuid.uuid4()),"destination_id":"B","valid_until":{"sec":int(time.time())+120,"nanosec":0}}))')"
ros2 action send_goal /guide/navigate \
  ai_interfaces/action/GuideToDestination "$GOAL" --feedback
```

หาก Action ตรงทำงานแต่จากเว็บไม่ทำงาน ให้ย้อนตรวจ `/guide/user_request`, `/guide/intent_result` และ ROS profile ของแต่ละ process

---

## แก้ source แล้วตัวรันยังใช้ catalog หรือ policy เก่า

Build ลง `install-colcon` ใหม่ตาม [คู่มือการติดตั้งและใช้งาน](usage.md#3-build-ลง-install-colcon) แล้วตรวจ path ที่ Python import จริง:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source install-colcon/setup.bash
python3 -c 'import agent_pkg.intent_logic.policy as p; from agent_pkg.catalog.destinations import DESTINATION_IDS; print(p.__file__); print(DESTINATION_IDS)'
```

Path ต้องชี้ใน `install-colcon` และต้องมีครบ `A/B/C/D` หลัง build ต้องหยุดและเปิด Python node ใหม่ทุกครั้ง

---

## หา hostname ของ Robot ไม่เจอ หรือเปลี่ยน Wi-Fi/เครือข่ายแล้วต่อไม่ได้

- **กรณีใช้ LAN:** ระบุ IP ปัจจุบันโดยตรงแล้วเปิด process ใหม่:
  ```bash
  export TURTLEBOT_ROBOT_IP=172.16.15.12
  source ~/ros2_ws/turtlebot-llm/setup_demo_auto_ip.sh robot
  ```
  หากต้องการกลับไป resolve hostname ให้รัน `unset TURTLEBOT_ROBOT_IP`
- **กรณีใช้ Tailscale:** ตรวจ `tailscale status` และ `tailscale ping 100.127.193.83` ก่อน หาก ROS ไม่กลับมาเชื่อมเอง ให้ตรวจว่าไม่มี Goal ค้างแล้วหยุดและเปิด `intent`, `subtitle`, `Backend` ใหม่ด้วย `run_tailscale.sh` ห้าม `source setup_demo_auto_ip.sh` ทับ

---

## Echo ได้แต่ topic list ไม่เห็น

แยกตรวจ ROS daemon กับ ROS graph:

```bash
timeout 12s ros2 topic list --no-daemon --spin-time 5 -t
ros2 daemon stop
ros2 daemon start
```

หากยังข้ามเครื่องไม่เห็น endpoint ให้ตรวจ firewall และเส้นทาง DDS UDP ทั้งสองทิศทาง (Discovery Server ช่วยค้นหา endpoint แต่ข้อมูลยังวิ่งตรงระหว่างเครื่อง)

---

## ปัญหากล้องและ VLM (Permission / iPhone WSL / HTTP 429)

### กล้องเปิดไม่ได้เพราะ permission

```bash
ls -l /dev/video*
sudo usermod -aG video "$USER"
newgrp video
```

### ใช้ iPhone ทดสอบกล้องผ่าน Windows และ WSL

ใช้ `127.0.0.1` แทน `localhost` เพื่อเลี่ยงการเชื่อมช้าจนภาพถูกปฏิเสธว่า stale และตรวจว่า WSL distro ตรงกับ Ubuntu ที่รัน ROS (`wsl.exe -l -v`)

### Groq VLM ตอบ HTTP 429

`vlm_node` รองรับ header `Retry-After` และจะรอตาม log (เช่น `retry in 347s`) สามารถเพิ่มช่วงเวลาระหว่างเฟรมได้ เช่น `-p interval_sec:=30.0` โดยเปิด VLM แยกเพื่อให้การนำทางและซับสถานะหุ่นทำงานต่อได้แม้ VLM ติดลิมิต
