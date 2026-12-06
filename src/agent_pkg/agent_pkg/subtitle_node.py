"""Bridge Robot state and VLM scene messages to VR subtitles over WebSocket."""

import argparse
import math
import re

from agent_pkg.catalog.settings import (
    INTENT_RESULT_TOPIC, NAVIGATION_STATE_TOPIC, POLL_INTERVAL_SEC, SCENE_TOPIC,
    SUBTITLE_MAX_TTL_SEC, SUBTITLE_NAVIGATION_CLOCK_SKEW_SEC, SUBTITLE_NAVIGATION_FRESHNESS_SEC,
    SUBTITLE_SCENE_FRESHNESS_SEC, SUBTITLE_TOPIC, USER_REQUEST_TOPIC,
)
from agent_pkg.catalog.subtitles import (
    DIALOGUE_FALLBACK_MESSAGES, FRIENDLY_DIALOGUE_FALLBACK, REQUEST_FAILURE_MESSAGES,
)
from agent_pkg.intent_logic.policy import NANOSECONDS, timestamp_ns
from agent_pkg.subtitle_logic.composer import SubtitleComposer
from agent_pkg.subtitle_logic.dialogue import MAX_INPUT_LENGTH, RequestContexts, WordingJob
from agent_pkg.subtitle_logic.models import (
    Caption, NavigationSnapshot, RequestNotice, SceneSnapshot,
)
from agent_pkg.subtitle_logic.provider import SubtitleModel
from agent_pkg.subtitle_logic.worker import WordingWorker
from ai_interfaces import ws_node
from ai_interfaces.msg import IntentResult, NavigationState, SceneObservation, Subtitle, UserRequest
from ai_interfaces.types import ExternalShutdownException, Parameter, SetParametersResult
from ai_interfaces.ws_node import WsNode


