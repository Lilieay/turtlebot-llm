# Google fallback เมื่อ Groq เต็มโควตา

โค้ดอยู่บน branch `feat/google-model-fallback` แยกจากฐาน `afd0ac8` (`feat/llm-subtitle-dialogue`) ไม่ต้องเปลี่ยน topic, ROS interfaces, Backend หรือสคริปต์รันจริง

## เปิดใช้งาน

เพิ่มใน `.env` ของ `~/ros2_ws/turtlebot-llm` โดยเก็บ Groq สองบัญชีเดิม:

```dotenv
GROQ_API_KEY=คีย์_Groq_สำหรับ_intent
GROQ_SUBTITLE_API_KEY=คีย์_Groq_สำหรับ_subtitle
GOOGLE_API_KEY=คีย์จาก_Google_AI_Studio
GOOGLE_FALLBACK_ENABLED=true
```

ใช้ Google AI Studio / Gemini Developer API key ไม่ใช่ OAuth token ของ Vertex AI ไม่ต้องส่งคีย์ในแชตหรือ commit `.env` ใส่ key แล้วไม่ทำให้ process ที่เปิดอยู่โหลดค่าใหม่ ต้องเปิด intent และ subtitle ใหม่เมื่อพร้อมทดสอบ

ค่าเริ่มต้น `gemini-3.5-flash-lite` และ thinking `MINIMAL` เหมาะกับข้อความสั้น/การเลือกปลายทางตามเอกสาร Google ตรวจเมื่อ 2026-10-28 ยังไม่ได้วัด latency หรือคุณภาพจริงด้วยบัญชีของผู้ใช้ รุ่นโมเดลอาจเปลี่ยนตาม Google หรือบัญชีที่ได้รับสิทธิ์ ปรับชื่อโมเดลได้ใน env ด้านล่าง

## ค่าที่ตั้งได้

| ตัวแปร | ค่าเริ่มต้น | หน้าที่ |
| --- | --- | --- |
| `GOOGLE_API_KEY` | ว่าง | Google key ร่วมสำหรับสองงาน; ถ้าไม่มีจะไม่ใช้ Google |
| `GOOGLE_FALLBACK_ENABLED` | `false` | สวิตช์หลัก เปิดด้วย `true` |
| `GOOGLE_INTENT_FALLBACK_ENABLED` | `true` | อนุญาต intent fallback เมื่อสวิตช์หลักเปิด |
| `GOOGLE_SUBTITLE_FALLBACK_ENABLED` | `true` | อนุญาต subtitle fallback เมื่อสวิตช์หลักเปิด |
| `GOOGLE_INTENT_MODEL` | `gemini-3.5-flash-lite` | โมเดล intent; ต้องรองรับ JSON output และ MINIMAL thinking |
| `GOOGLE_SUBTITLE_MODEL` | `gemini-3.5-flash-lite` | โมเดล subtitle; ต้องรองรับ MINIMAL thinking |
| `GOOGLE_INTENT_TIMEOUT_SEC` | `4.0` | Google call cap ภายใต้งบรวม intent 10 วินาที |
| `GOOGLE_SUBTITLE_TIMEOUT_SEC` | `1.5` | Google call cap ภายใต้งบรวม subtitle 2 วินาที |
| `MODEL_QUOTA_COOLDOWN_SEC` | `60` | ระยะพัก provider หลัง HTTP 429 ของแต่ละ process |
| `GOOGLE_SUBTITLE_MIN_INTERVAL_SEC` | `15` | ระยะห่างเริ่มเรียก Google ฝั่ง subtitle; ระหว่างนั้นใช้ข้อความสำรอง |

Boolean รับ `true`/`false` หรือ `1`/`0` Timeout รับ 0.1–10 วินาที Cooldown และ subtitle interval รับ 1–3,600 วินาที ค่าผิดไม่พิมพ์ค่าลับออก log และไม่เรียกโมเดลด้วยค่าผิดนั้น

Google ใช้โควตาร่วมกันจริง การเว้นระยะ subtitle เป็นการลดการใช้ ไม่ใช่การสำรองโควตาให้ intent อย่างเด็ดขาด ถ้าต้องการเก็บ Google ไว้ให้การสั่งหุ่น ให้ตั้ง `GOOGLE_SUBTITLE_FALLBACK_ENABLED=false` subtitle ยังใช้ Groq บัญชีตัวเองหรือข้อความสำรองได้ การปิด/เปิดและ cooldown มีผลแยกแต่ละ process และ reset หลัง restart ไม่สร้าง shared state หรือเปลี่ยนเครือข่าย

## เงื่อนไขสลับและการส่งคำสั่ง

