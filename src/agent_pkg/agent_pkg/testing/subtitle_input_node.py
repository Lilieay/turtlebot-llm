"""Publish interactive Robot and VLM samples over WebSocket without Robot Actions."""

from uuid import uuid4

from agent_pkg.catalog.destinations import CATALOG
from agent_pkg.catalog.settings import NAVIGATION_STATE_TOPIC, SCENE_TOPIC
from agent_pkg.catalog.subtitles import NAVIGATION_PHRASES
from agent_pkg.intent_logic.policy import NANOSECONDS
from ai_interfaces import ws_node
from ai_interfaces.msg import NavigationState, SceneObservation
from ai_interfaces.types import ExternalShutdownException
from ai_interfaces.ws_node import WsNode

HELP = (
    '/nav NAVIGATING A | /nav ARRIVED B | '
    '/nav RETURNING_HOME | /nav HOME | /old TEXT | /help | /quit\n'
    'Other text publishes a fresh scene. Each command publishes once; '
    'subtitles expire unless you send fresh data.'
)


class SubtitleInputNode(WsNode):
    """Send local test observations, with no background Robot heartbeat."""

    def __init__(self, **node_kwargs):
        """Create the two official source publishers."""
        super().__init__('subtitle_input_node', **node_kwargs)
        self._navigation_publisher = self.create_publisher(
            NavigationState, NAVIGATION_STATE_TOPIC, 10,
        )
        self._scene_publisher = self.create_publisher(SceneObservation, SCENE_TOPIC, 10)
        self.get_logger().info(
            f'Subtitle input connected to {self._ws_url}.\n{HELP}'
        )

    def publish_navigation(self, phase: str, destination_id: str = '') -> bool:
        """Publish a known phase and destination once, with a fresh stamp."""
        if phase not in NAVIGATION_PHRASES:
            self.get_logger().warning(f'Unknown navigation phase: {phase}')
            return False
        known_destinations = {booth.robot_id for booth in CATALOG} | {'start'}
        if destination_id and destination_id not in known_destinations:
            self.get_logger().warning(f'Unknown destination: {destination_id}')
            return False
        if phase in ('NAVIGATING', 'ARRIVED') and not destination_id:
            self.get_logger().warning(f'{phase} requires a destination ID')
            return False
        if phase not in ('NAVIGATING', 'ARRIVED', 'RETURNING_HOME') and destination_id:
            self.get_logger().warning(f'{phase} does not use a destination ID')
            return False
        message = NavigationState()
        message.stamp = self.get_clock().now().to_msg()
        message.phase = phase
        message.destination_id = destination_id
        if phase in ('NAVIGATING', 'ARRIVED', 'RETURNING_HOME', 'CANCELED', 'FAILED'):
            message.request_id = str(uuid4())
        message.ready_for_goal = phase in ('READY', 'HOME')
        message.distance_remaining_m = -1.0
        self._navigation_publisher.publish(message)
        self.get_logger().info(
            f'Locally published {phase} on {self._navigation_publisher.topic_name}; '
            'delivery is not confirmed.'
        )
        return True

    def publish_scene(self, text: str, *, old: bool = False) -> bool:
        """Publish one description with fresh or deliberately old capture time."""
        if not text.strip():
            return False
        now_ns = self.get_clock().now().nanoseconds
        capture_ns = now_ns - 30 * NANOSECONDS if old else now_ns
        if capture_ns <= 0:
            self.get_logger().warning('Clock cannot represent this capture timestamp')
            return False
        message = SceneObservation()
        message.header.stamp.sec, message.header.stamp.nanosec = divmod(
            capture_ns, NANOSECONDS,
        )
        message.header.frame_id = 'mock_camera'
        message.observation_id = str(uuid4())
        message.generated_at.sec, message.generated_at.nanosec = divmod(now_ns, NANOSECONDS)
        message.description = text
        self._scene_publisher.publish(message)
        self.get_logger().info(
            f'Locally published scene {message.observation_id} '
            f'on {self._scene_publisher.topic_name}; delivery is not confirmed.'
        )
        return True

    def handle_line(self, text: str) -> bool:
        """Parse one command and return false only when asked to quit."""
        if not text.strip():
            return True
        if not text.startswith('/'):
            self.publish_scene(text)
            return True
        command, *arguments = text.split()
        if command == '/quit' and not arguments:
            return False
        if command == '/help' and not arguments:
            self.get_logger().info(HELP)
        elif command == '/nav' and 1 <= len(arguments) <= 2:
            self.publish_navigation(*arguments)
        elif command == '/old' and arguments:
            self.publish_scene(text.split(maxsplit=1)[1], old=True)
        else:
            self.get_logger().warning('Invalid command. Use /help for examples.')
        return True


def main(args=None):
    """Read UTF-8 commands until EOF, Ctrl+C, /quit, or WebSocket shutdown."""
    ws_node.init(args=args)
    node = None
    try:
        node = SubtitleInputNode()
        while ws_node.ok(context=node.context):
            try:
                text = input('ซับ > ')
                text.encode('utf-8')
            except UnicodeError:
                node.get_logger().warning(
                    'Invalid UTF-8 input; line not sent. Check the terminal '
                    'UTF-8 encoding before restarting.'
                )
                continue
            if not node.handle_line(text):
                break
    except (EOFError, KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if ws_node.ok():
            ws_node.shutdown()


if __name__ == '__main__':
    main()
