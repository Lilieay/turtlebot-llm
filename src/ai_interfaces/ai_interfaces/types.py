"""Cross-platform primitive, QoS, parameter, and lifecycle types."""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Time:
    """Epoch timestamp split into integer seconds and nanoseconds."""

    sec: int = 0
    nanosec: int = 0

    def to_dict(self) -> dict[str, int]:
        return {'sec': int(self.sec), 'nanosec': int(self.nanosec)}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> 'Time':
        if not isinstance(data, dict):
            return cls()
        return cls(sec=int(data.get('sec', 0)), nanosec=int(data.get('nanosec', 0)))


@dataclass
class Duration:
    """Time span split into integer seconds and nanoseconds."""

    sec: int = 0
    nanosec: int = 0

    def to_dict(self) -> dict[str, int]:
        return {'sec': int(self.sec), 'nanosec': int(self.nanosec)}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> 'Duration':
        if not isinstance(data, dict):
            return cls()
        return cls(sec=int(data.get('sec', 0)), nanosec=int(data.get('nanosec', 0)))


@dataclass
class Header:
    """Capture timestamp and source frame metadata for sensor observations."""

    stamp: Time = field(default_factory=Time)
    frame_id: str = ''

    def to_dict(self) -> dict[str, Any]:
        return {'stamp': self.stamp.to_dict(), 'frame_id': str(self.frame_id)}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> 'Header':
        if not isinstance(data, dict):
            return cls()
        return cls(
            stamp=Time.from_dict(data.get('stamp')),
            frame_id=str(data.get('frame_id', '')),
        )


@dataclass(frozen=True)
class ParameterDescriptor:
    """Metadata describing mutability of a declared node parameter."""

    read_only: bool = False


@dataclass
class Parameter:
    """Name-value pair for node configuration and runtime overrides."""

    name: str
    value: Any = None


@dataclass(frozen=True)
class SetParametersResult:
    """Validation outcome returned by parameter change callbacks."""

    successful: bool
    reason: str = ''


class InvalidParameterTypeException(TypeError):
    """Raised when a parameter override or update violates the declared type."""


class ExternalShutdownException(Exception):
    """Raised when the transport context shuts down externally."""


class ReliabilityPolicy:
    """Delivery reliability intent preserved from the topic contract."""

    RELIABLE = 1
    BEST_EFFORT = 2


class DurabilityPolicy:
    """Retention intent; TRANSIENT_LOCAL enables last-message retention on the hub."""

    TRANSIENT_LOCAL = 1
    VOLATILE = 2


@dataclass
class QoSProfile:
    """Topic delivery profile controlling queue depth and hub retention."""

    depth: int = 10
    reliability: int = ReliabilityPolicy.RELIABLE
    durability: int = DurabilityPolicy.VOLATILE


qos_profile_sensor_data = QoSProfile(
    depth=5,
    reliability=ReliabilityPolicy.BEST_EFFORT,
    durability=DurabilityPolicy.VOLATILE,
)
