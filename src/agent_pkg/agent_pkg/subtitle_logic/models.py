"""Immutable source snapshots and composed subtitle captions."""

from dataclasses import dataclass


@dataclass(frozen=True)
class NavigationSnapshot:
    """Robot-confirmed state with its original source timestamp."""

    stamp_ns: int
    phase: str
    destination_id: str = ''
    request_id: str = ''
    error_code: int = 0
    return_to_start: bool = False


@dataclass(frozen=True)
class SceneSnapshot:
    """VLM description retaining the image capture timestamp."""

    stamp_ns: int
    description: str
    observation_id: str = ''


@dataclass(frozen=True)
class RequestNotice:
    """A fixed request rejection message retaining its source identity."""

    stamp_ns: int
    request_id: str
    text: str
    session_id: str = ''
    reason: str = ''


@dataclass(frozen=True)
class Caption:
    """One text change, or an empty text and zero TTL to clear it."""

    stamp_ns: int
    text: str
    ttl_ns: int
    request_id: str = ''
    observation_id: str = ''


@dataclass(frozen=True)
class WordingEvent:
    """Immutable identity and original deadline for optional wording."""

    generation: int
    deadline_ns: int
    kind: str
    phase: str
    destination_id: str
    request_id: str
    session_id: str
    fallback: str
