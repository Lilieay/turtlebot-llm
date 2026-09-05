import json

from ai_interfaces.msg import HighLevel
import rclpy
from rclpy.node import Node
from std_msgs.msg import String

from agent_pkg.groq_model import GroqModel


def normalize_command(raw_response: str) -> tuple[str, str]:
    """Validate the LLM response and return command message fields."""
    json_start = raw_response.find('{')
    json_end = raw_response.rfind('}')

    if json_start == -1 or json_end == -1:
        raise ValueError('LLM response does not contain a JSON object')

    payload = json.loads(raw_response[json_start:json_end + 1])

    action = str(payload.get('action', '')).upper()
    destination = payload.get('destination')

    if action not in {'GO_TO', 'STOP', 'WAIT'}:
        raise ValueError(f'Unsupported action: {action}')

    if action == 'GO_TO':
        if not isinstance(destination, str) or not destination.strip():
            raise ValueError('GO_TO requires a destination')

        destination = destination.strip()
    else:
        destination = None

    return action, destination or ''


class AgentNode(Node):

    def __init__(self):
        super().__init__('agent_node')
        self.model = GroqModel()

        self.input_subscription = self.create_subscription(
            String,
            '/agent/input',
            self.handle_input,
            10,
        )

        self.output_publisher = self.create_publisher(
            HighLevel,
            '/agent/output',
            10,
        )

        self.get_logger().info('Agent is waiting on /agent/input')

    def handle_input(self, msg: String) -> None:
        user_input = msg.data.strip()

        if not user_input:
            self.get_logger().warning('Ignoring empty input')
            return

        self.get_logger().info(f'Received input: {user_input}')

        try:
            raw_response = self.model.generate(user_input)
            command, destination = normalize_command(raw_response)

        except Exception as error:
            self.get_logger().error(f'Agent request failed: {error}')
            command = 'WAIT'
            destination = ''

        output_msg = HighLevel()
        output_msg.command = command
        output_msg.destination = destination
        self.output_publisher.publish(output_msg)

        self.get_logger().info(
            f'Published command: {command}, destination: {destination}'
        )


def main(args=None):
    rclpy.init(args=args)
    node = AgentNode()

    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()

        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
