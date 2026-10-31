"""Own bounded read-only outcome query state and transport cleanup."""

import math
from dataclasses import dataclass

from agent_pkg.intent_logic.contracts import TransportFuture


@dataclass(frozen=True)
class RecoveryPolicy:
    """Bound read-only outcome queries without resending navigation goals."""

    initial_delay_sec: float = 2.0
    query_timeout_sec: float = 5.0
    manual_delay_sec: float = 10.0
    backoff_base_sec: float = 5.0
    max_delay_sec: float = 30.0
    max_attempts: int = 6


@dataclass
class RecoveryState:
    """Keep query progress within the request that owns it."""

    future: TransportFuture | None = None
    deadline: float = 0.0
    attempts: int = 0
    next_at: float = math.inf

    def begin(self, navigation, monotonic, logger, policy):
        """Start a read-only query with a bounded response deadline."""
        try:
            self.future = navigation.lookup_outcome()
            self.deadline = monotonic() + policy.query_timeout_sec
            return False, 'Outcome query started; call recovery again after response'
        except Exception as exc:
            logger.warning(f'Outcome query unavailable ({type(exc).__name__})')
            return False, 'Outcome unresolved; inspect Robot, no automatic retry'

    def discard(self, navigation, logger):
        """Detach a pending query without canceling robot navigation."""
        future, self.future = self.future, None
        if future is None or future.done():
            return
        discard = getattr(navigation, 'discard_outcome', None)
        try:
            if discard is not None:
                discard(future)
            else:
                future.cancel()
        except Exception as exc:
            logger.warning(f'Outcome query cleanup failed ({type(exc).__name__})')
            future.cancel()

    def poll(self, navigation, monotonic, logger, request_id):
        """Confirm only a matching terminal outcome; expire pending reads."""
        future = self.future
        if future is None:
            return False
        if not future.done():
            if monotonic() > self.deadline:
                self.discard(navigation, logger)
            return False
        self.future = None
        try:
            outcome = navigation.decode_outcome(future, request_id)
            if outcome is not None and outcome.terminal:
                logger.info(
                    f'Recovered terminal Action status={outcome.status} '
                    f'error_code={outcome.error_code}'
                )
                return True
        except Exception as exc:
            logger.warning(f'Outcome query failed ({type(exc).__name__})')
        return False
