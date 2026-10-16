"""Compose captions from fresh Robot state and source image descriptions."""

from agent_pkg.subtitle_logic.formatting import format_navigation
from agent_pkg.subtitle_logic.models import Caption, NavigationSnapshot, SceneSnapshot


class SubtitleComposer:
    """Own the latest accepted sources and strictly deduplicate caption text."""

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
        self._last_text = ''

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

    def tick(self, *, now_ns: int) -> Caption | None:
        """Return a caption only when text changes, including one final clear."""
        caption = self._compose(now_ns=now_ns)
        if caption.text == self._last_text:
            return None
        self._last_text = caption.text
        return caption

    def _compose(self, *, now_ns: int) -> Caption:
        parts = []
        remaining = [self._max_ttl_ns]
        request_id = ''
        observation_id = ''
        navigation = self._navigation
        if navigation is not None:
            age_ns = now_ns - navigation.stamp_ns
            if 0 <= age_ns < self._navigation_freshness_ns:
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
        text = ' · '.join(parts)
        return Caption(
            stamp_ns=now_ns, text=text, ttl_ns=min(remaining) if text else 0,
            request_id=request_id, observation_id=observation_id,
        )
