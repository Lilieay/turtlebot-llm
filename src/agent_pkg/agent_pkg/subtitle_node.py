"""Bridge Robot state and VLM scene messages to VR subtitles."""

import math

from agent_pkg.catalog.settings import (
    INTENT_RESULT_TOPIC, NAVIGATION_STATE_TOPIC, POLL_INTERVAL_SEC, SCENE_TOPIC,
    SUBTITLE_MAX_TTL_SEC, SUBTITLE_NAVIGATION_FRESHNESS_SEC,
    SUBTITLE_SCENE_FRESHNESS_SEC, SUBTITLE_TOPIC,
)
from agent_pkg.catalog.subtitles import REQUEST_FAILURE_MESSAGES
from agent_pkg.intent_logic.policy import NANOSECONDS, timestamp_ns
from agent_pkg.subtitle_logic.composer import SubtitleComposer
from agent_pkg.subtitle_logic.models import (
    NavigationSnapshot, RequestNotice, SceneSnapshot,
)
from ai_interfaces.msg import IntentResult, NavigationState, SceneObservation, Subtitle
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node


class SubtitleNode(Node):
    """Keep ROS conversion at the boundary and composition in one owner."""

    def __init__(self, **node_kwargs) -> None:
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
        self._timer = self.create_timer(POLL_INTERVAL_SEC, self._on_timer)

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
        return SubtitleComposer(
            navigation_freshness_ns=durations['subtitle_navigation_freshness_sec'],
            scene_freshness_ns=durations['subtitle_scene_freshness_sec'],
            max_ttl_ns=durations['subtitle_max_ttl_sec'],
        )

    def _on_navigation(self, message):
        try:
            stamp_ns = timestamp_ns(message.stamp)
        except ValueError:
            self.get_logger().warning('Ignored navigation with invalid source timestamp')
            return
        caption = self.composer.update_navigation(NavigationSnapshot(
            stamp_ns=stamp_ns, phase=message.phase,
            destination_id=message.destination_id, request_id=message.request_id,
            error_code=message.error_code,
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

    def _on_intent_result(self, message):
        code = message.error_code
        if (
            message.status != IntentResult.FAILED
            or code not in REQUEST_FAILURE_MESSAGES
        ):
            return
        try:
            stamp_ns = timestamp_ns(message.stamp)
        except ValueError:
            self.get_logger().warning('Ignored intent notice with invalid timestamp')
            return
        caption = self.composer.update_notice(RequestNotice(
            stamp_ns=stamp_ns, request_id=message.request_id,
            text=REQUEST_FAILURE_MESSAGES[code],
        ), now_ns=self.get_clock().now().nanoseconds)
        self._publish(caption)

    def _on_timer(self):
        self._publish(self.composer.tick(now_ns=self.get_clock().now().nanoseconds))

    def _publish(self, caption):
        if caption is None:
            return
        message = Subtitle()
        message.stamp.sec, message.stamp.nanosec = divmod(caption.stamp_ns, NANOSECONDS)
        message.ttl.sec, message.ttl.nanosec = divmod(caption.ttl_ns, NANOSECONDS)
        message.text = caption.text
        message.request_id = caption.request_id
        message.observation_id = caption.observation_id
        self._publisher.publish(message)
        if caption.text:
            self.get_logger().info(f'Subtitle: {caption.text}')
        else:
            self.get_logger().info('Subtitle cleared')


def main(args=None) -> None:
    """Run all composer access in the default single-threaded executor."""
    rclpy.init(args=args)
    node = None
    try:
        node = SubtitleNode()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
