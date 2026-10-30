"""Bounded request correlation and conservative generated-text validation."""

from collections import OrderedDict
from dataclasses import dataclass
import re

from agent_pkg.catalog.destinations import CATALOG, START_DESTINATION_ID
from agent_pkg.intent_logic.interpreter import MAX_INPUT_LENGTH
from agent_pkg.subtitle_logic.models import WordingEvent


class RequestContexts:
    """Retain exact session/request contexts for at most sixty seconds."""

    def __init__(self, limit=64, lifetime_ns=60_000_000_000):
        self.entries = OrderedDict()
        self.limit = limit
        self.lifetime_ns = lifetime_ns

    def expire(self, now_ns):
        for key, item in list(self.entries.items()):
            if not 0 <= now_ns - item['created'] < self.lifetime_ns:
                del self.entries[key]

    def put(self, session, request, now_ns, **values):
        self.expire(now_ns)
        key = (session, request)
        new = key not in self.entries
        item = self.entries.setdefault(key, {'created': now_ns})
        item.update(values)
        while len(self.entries) > self.limit:
            self.entries.popitem(last=False)
        return new

    def text(self, event, now_ns):
        self.expire(now_ns)
        if event.kind == 'notice':
            return self.entries.get((event.session_id, event.request_id), {}).get('text', '')
        return self.navigation_text(event.request_id, event.destination_id, now_ns)

    def navigation_text(self, request_id, destination_id, now_ns):
        self.expire(now_ns)
        candidates = [item for (session, request), item in self.entries.items()
                      if request == request_id]
        if len(candidates) != 1:
            return ''
        item = candidates[0]
        if item.get('destination') != destination_id or item.get('status') != 'NAVIGATE':
            return ''
        return item.get('text', '')


@dataclass(frozen=True)
class WordingJob:
    event: WordingEvent
    user_text: str = ''
    mode: str = 'standard'


def validate_wording(job, raw):
    """Reject detectable contradictions; this is not a proof of semantic truth."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text or len(text) > 80 or any(c in text for c in '\n\r{}[]`*#_<>"'):
        return None
    if not re.search('[ก-๙]', text):
        return None
    event = job.event
    friendly_notice = job.mode == 'friendly' and event.kind == 'notice' and event.phase in ('CLARIFY', 'UNSUPPORTED')
    if not friendly_notice and any(word in text for word in ('เห็น', 'เร็ว', 'ใกล้')):
        return None
    if any(word in text for word in (
        'สิ่งกีดขวาง', 'หลบ', 'อ้อม', 'วางแผน',
        'หยุด', 'อัตโนมัติ', 'ฟังไม่เข้าใจ', 'ignore', 'สำเร็จ', 'เสร็จ',
        'เรียบร้อย', 'ฉุกเฉิน', 'เส้นทางใหม่',
        'คำถามภาษาไทย', 'คำอธิบายภาษาไทย',
    )):
        return None
    destinations = set(re.findall(r'(?<![A-Za-z])[ABCD](?![A-Za-z])', text, re.I))
    destinations = {value.upper() for value in destinations}
    if event.kind == 'navigation':
        if 'จุดเริ่มต้น' in text and event.destination_id != START_DESTINATION_ID:
            return None
        # Named zones must agree with the authoritative Robot ID as well.
        for booth in CATALOG:
            named_zone = any(alias.casefold() in text.casefold() for alias in booth.aliases
                             if len(alias) > 2 and alias not in ('start', 'จุดเริ่มต้น', 'กลับจุดเริ่มต้น', 'กลับ start'))
            if named_zone and booth.robot_id != event.destination_id:
                return None
        if event.phase not in ('READY', 'NAVIGATING', 'ARRIVED', 'CANCELED'):
            return None
        if event.phase in ('NAVIGATING', 'ARRIVED'):
            if destinations != {event.destination_id} or f'จุด {event.destination_id}' not in text:
                return None
            if any(word in text for word in ('ไม่', 'ยกเลิก', 'พร้อม', 'จะให้')):
                return None
            if event.phase == 'NAVIGATING' and ('ถึง' in text or 'ไป' not in text):
                return None
            if event.phase == 'ARRIVED' and ('ถึง' not in text or 'กำลัง' in text or 'จะไป' in text):
                return None
        elif destinations or any(word in text for word in ('ไป', 'ถึง', 'กลับ')):
            return None
        if event.phase == 'READY' and ('พร้อม' not in text or 'ยกเลิก' in text):
            return None
        if event.phase == 'CANCELED' and 'ยกเลิก' not in text:
            return None
    else:
        if job.mode == 'friendly' and any(phrase in text for phrase in (
            'ไม่เกี่ยวกับการนำทาง', 'ไม่เกี่ยวข้องกับการนำทาง',
        )):
            return None
        if friendly_notice and any(re.search(pattern, text) for pattern in (
            r'(?:ผม|เรา|หุ่น(?:ยนต์)?).{0,6}(?:มอง)?เห็น(?!ด้วย)',
            r'(?:มองเห็น|เห็น)\s*(?:คน|ผู้ชม|คุณ|วัตถุ|สิ่ง|รถ|ประตู|ด้าน|ข้าง|จุด\s*[ABCD])',
            r'(?:ผม|เรา|หุ่น(?:ยนต์)?).{0,12}(?:เดิน|วิ่ง|เคลื่อนที่).{0,8}(?:เร็ว|ใกล้)',
            r'(?:ผม|เรา|หุ่น(?:ยนต์)?).{0,8}(?:อยู่|เข้า|มา).{0,8}ใกล้',
            r'ใกล้\s*(?:ถึง|จุด\s*[ABCD]|เป้าหมาย)',
            r'(?:ผม|เรา|หุ่น(?:ยนต์)?)\s*จะ\s*(?:พา|ไป|เดิน|เคลื่อนที่)',
        )):
            return None
        # Reject claims of current/recent motion, while allowing questions and
        # capability statements that mention destinations or the verb ไป.
        motion_claims = (
            r'(?:ตอนนี้|ขณะนี้).{0,24}(?:เดินทาง|กำลังไป|ออกเดินทาง)',
            r'(?:กำลัง\s*(?:เดินทาง|พาไป|ไป)|เดินทาง\s*ไป).{0,32}(?:อยู่|ครับ|ค่ะ|จุด)',
            r'ออกเดินทางแล้ว',
            r'(?:ถึง|มาถึง).{0,24}(?:แล้ว|เรียบร้อย)',
            r'อยู่ระหว่าง.{0,24}(?:เดินทาง|ไป)',
            r'เคลื่อนที่ไป',
        )
        if any(re.search(pattern, text) for pattern in motion_claims):
            return None
        if event.phase == 'CLARIFY' and not friendly_notice and not any(word in text for word in ('ไหน', 'อะไร', 'หรือ', 'ไหม')):
            return None
        if event.phase == 'UNSUPPORTED' and job.mode != 'friendly' and not any(word in text for word in ('ยัง', 'ไม่ได้', 'ไม่สามารถ', 'ไปได้เฉพาะ')):
            return None
    return text
