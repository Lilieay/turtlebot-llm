"""Structural contracts for controller collaborators, independent of ROS."""

from typing import Any, Protocol

from agent_pkg.catalog.destinations import Destination
from agent_pkg.intent_logic.policy import Request


class TransportFuture(Protocol):
    """Expose only the future operations used by the controller."""

    def done(self) -> bool:
        """Report whether the operation finished."""
        ...

    def result(self) -> Any:
        """Read the completed result or propagate its error."""
        ...

    def cancel(self) -> Any:
        """Cancel the local pending future."""
        ...


class Outcome(Protocol):
    """Describe a decoded navigation result."""

    terminal: bool
    status: int
    error_code: int


class IntentModel(Protocol):
    """Complete one prompt and release provider resources."""

    def complete(self, prompt: str) -> str:
        """Return a model response for one prompt."""
        ...

    def close(self) -> None:
        """Release model resources."""
        ...


class NavigationTransport(Protocol):
    """Send navigation and read its outcome without coupling to ROS types."""

    def server_is_ready(self) -> bool:
        """Report transport availability."""
        ...

    def send(self, request: Request, destination: Destination) -> TransportFuture:
        """Send one approved destination."""
        ...

    def receive_goal(self, future: TransportFuture) -> TransportFuture | None:
        """Decode acceptance into a result future."""
        ...

    def receive_result(self, future: TransportFuture) -> Outcome:
        """Decode a completed Action result."""
        ...

    def lookup_outcome(self) -> TransportFuture:
        """Query the existing request outcome without resending."""
        ...

    def decode_outcome(self, future: TransportFuture, request_id: str) -> Outcome | None:
        """Decode a matching terminal outcome when available."""
        ...

    def request_cancel(self) -> Any:
        """Request cancellation of the owned navigation."""
        ...

    def discard_outcome(self, future: TransportFuture) -> None:
        """Detach a pending outcome query."""
        ...
