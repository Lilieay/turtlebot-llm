# ROS 2 ผ่าน Tailscale สำหรับฝั่ง LLM

ใช้ domain 30, Fast DDS SUPER_CLIENT, Discovery VM 100.127.193.83:11811 สคริปต์อ่าน IP Tailscale ของเครื่อง LLM เองและจำกัด discovery/data UDP ให้ใช้ IP นั้น ขนาด datagram 1200 bytes รองรับ MTU 1280 โดยไม่เปลี่ยน MTU ของระบบ

## เงื่อนไขก่อนใช้

- ติดตั้งและ login Tailscale **ภายใน Linux/WSL ที่รัน ROS** ให้มี IP 100.x ที่ Linux bind ได้ อยู่ใน tailnet หรือการแชร์ที่อนุญาตให้ติดต่อ VM/Pi ได้ การติดตั้งเฉพาะ Windows ไม่เพียงพอสำหรับสคริปต์นี้
- ไม่ติดตั้งโปรแกรม/เปลี่ยน firewall/เปลี่ยน Wi-Fi ให้อัตโนมัติ หากไม่มี Tailscale หรือยังไม่ login สคริปต์จะหยุดพร้อมสาเหตุ
- Tailscale policy ต้องอนุญาต UDP ระหว่างเครื่องทั้ง discovery และ DDS data ไม่ใช่แค่ 11811 ไม่ควรเปิดพอร์ตสู่ Internet สาธารณะ
- หยุด LLM ROS nodes เดิมก่อนเปลี่ยน profile ครั้งแรก อย่าให้ mock robot กับหุ่นจริงรันใน domain เดียวกัน
- คู่มือ Tailscale WSL: https://tailscale.com/docs/install/windows/wsl2

## แตก ZIP ครั้งแรก

```bash
unzip ~/Downloads/llm_tailscale_20261027.zip -d ~
```

แก้ตำแหน่ง Downloads ให้ตรงที่โหลดไฟล์ไว้ ZIP นี้ไม่แก้ source repo, branch, model/API key หรือ contract A/B/C

## ทุก Terminal ที่จะรัน ROS ฝั่ง LLM

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
if [ -f install-colcon/setup.bash ]; then
  source install-colcon/setup.bash
else
  source install/setup.bash
fi
source ~/llm_tailscale_20261027/setup_tailscale_ros.sh 100.127.193.83
```

ถ้าต้องใช้ .venv ให้ activate ตามปกติก่อนคำสั่งด้านบน ต้อง source setup_tailscale_ros.sh เป็นตัวสุดท้าย ไม่ source setup_demo_auto_ip.sh ทับภายหลัง ไม่ต้อง rebuild agent_pkg สำหรับแพตช์ network นี้

ตรวจแบบไม่ส่ง goal (ต้องเปิด Bridge ฝั่ง VM แล้ว):

```bash
python3 ~/llm_tailscale_20261027/robot_vm_link_probe.py --samples 10 --timeout 5 --warmup-sec 2
ros2 node list --no-daemon --spin-time 10
```

เมื่อพร้อมเริ่ม intent ให้ใช้คำสั่งเดิม เช่น:

```bash
ros2 run agent_pkg intent_node --ros-args -p clock_skew_sec:=0.6
```

0.6 เป็นค่าชั่วคราวที่เคยตกลง ไม่ได้แก้ clock sync หรือทำให้พร้อมเดินโดยอัตโนมัติ ต้องรอ navigation_state ใหม่ ready_for_goal=true และ localization ถูกต้อง

## หลังเปลี่ยน Wi-Fi

IP Tailscale มักคงเดิม สคริปต์ตรวจ IP ที่ assign อยู่จริงทุกครั้ง หากการสลับเน็ตทำให้ session หลุด ให้เปิดใหม่ด้วยคำสั่งเดิม ไม่ต้องเอา IP Wi-Fi ใหม่ไปแก้ ROS_DISCOVERY_SERVER ทุกเครื่องต้องมี Internet/Tailscale ใช้งานได้ ไม่ fallback LAN เงียบ ๆ

## ไฟล์ที่สร้างในเครื่อง LLM

~/.config/tb3/network.json และ ros_profile.xml; เก็บสำเนา .before-network-* เมื่อเนื้อหาเปลี่ยน ไม่เก็บรหัสผ่านหรือ API key ไม่แก้ source repo

หากย้อนกลับ LAN: หยุด node เดิม เปิด Terminal ใหม่ source setup_demo_auto_ip.sh robot ตามวิธีเดิม และตรวจทั้ง FASTRTPS_DEFAULT_PROFILES_FILE กับ FASTDDS_DEFAULT_PROFILES_FILE ให้ชี้ไฟล์ LAN เดียวกัน (unset FASTDDS_DEFAULT_PROFILES_FILE ก่อนใช้ setup เดิมหาก setup นั้นตั้งเฉพาะ FASTRTPS_DEFAULT_PROFILES_FILE)
