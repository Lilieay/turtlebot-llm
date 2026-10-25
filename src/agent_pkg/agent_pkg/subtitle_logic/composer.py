"""Compose captions from fresh Robot state and source image descriptions."""

from agent_pkg.subtitle_logic.formatting import format_navigation
from agent_pkg.subtitle_logic.models import (
    Caption, NavigationSnapshot, RequestNotice, SceneSnapshot,
)


class SubtitleComposer:
    """Own the latest accepted sources and deduplicate by visible identity."""

    def __init__(
        self, *, navigation_freshness_ns: int,
        scene_freshness_ns: int, max_ttl_ns: int,
    ) -> None:
        """Set independent source freshness and maximum display duration."""
        for value in (navigation_freshness_ns, scene_freshness_ns, max_ttl_ns):
            if type(value) is not int or value <= 0:
                raise ValueError('subtitle durations must be positive integer nanoseconds')
        self._navigation_freshness_ns = navigation_freshness_ns
        self._scene_freshness_ns = scene_freshness_ns
        self._max_ttl_ns = max_ttl_ns
        self._navigation: NavigationSnapshot | None = None
        self._scene: SceneSnapshot | None = None
        self._notice: RequestNotice | None = None
        self._last_key: tuple[str, str, str] | None = None

    def update_navigation(
        self, value: NavigationSnapshot, *, now_ns: int,
    ) -> Caption | None:
        """Accept only fresh, strictly advancing Robot source timestamps."""
        if (
            0 < value.stamp_ns <= now_ns
            and now_ns - value.stamp_ns < self._navigation_freshness_ns
            and (self._navigation is None or value.stamp_ns > self._navigation.stamp_ns)
        ):
            self._navigation = value
        return self.tick(now_ns=now_ns)

    def update_scene(self, value: SceneSnapshot, *, now_ns: int) -> Caption | None:
        """Accept only fresh, strictly advancing source image timestamps."""
        if (
            0 < value.stamp_ns <= now_ns
            and now_ns - value.stamp_ns < self._scene_freshness_ns
            and (self._scene is None or value.stamp_ns > self._scene.stamp_ns)
        ):
            self._scene = value
        return self.tick(now_ns=now_ns)

    def update_notice(self, value: RequestNotice, *, now_ns: int) -> Caption | None:
        """Accept one fresh notice without renewing duplicate notice age."""
        age_ns = now_ns - value.stamp_ns
        if not (0 < value.stamp_ns <= now_ns and 0 <= age_ns < self._max_ttl_ns):
            return self.tick(now_ns=now_ns)
        current = self._notice
        if current is not None and value.stamp_ns < current.stamp_ns:
            return self.tick(now_ns=now_ns)
        if (
            current is not None
            and current.request_id == value.request_id
            and current.text == value.text
        ):
            return self.tick(now_ns=now_ns)
        if current != value:
            self._notice = value
        return self.tick(now_ns=now_ns)

    def tick(self, *, now_ns: int) -> Caption | None:
        """Return a caption only when text changes, including one final clear."""
        caption = self._compose(now_ns=now_ns)
        if not caption.text and self._last_key is None:
            return None
        key = (caption.text, caption.request_id, caption.observation_id)
        if key == self._last_key:
            return None
        self._last_key = key
        return caption

    def _compose(self, *, now_ns: int) -> Caption:
        navigation = self._navigation
        navigation_is_fresh = (
            navigation is not None
            and 0 <= now_ns - navigation.stamp_ns < self._navigation_freshness_ns
        )
        if navigation_is_fresh and self._navigation_is_fault(navigation):
            self._notice = None
        parts = []
        fault = False
        remaining = [self._max_ttl_ns]
        request_id = ''
        observation_id = ''
        if navigation is not None:
            age_ns = now_ns - navigation.stamp_ns
            if 0 <= age_ns < self._navigation_freshness_ns:
                fault = self._navigation_is_fault(navigation)
                parts.append(format_navigation(navigation))
                remaining.append(self._navigation_freshness_ns - age_ns)
                request_id = navigation.request_id
        scene = self._scene
        if scene is not None:
            age_ns = now_ns - scene.stamp_ns
            if 0 <= age_ns < self._scene_freshness_ns and scene.description.strip():
                parts.append(scene.description.strip())
                remaining.append(self._scene_freshness_ns - age_ns)
                observation_id = scene.observation_id
        notice = self._notice
        if (
            notice is not None
            and 0 <= now_ns - notice.stamp_ns < self._max_ttl_ns
            and not fault
        ):
            ttl = self._max_ttl_ns - (now_ns - notice.stamp_ns)
            return Caption(now_ns, notice.text, ttl, request_id=notice.request_id)
        text = ' · '.join(parts)
        return Caption(
            stamp_ns=now_ns, text=text, ttl_ns=min(remaining) if text else 0,
            request_id=request_id, observation_id=observation_id,
        )

    @staticmethod
    def _navigation_is_fault(navigation: NavigationSnapshot) -> bool:
        """Return whether fresh navigation state must outrank a request notice."""
        return navigation.error_code != 0 or navigation.phase not in (
            'READY', 'HOME', 'ARRIVED', 'NAVIGATING', 'RETURNING_HOME',
        )
