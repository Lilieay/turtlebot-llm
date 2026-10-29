"""Format Robot navigation state as subtitle wording."""

from agent_pkg.catalog.destinations import CATALOG, START_DESTINATION_ID
from agent_pkg.catalog.subtitles import NAVIGATION_PHRASES
from agent_pkg.subtitle_logic.models import NavigationSnapshot


def format_navigation(navigation: NavigationSnapshot) -> str:
    """Choose navigation wording and resolve its destination display name."""
    destination = next((
        booth.name for booth in CATALOG
        if booth.robot_id == navigation.destination_id
    ), 'จุดหมาย')
    if (navigation.phase == 'ARRIVED' and not navigation.error_code
            and navigation.destination_id == START_DESTINATION_ID and navigation.return_to_start):
        return f'กลับถึง{destination} จุดเริ่มต้นแล้วครับ'
    phase = 'FAILED' if navigation.error_code else navigation.phase
    phrase = NAVIGATION_PHRASES.get(phase, NAVIGATION_PHRASES['UNKNOWN'])
    return phrase.format(destination=destination)
