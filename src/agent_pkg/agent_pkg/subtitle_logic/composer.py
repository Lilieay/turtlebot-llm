"""Select one fresh, nonrepeating caption from Robot and VLM sources."""

import re

from agent_pkg.subtitle_logic.formatting import format_navigation
from agent_pkg.subtitle_logic.models import (
    Caption, NavigationSnapshot, RequestNotice, SceneSnapshot, WordingEvent,
)


class SubtitleComposer:
    """Own fresh sources, navigation events, and the caption currently being read."""

    def __init__(self, *, navigation_freshness_ns: int,
                 scene_freshness_ns: int, max_ttl_ns: int,
                 navigation_clock_skew_ns: int = 0) -> None:
        for value in (navigation_freshness_ns, scene_freshness_ns, max_ttl_ns):
            if type(value) is not int or value <= 0:
                raise ValueError('subtitle durations must be positive integer nanoseconds')
        if type(navigation_clock_skew_ns) is not int or navigation_clock_skew_ns < 0:
            raise ValueError('navigation clock skew must be nonnegative integer nanoseconds')
        self._navigation_freshness_ns = navigation_freshness_ns
        self._navigation_clock_skew_ns = navigation_clock_skew_ns
        self._scene_freshness_ns = scene_freshness_ns
        self._max_ttl_ns = max_ttl_ns
        self._navigation: NavigationSnapshot | None = None
        self._navigation_identity: tuple | None = None
        self._navigation_transition: NavigationSnapshot | None = None
        self._navigation_event: tuple[NavigationSnapshot, int, str] | None = None
        self._scene: SceneSnapshot | None = None
        self._scene_waiting: tuple[SceneSnapshot, str] | None = None
        self._last_scene_shown_text = ''
        self._displayed_scene_text = ''
        self._notice: RequestNotice | None = None
        self._notice_seen: dict[tuple[str, str], int] = {}
        self._notice_stamp_ns = 0
        self._fault_identity: tuple | None = None
        self._fault_deadline: int | None = None
        self._active: tuple[str, int, str, str, str] | None = None
        self._last_emitted: tuple | None = None
        self._cleared = True
        self._generation = 0
        self._worded_generation: int | None = None

    def update_navigation(self, value: NavigationSnapshot, *, now_ns: int) -> Caption | None:
        if not self._valid(value.stamp_ns, now_ns, self._navigation_freshness_ns,
                           self._navigation_clock_skew_ns):
            return self.tick(now_ns=now_ns)
        if self._navigation is not None and value.stamp_ns <= self._navigation.stamp_ns:
            return self.tick(now_ns=now_ns)
        previous = self._navigation
        self._navigation = value
        identity = (value.phase, value.destination_id, value.request_id, value.error_code)
        if identity != self._navigation_identity:
            self.invalidate_wording()
            self._navigation_identity = identity
            self._navigation_transition = value
            if (self._notice and self._notice.reason in ('CLARIFY', 'UNSUPPORTED')
                    and value.phase in ('NAVIGATING', 'ARRIVED', 'CANCELED')
                    and value.stamp_ns >= self._notice.stamp_ns):
                self._notice = None
                self._active = None
            if (value.phase in ('ARRIVED', 'CANCELED') and self._notice
                    and self._notice.request_id == value.request_id
                    and value.stamp_ns >= self._notice.stamp_ns):
                self._notice = None
                self._active = None
            if self._fault(value):
                self._notice = None
                self._navigation_event = None
                self._fault_identity = identity
                self._fault_deadline = self._navigation_deadline(value, now_ns)
            else:
                self._fault_identity = None
                self._fault_deadline = None
                text = self._navigation_text(value, previous)
                if text:
                    deadline = self._navigation_deadline(value, now_ns)
                    self._navigation_event = (value, deadline, text)
                else:
                    self._navigation_event = None
        return self.tick(now_ns=now_ns)

    def update_scene(self, value: SceneSnapshot, *, now_ns: int) -> Caption | None:
        if not self._valid(value.stamp_ns, now_ns, self._scene_freshness_ns):
            return self.tick(now_ns=now_ns)
        if self._scene is not None and value.stamp_ns <= self._scene.stamp_ns:
            return self.tick(now_ns=now_ns)
        self._scene = value
        text = self._normalize(value.description)
        if not text:
            self._scene_waiting = None
            if self._active and self._active[0] == 'scene':
                self._active = None
                self._displayed_scene_text = ''
        elif text != self._last_scene_shown_text and not (
            self._active and self._active[0] == 'scene' and self._active[2] == text
        ):
            self._scene_waiting = (value, text)
        elif self._active and self._active[0] == 'scene' and self._active[2] == text:
            self._scene_waiting = None
        return self.tick(now_ns=now_ns)

    def update_notice(self, value: RequestNotice, *, now_ns: int) -> Caption | None:
        if not self._valid(value.stamp_ns, now_ns, self._max_ttl_ns):
            return self.tick(now_ns=now_ns)
        if value.stamp_ns <= self._notice_stamp_ns:
            return self.tick(now_ns=now_ns)
        if (value.session_id, value.request_id) in self._notice_seen:
            return self.tick(now_ns=now_ns)
        # A terminal navigation state wins over a delayed notice for its request.
        nav = self._navigation
        if (nav and nav.phase in ('ARRIVED', 'CANCELED')
                and nav.request_id == value.request_id
                and nav.stamp_ns >= value.stamp_ns):
            return self.tick(now_ns=now_ns)
        # Compare against the phase transition, not later heartbeat timestamps:
        # a newer conversation during an existing trip must still be answered.
        transition = self._navigation_transition
        if (value.reason in ('CLARIFY', 'UNSUPPORTED') and transition
                and transition.phase in ('NAVIGATING', 'ARRIVED', 'CANCELED')
                and transition.stamp_ns >= value.stamp_ns):
            return self.tick(now_ns=now_ns)
        self._notice_seen[(value.session_id, value.request_id)] = value.stamp_ns
        while len(self._notice_seen) > 64:
            del self._notice_seen[next(iter(self._notice_seen))]
        self.invalidate_wording()
        self._notice_stamp_ns = value.stamp_ns
        self._notice = value
        return self.tick(now_ns=now_ns)

    def tick(self, *, now_ns: int) -> Caption | None:
        if self._active and now_ns >= self._active[1]:
            self._active = None
        nav = self._navigation
        nav_fresh = bool(nav and self._valid(
            nav.stamp_ns, now_ns, self._navigation_freshness_ns, self._navigation_clock_skew_ns,
        ))
        fault = bool(nav_fresh and self._fault(nav))

        if fault:
            identity = (nav.phase, nav.destination_id, nav.request_id, nav.error_code)
            if identity != self._fault_identity:
                self._fault_identity = identity
            deadline = self._fault_deadline or self._navigation_deadline(nav, now_ns)
            if now_ns < deadline:
                return self._show('fault', deadline, format_navigation(nav), '', '', now_ns)
            self._active = None
            self._scene_waiting = None
            return self._clear(now_ns)

        notice = self._notice
        if notice and now_ns < notice.stamp_ns + self._max_ttl_ns:
            deadline = notice.stamp_ns + self._max_ttl_ns
            return self._show('notice', deadline, notice.text, notice.request_id, '', now_ns)
        if notice:
            self._notice = None

        if self._navigation_event:
            event, deadline, text = self._navigation_event
            if now_ns < deadline and now_ns - event.stamp_ns < self._navigation_freshness_ns:
                self._navigation_event = None
                return self._show('navigation', deadline, text, event.request_id, '', now_ns)
            self._navigation_event = None
            if self._active and self._active[0] in ('navigation', 'notice'):
                self._active = None
                self._last_emitted = None
                self._cleared = True

        if self._active and now_ns < self._active[1]:
            if self._active[0] == 'scene' and self._scene_waiting:
                source, _ = self._scene_waiting
                if now_ns - source.stamp_ns >= self._scene_freshness_ns:
                    self._scene_waiting = None
            return self._emit(now_ns)

        if self._scene_waiting:
            source, text = self._scene_waiting
            fresh_until = source.stamp_ns + self._scene_freshness_ns
            if now_ns < fresh_until and self._scene and self._normalize(self._scene.description) == text:
                self._scene_waiting = None
                deadline = min(now_ns + self._max_ttl_ns, fresh_until)
                self._last_scene_shown_text = text
                self._displayed_scene_text = text
                return self._show('scene', deadline, text, '', source.observation_id, now_ns)
            self._scene_waiting = None
        scene = self._scene
        text = self._normalize(scene.description) if scene else ''
        if scene and text and text != self._last_scene_shown_text:
            fresh_until = scene.stamp_ns + self._scene_freshness_ns
            if now_ns < fresh_until:
                deadline = min(now_ns + self._max_ttl_ns, fresh_until)
                self._last_scene_shown_text = text
                self._displayed_scene_text = text
                return self._show('scene', deadline, text, '', scene.observation_id, now_ns)
        return self._clear(now_ns)

    def _navigation_text(self, value: NavigationSnapshot,
                         previous: NavigationSnapshot | None) -> str:
        if value.phase == 'HOME':
            if previous is None:
                return 'พร้อมนำทางครับ'
            return 'กลับถึงจุดรอแล้วครับ' if previous.phase == 'RETURNING_HOME' else ''
        return format_navigation(value)

    def _navigation_deadline(self, value: NavigationSnapshot, now_ns: int) -> int:
        # Retain source ordering; a future source must not extend the display TTL.
        return min(value.stamp_ns, now_ns) + min(
            self._max_ttl_ns, self._navigation_freshness_ns,
        )

    @staticmethod
    def _fault(value: NavigationSnapshot) -> bool:
        return value.error_code != 0 or value.phase not in (
            'READY', 'HOME', 'ARRIVED', 'NAVIGATING', 'RETURNING_HOME', 'CANCELED',
        )

    def _show(self, kind: str, deadline: int, text: str, request_id: str,
              observation_id: str, now_ns: int) -> Caption | None:
        identity = (kind, deadline, request_id, observation_id)
        if not self._active or (self._active[0], self._active[1], *self._active[3:]) != identity:
            self._generation += 1
            self._active = (kind, deadline, text, request_id, observation_id)
        return self._emit(now_ns)

    def invalidate_wording(self) -> None:
        """Invalidate outstanding wording without extending or clearing captions."""
        self._generation += 1

    def wording_event(self, *, now_ns: int) -> WordingEvent | None:
        """Expose only the currently visible eligible event, never private state."""
        if not self._active or now_ns >= self._active[1]:
            return None
        kind, deadline, text, request, _ = self._active
        if kind == 'navigation' and self._navigation and not self._fault(self._navigation):
            nav = self._navigation
            return WordingEvent(self._generation, deadline, kind, nav.phase,
                                nav.destination_id, request, '', text)
        if kind == 'notice' and self._notice and self._notice.reason in ('CLARIFY', 'UNSUPPORTED'):
            notice = self._notice
            return WordingEvent(self._generation, deadline, kind, notice.reason,
                                '', request, notice.session_id, text)
        return None

    def apply_wording(self, event: WordingEvent, text: str, *, now_ns: int) -> Caption | None:
        """Replace the same visible event once, retaining its expiry and metadata."""
        if (self.wording_event(now_ns=now_ns) != event or text == event.fallback
                or self._worded_generation == event.generation):
            return None
        self._worded_generation = event.generation
        kind, deadline, _, request, observation = self._active
        self._active = (kind, deadline, text, request, observation)
        return self._emit(now_ns)

    def _emit(self, now_ns: int) -> Caption | None:
        kind, deadline, text, request_id, observation_id = self._active
        key = (kind, deadline, text, request_id, observation_id)
        if key == self._last_emitted:
            return None
        self._last_emitted = key
        self._cleared = False
        return Caption(now_ns, text, max(0, deadline - now_ns), request_id, observation_id)

    def _clear(self, now_ns: int) -> Caption | None:
        if self._cleared:
            return None
        self._cleared = True
        self._last_emitted = None
        return Caption(now_ns, '', 0)

    @staticmethod
    def _valid(stamp_ns: int, now_ns: int, freshness_ns: int,
               clock_skew_ns: int = 0) -> bool:
        return 0 < stamp_ns <= now_ns + clock_skew_ns and now_ns - stamp_ns < freshness_ns

    @staticmethod
    def _normalize(text: str) -> str:
        return re.sub(r'\s+', ' ', text).strip()