class SubtitleNode(WsNode):
    """Keep WebSocket conversion at the boundary and composition in one owner."""

    def __init__(self, *, subtitle_model=None, **node_kwargs) -> None:
        """Create the composer, subscriptions, publisher, and expiry timer."""
        super().__init__('subtitle_node', **node_kwargs)
        self.composer = self._create_composer()
        self._publisher = self.create_publisher(Subtitle, SUBTITLE_TOPIC, 10)
        self._navigation_subscription = self.create_subscription(
            NavigationState, NAVIGATION_STATE_TOPIC, self._on_navigation, 10,
        )
        self._scene_subscription = self.create_subscription(
            SceneObservation, SCENE_TOPIC, self._on_scene, 10,
        )
        self._intent_subscription = self.create_subscription(
            IntentResult, INTENT_RESULT_TOPIC, self._on_intent_result, 10,
        )
        self._subtitle_mode = self.declare_parameter('subtitle_mode', 'standard').value
        if self._subtitle_mode not in ('standard', 'friendly'):
            raise ValueError('subtitle_mode must be standard or friendly')
        self.add_on_set_parameters_callback(self._validate_mode)
        self._contexts = RequestContexts()
        self._scheduled_generation = None
        self._deferred_caption = None
        self._worker = WordingWorker(subtitle_model if subtitle_model is not None else SubtitleModel())
        self._user_subscription = self.create_subscription(
            UserRequest, USER_REQUEST_TOPIC, self._on_user_request, 10,
        )
        self._timer = self.create_timer(POLL_INTERVAL_SEC, self._on_timer)

    def _validate_mode(self, parameters):
        for parameter in parameters:
            if parameter.name == 'subtitle_mode' and parameter.value not in ('standard', 'friendly'):
                return SetParametersResult(successful=False, reason='Use standard or friendly')
        return SetParametersResult(successful=True)

    def _sync_mode(self):
        mode = self.get_parameter('subtitle_mode').value
        if mode != self._subtitle_mode:
            self._subtitle_mode = mode
            self._invalidate_wording()

    def _create_composer(self) -> SubtitleComposer:
        durations = {}
        for name, default in (
            ('subtitle_navigation_freshness_sec', SUBTITLE_NAVIGATION_FRESHNESS_SEC),
            ('subtitle_scene_freshness_sec', SUBTITLE_SCENE_FRESHNESS_SEC),
            ('subtitle_max_ttl_sec', SUBTITLE_MAX_TTL_SEC),
        ):
            value = self.declare_parameter(name, default).value
            if (
                isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value <= 0
                or not math.isfinite(value * NANOSECONDS)
                or int(value * NANOSECONDS) <= 0
            ):
                raise ValueError(f'{name} must be finite and positive')
            durations[name] = int(value * NANOSECONDS)
        self._notice_freshness_ns = durations['subtitle_max_ttl_sec']
        skew = self.declare_parameter(
            'subtitle_navigation_clock_skew_sec', SUBTITLE_NAVIGATION_CLOCK_SKEW_SEC,
        ).value
        if (isinstance(skew, bool) or not isinstance(skew, (int, float))
                or not math.isfinite(skew) or skew < 0
                or not math.isfinite(skew * NANOSECONDS)):
            raise ValueError('subtitle_navigation_clock_skew_sec must be finite and nonnegative')
        return SubtitleComposer(
            navigation_freshness_ns=durations['subtitle_navigation_freshness_sec'],
            scene_freshness_ns=durations['subtitle_scene_freshness_sec'],
            max_ttl_ns=durations['subtitle_max_ttl_sec'],
            navigation_clock_skew_ns=int(skew * NANOSECONDS),
        )

    def _on_navigation(self, message):
        try:
            stamp_ns = timestamp_ns(message.stamp)
        except ValueError:
            self.get_logger().warning('Ignored navigation with invalid source timestamp')
            return
        now = self.get_clock().now().nanoseconds
        user_text = self._contexts.navigation_text(
            message.request_id, message.destination_id, now,
        )
        return_to_start = bool(re.fullmatch(
            r'\s*(?:ช่วย\s*)?(?:พา\s*)?กลับ\s*(?:ไป\s*)?'
            r'(?:จุดเริ่มต้น|start)\s*(?:ครับ|ค่ะ|หน่อย|ด้วย)?\s*', user_text, re.I,
        ))
        caption = self.composer.update_navigation(NavigationSnapshot(
            stamp_ns=stamp_ns, phase=message.phase,
            destination_id=message.destination_id, request_id=message.request_id,
            error_code=message.error_code, return_to_start=return_to_start,
        ), now_ns=self.get_clock().now().nanoseconds)
        self._publish(caption)

    def _on_scene(self, message):
        try:
            stamp_ns = timestamp_ns(message.header.stamp)
        except ValueError:
            self.get_logger().warning('Ignored scene with invalid capture timestamp')
            return
        caption = self.composer.update_scene(SceneSnapshot(
            stamp_ns=stamp_ns, description=message.description,
            observation_id=message.observation_id,
        ), now_ns=self.get_clock().now().nanoseconds)
        self._publish(caption)

    def _invalidate_wording(self):
        self._deferred_caption = None
        self.composer.invalidate_wording()
        self._worker.invalidate()
        event = self.composer.wording_event(now_ns=self.get_clock().now().nanoseconds)
        self._scheduled_generation = event.generation if event else None

    def _on_user_request(self, message):
        now = self.get_clock().now().nanoseconds
        new = self._contexts.put(message.session_id, message.request_id, now,
                                 text=message.text[:MAX_INPUT_LENGTH])
        if new:
            self._invalidate_wording()

    def _on_intent_result(self, message):
        self._sync_mode()
        try:
            stamp_ns = timestamp_ns(message.stamp)
        except ValueError:
            self.get_logger().warning('Ignored intent notice with invalid timestamp')
            return
        now = self.get_clock().now().nanoseconds
        # Context must obey the same source freshness bound as dialogue notices.
        if not 0 < stamp_ns <= now or now - stamp_ns >= self._notice_freshness_ns:
            return
        statuses = {IntentResult.NAVIGATE: 'NAVIGATE', IntentResult.CLARIFY: 'CLARIFY',
                    IntentResult.UNSUPPORTED: 'UNSUPPORTED', IntentResult.FAILED: 'FAILED'}
        status = statuses.get(message.status)
        if status is None:
            return
        new = self._contexts.put(message.session_id, message.request_id, now,
                                 status=status, destination=message.destination_id)
        if new:
            self._invalidate_wording()
        if status == 'NAVIGATE':
            return
        if status == 'FAILED':
            text = REQUEST_FAILURE_MESSAGES.get(message.error_code)
            if text is None:
                return
        else:
            text = (FRIENDLY_DIALOGUE_FALLBACK
                    if self._subtitle_mode == 'friendly' and status == 'UNSUPPORTED'
                    else DIALOGUE_FALLBACK_MESSAGES[status])
        caption = self.composer.update_notice(RequestNotice(
            stamp_ns=stamp_ns, request_id=message.request_id, text=text,
            session_id=message.session_id, reason=status,
        ), now_ns=now)
        self._publish(caption)

    def _on_timer(self):
        self._sync_mode()
        now = self.get_clock().now().nanoseconds
        self._contexts.expire(now)
        self._publish(self.composer.tick(now_ns=now))
        result = self._worker.take()
        if result is not None:
            event, text = result
            pending = self._deferred_caption
            matching_pending = pending and pending[0] == event
            if matching_pending:
                self._deferred_caption = None
            current = self.composer.wording_event(now_ns=now) == event
            if matching_pending and current and (not text or text == event.fallback):
                fallback = pending[1]
                self._emit_caption(Caption(now, fallback.text, event.deadline_ns - now,
                                           fallback.request_id, fallback.observation_id))
            elif text:
                generated = self.composer.apply_wording(event, text, now_ns=now)
                if generated is not None:
                    self._emit_caption(generated)

    def destroy_node(self):
        if hasattr(self, '_worker'):
            self.composer.invalidate_wording()
            self._worker.close()
        return super().destroy_node()

    def _schedule_wording(self):
        now = self.get_clock().now().nanoseconds
        event = self.composer.wording_event(now_ns=now)
        if event is None or (self._subtitle_mode == 'friendly' and event.kind == 'navigation'):
            self._worker.invalidate()
            return
        if event.generation != self._scheduled_generation:
            self._scheduled_generation = event.generation
            self._worker.submit(WordingJob(event, self._contexts.text(event, now), self._subtitle_mode))

    def _publish(self, caption):
        self._schedule_wording()
        if caption is None:
            return
        event = self.composer.wording_event(now_ns=self.get_clock().now().nanoseconds)
        if self._deferred_caption and (event is None or event != self._deferred_caption[0]):
            self._deferred_caption = None
        if (self._subtitle_mode == 'friendly' and event and event.kind == 'notice'
                and caption.text == event.fallback):
            self._deferred_caption = (event, caption)
            return
        self._emit_caption(caption)

    def _emit_caption(self, caption):
        message = Subtitle()
        message.stamp.sec, message.stamp.nanosec = divmod(caption.stamp_ns, NANOSECONDS)
        message.ttl.sec, message.ttl.nanosec = divmod(caption.ttl_ns, NANOSECONDS)
        message.text = caption.text
        message.request_id = caption.request_id
        message.observation_id = caption.observation_id
        self._publisher.publish(message)
        if caption.text:
            self.get_logger().info('Subtitle updated')
        else:
            self.get_logger().info('Subtitle cleared')


def main(args=None) -> None:
    """Run all composer access in the single-threaded WebSocket executor."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--subtitle-mode', default=None)
    known, remaining = parser.parse_known_args(args)
    overrides = []
    if known.subtitle_mode is not None:
        overrides.append(Parameter('subtitle_mode', known.subtitle_mode))
    ws_node.init(args=remaining)
    node = None
    try:
        node = SubtitleNode(parameter_overrides=overrides or None)
        ws_node.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if ws_node.ok():
            ws_node.shutdown()


if __name__ == '__main__':
    main()
