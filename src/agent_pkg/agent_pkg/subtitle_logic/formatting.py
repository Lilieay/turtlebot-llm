"""Format Robot navigation state as subtitle wording."""

from agent_pkg.catalog.destinations import CATALOG
from agent_pkg.catalog.subtitles import NAVIGATION_PHRASES
from agent_pkg.subtitle_logic.models import NavigationSnapshot


def format_navigation(navigation: NavigationSnapshot) -> str:
    """Choose navigation wording and resolve its destination display name."""
    phase = 'FAILED' if navigation.error_code else navigation.phase
    phrase = NAVIGATION_PHRASES.get(phase, NAVIGATION_PHRASES['UNKNOWN'])
    destination = next((
        f'บูธ{booth.name}' for booth in CATALOG
        if booth.robot_id == navigation.destination_id
    ), 'จุดหมาย')
    return phrase.format(destination=destination)