- Groq ปกติ: ใช้ Groq เพียงครั้งเดียว ไม่เรียก Google
- Groq HTTP 429 และเปิด fallback: พัก Groq แล้วลอง Google ครั้งเดียวสำหรับคำขอนั้น ช่วง cooldown งานใหม่ใช้ Google โดยไม่ลอง Groq ซ้ำ เมื่อครบเวลาให้คำขอถัดไปลอง Groq ใหม่
- Groq timeout, network error, HTTP 400/401/403/5xx, คำตอบว่าง หรือ JSON ผิด: ไม่สลับบัญชีเพราะเหตุเหล่านี้
- Google HTTP 429: พัก Google ใน process นั้น ไม่ retry หรือสลับกลับ Groq ของอีกบัญชี
- Google คีย์ผิด/ไม่สำเร็จ/ถูก safety block/คำตอบถูกตัด: ไม่ retry intent รายงาน failure; subtitle ใช้ข้อความสำรอง
- แต่ละคำขอใช้ deadline เดียว Google ได้เฉพาะเวลาที่เหลือจาก Groq ไม่เริ่มงานใหม่เมื่อหมดงบ และทิ้งผลที่เลย deadline Google HTTP request มี async timeout ครอบทั้ง call
- Intent ใช้ prompt และตัวตรวจ JSON/ปลายทาง A/B/C/D เดิม ส่วน subtitle ใช้ตัวตรวจข้อความและ generation/TTL เดิม ไม่ต่ออายุซับเพื่อรอ fallback และไม่รับประกันว่าคำตอบจะทันก่อนซับหมดอายุ
- สลับเฉพาะข้อความจากโมเดล ก่อนการ dispatch; ไม่เปลี่ยน controller หรือส่ง Goal ซ้ำ เมื่อ Action ไม่แน่นอนยังใช้กติกาเดิม

หากไม่ตั้ง `GROQ_SUBTITLE_API_KEY` subtitle จะไม่เรียก API ใด ๆ แม้เปิด Google fallback; ฟีเจอร์นี้สำรองเมื่อ Groq เต็มโควตา ไม่ใช่การเลือก Google เป็นตัวหลัก

## Build และรันด้วยสคริปต์เดิม

สำหรับเครื่องที่ติดตั้งไว้แล้ว ให้ติดตั้ง dependency HTTP โดยตรง (เป็น dependency ที่ Groq ใช้อยู่แล้ว) แล้ว build เฉพาะแพ็กเกจ:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source install-colcon/setup.bash
source .venv/bin/activate
python -m pip install 'httpx>=0.28,<1'
colcon --log-base log-colcon build --build-base build-colcon \
  --install-base install-colcon --packages-select agent_pkg
```

เมื่อไม่มี Goal ค้างและพร้อมเปลี่ยนชุดรัน ให้เปิด intent/subtitle ใหม่ด้วยคำสั่ง Tailscale เดิมใน [README หลัก](../README.md) ไม่ต้อง restart Backend เพื่อโหลด provider และไม่แก้ฝั่งหุ่น อย่าสร้าง node ซ้อนกับชุดเดิม

## ทดสอบ API โดยไม่ส่งคำสั่งหุ่น

ตัวตรวจโหลด source จาก repo โดยตรง จึงลองก่อน build ได้ ใช้ข้อความสมมติ ไม่มี ROS init และไม่ส่ง Goal แต่มีการใช้โควตา API จริง:

```bash
cd ~/ros2_ws/turtlebot-llm
source /opt/ros/jazzy/setup.bash
source install-colcon/setup.bash
source .venv/bin/activate
python tools/model_fallback_probe.py --task both
```

ทดสอบเส้นทาง fallback โดยจำลอง Groq HTTP 429 (ไม่ต้องทำให้โควตา Groq หมดจริง) แต่เรียก Google จริงหนึ่งครั้งต่อ task:

```bash
python tools/model_fallback_probe.py --task both --simulate-quota
```

ควรเห็น `intent: result=Navigate provider=google passed=True` และ `subtitle: provider=google accepted=True` ถ้าคีย์หรือสวิตช์ยังไม่พร้อมจะไม่เรียก Google ตัวตรวจไม่แสดง key/body error และไม่แทนการทดสอบหุ่นจริง

## ปิด fallback โดยไม่ย้อนโค้ด

ตั้ง `GOOGLE_FALLBACK_ENABLED=false` แล้วเปิด intent/subtitle ใหม่เมื่อไม่มีงานหุ่นค้าง จะกลับไปใช้ Groq สองบัญชีแยกแบบเดิมทันที ไม่ต้อง build ถ้าแก้เฉพาะ env การกลับ branch ต้อง build โค้ด branch นั้นและเปิด node ใหม่ เป็นคนละเรื่องกับการปิด fallback

ฐานก่อนงานนี้คือ `afd0ac8` เก็บไว้เป็นจุดอ้างอิงสำหรับแผนย้อนกลับถัดไป เอกสารนี้ยังไม่สร้างคำสั่งอัตโนมัติที่หยุด process หรือเปลี่ยน branch ขณะหุ่นทำงาน

## แหล่งอ้างอิง

- [Gemini 3.5 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite)
- [Gemini 3.5 Flash-Lite: MINIMAL thinking](https://ai.google.dev/gemini-api/docs/generate-content/whats-new-gemini-3.6)
- [generateContent REST API](https://ai.google.dev/api/generate-content)
- [Google API errors / retry guidance](https://ai.google.dev/gemini-api/docs/troubleshooting)
- [Model lifecycle](https://ai.google.dev/gemini-api/docs/deprecations)
