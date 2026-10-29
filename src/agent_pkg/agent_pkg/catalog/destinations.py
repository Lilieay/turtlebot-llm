"""The supported visitor destinations and their approved Robot IDs."""

from dataclasses import dataclass
from enum import Enum


class Destination(Enum):
    """Visitor destinations; system return-home is deliberately excluded."""

    A = 'A'
    B = 'B'
    C = 'C'
    D = 'D'


@dataclass(frozen=True)
class Booth:
    """Visitor names and the approved Robot ID for one destination."""

    destination: Destination
    name: str
    aliases: tuple[str, ...]
    robot_id: str


CATALOG = (
    Booth(
        destination=Destination.A,
        name='จุด A (โซนกู้ภัย)',
        aliases=(
            'A', 'เอ', 'โซนกู้ภัย', 'กู้ภัย', 'rescue zone', 'search & rescue', 'search and rescue',
        ),
        robot_id='A',
    ),
    Booth(
        destination=Destination.B,
        name='จุด B (โซนการแพทย์)',
        aliases=('B', 'บี', 'โซนการแพทย์', 'การแพทย์', 'medical zone', 'medical aid', 'ปฐมพยาบาล'),
        robot_id='B',
    ),
    Booth(
        destination=Destination.C,
        name='จุด C (โซนส่งเสบียง)',
        aliases=('C', 'ซี', 'โซนส่งเสบียง', 'ส่งเสบียง', 'เสบียง', 'supply zone', 'supply drop-off'),
        robot_id='C',
    ),
    Booth(
        destination=Destination.D,
        name='จุด D (ศูนย์บัญชาการ)',
        aliases=('D', 'ดี', 'ศูนย์บัญชาการ', 'บัญชาการ', 'command center', 'mission control', 'start', 'จุดเริ่มต้น', 'กลับจุดเริ่มต้น', 'กลับ start'),
        robot_id='D',
    ),
)

DESTINATION_IDS = {booth.destination: booth.robot_id for booth in CATALOG}

START_DESTINATION_ID = 'D'
