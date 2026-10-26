# สถานะการเตรียม UTM สำหรับ VLM

อัปเดต: 24 ตุลาคม 2026

## VM ของงานนี้

- VM เดิม `Ubuntu 22.04`: UUID `8CDCF541-0BE3-4979-A328-C11D7821C7C2` เก็บไว้โดยไม่อัปเกรด
- VM สำเนา `Ubuntu 24.04 ROS2 VLM`: UUID `76CEECAB-FAB8-4631-BC00-09F57F76861A`
- VM สำเนาอัปเกรดจาก Ubuntu 22.04.5 ARM64 เป็น **Ubuntu 24.04.5 LTS** แล้ว
- ยืนยันหลังบูตใหม่ด้วย `/etc/os-release` และ kernel `6.8.0-147-generic`
- ติดตั้ง **ROS 2 Jazzy Desktop** และ dependencies แล้ว; build `ai_interfaces` และ `vlm_pkg` ผ่าน
- ทดสอบ `vlm_pkg`: **83 ผ่าน, 1 ข้าม (copyright), 0 failures/errors** รวม integration ผ่าน ROS middleware จริง
- ทดสอบ `ros2 run` และภาพจำลองหนึ่งภาพ → Groq จริง → `SceneObservation` ผ่านด้วยผู้ใช้ `tong`
- ขยาย root filesystem ของสำเนาโดยใช้พื้นที่ว่างใน LVM เดิม ไม่แก้ดิสก์ของ VM ต้นฉบับ
- Log ใน VM สำเนา: `/var/log/vlm-setup/release-upgrade.log`, `recheck.log`, `postcheck.log` และไฟล์ `.status` ของแต่ละขั้นตอน
- Workspace ใน VM: `/home/tong/ros2_ws/turtlebot-llm` เป็นสำเนาของ source เฉพาะ `ai_interfaces` และ `vlm_pkg` ไม่มี `.git` และไม่ sync กับ Mac อัตโนมัติ
- `.env` ส่วนตัวคัดลอกแยกจาก source และกำหนดสิทธิ์ `600`; ไม่รวมใน package installation หรือไฟล์ที่ส่งให้เพื่อน
- ผู้ใช้ยืนยันให้เปลี่ยนเครือข่ายเป็น **Bridged ผ่าน Wi-Fi `en0`** แล้ว
- IP ของ VM หลังบูตล่าสุด: **`192.168.1.124/24`**, gateway `192.168.1.1`; IP เปลี่ยนได้ตาม DHCP
- ตรวจจาก Mac ว่าเชื่อม TCP/22 ของ VM ได้โดยตรง และ VM ใช้ DNS/HTTPS ไป Groq ได้

## ค่าที่ตรวจพบจากโปรเจกต์

อ้างอิง `setup_demo.sh` ที่ root ของ workspace:

| ค่า | local | robot |
| --- | --- | --- |
| ROS | Jazzy | Jazzy |
| ROS_DOMAIN_ID | 83 | 30 |
| RMW_IMPLEMENTATION | rmw_fastrtps_cpp | rmw_fastrtps_cpp |
| ROS_AUTOMATIC_DISCOVERY_RANGE | LOCALHOST | SUBNET |
| Discovery Server | ไม่ใช้ | ค่าเริ่มต้น 192.168.1.17:11811 |
| Fast DDS XML | ไม่ใช้ | ต้องระบุไฟล์ SUPER_CLIENT ผ่าน TURTLEBOT_FASTDDS_PROFILE |

ค่าจริงของ server เปลี่ยนได้ผ่าน `TURTLEBOT_DISCOVERY_SERVER` ตามสคริปต์เดิม
ยังไม่พบไฟล์ SUPER_CLIENT XML ที่ repo กำหนดให้ใช้งานจริง และยังไม่ได้ยืนยันว่า
server/หุ่นออนไลน์ การ source โหมด robot อย่างเดียวจึงยังไม่ยืนยันการรับส่งข้ามเครื่อง

สคริปต์ VLM ที่เพิ่ม `scripts/setup_vlm.sh robot` ใช้ `ROS_SUPER_CLIENT=TRUE`
ร่วมกับ `ROS_DISCOVERY_SERVER` ได้โดยไม่ต้องสร้าง XML; ถ้าทีมมี XML สามารถระบุ
`TURTLEBOT_FASTDDS_PROFILE` ได้ พฤติกรรม `setup_demo.sh` เดิมไม่ได้แก้

VLM รับ `sensor_msgs/msg/Image` ที่ `/camera/image_raw` เป็นค่าเริ่มต้น และส่ง
`ai_interfaces/msg/SceneObservation` ที่ `/vlm/scene` ต้องตรวจชื่อ topic กล้องจริง
หลังเชื่อมกับหุ่น

## ใช้งานใน Terminal ภายใน Ubuntu VM

```bash
cd ~/ros2_ws/turtlebot-llm
source src/vlm_pkg/scripts/setup_vlm.sh local
ros2 interface show ai_interfaces/msg/SceneObservation
```

เมื่อเชื่อมเครือข่ายหุ่นพร้อมแล้ว ให้เปิด Terminal ใหม่แล้วรัน:

```bash
cd ~/ros2_ws/turtlebot-llm
source src/vlm_pkg/scripts/setup_vlm.sh robot
ros2 topic list
ros2 run vlm_pkg vlm_node --ros-args -p image_topic:=/camera/image_raw
```

เครื่องรับต้อง build `ai_interfaces` รุ่นเดียวกันและใช้ domain/server เดียวกัน
จากนั้นตรวจด้วย `ros2 topic echo /vlm/scene`

ปัจจุบัน VM ใช้ Bridged/en0 และได้ IP บน LAN แล้ว แต่ยังต้องตรวจ peer ของทีมจริง
ทดสอบ `ros2 topic list --no-daemon --spin-time 8` ด้วย robot profile พบเพียง
`/parameter_events` และ `/rosout` ไม่พบ topic กล้องหรือของเพื่อน และ ping ไป
`192.168.1.17` ไม่ตอบ จึงยังยืนยัน server หรือการรับส่งข้ามเครื่องไม่ได้
ตรวจว่าอยู่ Wi-Fi ของทีม และ server ยังใช้ IP/port ตาม repo ก่อนเริ่มรับภาพจริง
ไม่พบอุปกรณ์ `/dev/video*` ใน VM รอบนี้ จึงยังใช้ webcam ใน VM ไม่ได้จนกว่าจะต่อกล้อง

## คู่มืออ้างอิง

- [ROBOTIS PC Setup](https://docs.robotis.com/docs/systems/turtlebot3/quick_start_guide/pc_setup/)
- [ROBOTIS e-Manual ส่วน Jazzy](https://emanual.robotis.com/docs/en/platform/turtlebot3/quick-start/)
- [ROS 2 Jazzy บน Ubuntu 24.04](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html)

ขั้นตอนติดตั้งที่เตรียมไว้: `scripts/install_jazzy_vlm.sh --desktop`
สคริปต์ตรวจว่าเป็น Ubuntu 24.04 ก่อนแก้ repository หรือติดตั้ง ROS
ยังไม่ได้ติดตั้ง Gazebo, Cartographer หรือ Nav2 ใน VM นี้
