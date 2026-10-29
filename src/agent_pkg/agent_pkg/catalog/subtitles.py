"""Editable Thai captions for dialogue and Robot navigation phases."""

DIALOGUE_FALLBACK_MESSAGES = {
    'CLARIFY': 'อยากให้ผมพาไปจุดไหนครับ เลือก A, B, C หรือ D ได้เลย',
    'UNSUPPORTED': 'ผมยังทำแบบนั้นไม่ได้ครับ แต่พาไปจุด A, B, C หรือ D ได้',
}

FRIENDLY_DIALOGUE_FALLBACK = 'ขออภัยครับ ผมยังตอบเรื่องนี้ได้ไม่ดี ลองถามผมใหม่ได้นะครับ'

REQUEST_FAILURE_MESSAGES = {
    'request_busy': 'กำลังประมวลผลคำสั่งก่อนหน้า กรุณารอสักครู่ครับ',
    'robot_busy': 'หุ่นยังไม่ว่าง กรุณารอให้จบงานก่อนครับ',
    'request_uncertain': 'ยังยืนยันผลคำสั่งก่อนหน้าไม่ได้ กรุณารอสักครู่ครับ',
    'robot_state_unknown': 'ยังยืนยันสถานะหุ่นไม่ได้ กรุณาลองใหม่เมื่อหุ่นพร้อมครับ',
    'robot_not_ready': 'หุ่นยังไม่พร้อมรับคำสั่งใหม่ครับ',
    'navigation_unavailable': 'ระบบนำทางยังไม่พร้อมรับคำสั่งครับ',
}

NAVIGATION_PHRASES = {
    'NOT_READY': 'หุ่นยนต์ยังไม่พร้อมนำทางครับ',
    'READY': 'พร้อมนำทางครับ',
    'NAVIGATING': 'กำลังพาไป{destination}ครับ',
    'ARRIVED': 'ถึง{destination}แล้วครับ',
    'RETURNING_HOME': 'กำลังกลับจุดรอครับ',
    'HOME': 'กลับถึงจุดรอแล้วครับ',
    'CANCELED': 'ยกเลิกการนำทางแล้วครับ',
    'FAILED': 'การนำทางขัดข้องครับ',
    'UNKNOWN': 'ยังไม่ทราบสถานะหุ่นยนต์ครับ',
}
