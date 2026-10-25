"""The supported visitor destinations and their approved Robot IDs."""

from dataclasses import dataclass
from enum import Enum


class Destination(Enum):
    """Visitor destinations; system return-home is deliberately excluded."""

    A = 'A'
    B = 'B'
    C = 'C'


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
        name='จุด A',
        aliases=(
            'A', 'เอ', 'start', 'จุดเริ่มต้น', 'กลับจุดเริ่มต้น', 'กลับ start',
        ),
        robot_id='A',
    ),
    Booth(
        destination=Destination.B,
        name='จุด B',
        aliases=('B', 'บี'),
        robot_id='B',
    ),
    Booth(
        destination=Destination.C,
        name='จุด C',
        aliases=('C', 'ซี'),
        robot_id='C',
    ),
)

DESTINATION_IDS = {booth.destination: booth.robot_id for booth in CATALOG}
