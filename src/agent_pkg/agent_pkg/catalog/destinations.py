"""The supported visitor booths and their approved Robot destination IDs."""

from dataclasses import dataclass
from enum import Enum


class Destination(Enum):
    """Visitor destinations; system return-home is deliberately excluded."""

    COMPUTER_SCIENCE = 'computer_science'
    MATH_STATISTICS = 'math_statistics'


@dataclass(frozen=True)
class Booth:
    """Visitor names and the approved Robot ID for one destination."""

    destination: Destination
    name: str
    aliases: tuple[str, ...]
    robot_id: str


CATALOG = (
    Booth(
        destination=Destination.COMPUTER_SCIENCE,
        name='วิทยาการคอมพิวเตอร์',
        aliases=('คอม', 'คอมพิวเตอร์', 'CS', 'บูธ 09'),
        robot_id='booth_09',
    ),
    Booth(
        destination=Destination.MATH_STATISTICS,
        name='คณิตศาสตร์และสถิติ',
        aliases=('คณิต', 'สถิติ', 'บูธ 10'),
        robot_id='booth_10',
    ),
)

DESTINATION_IDS = {booth.destination: booth.robot_id for booth in CATALOG}
