import sys
import threading

from ai_interfaces.msg import HighLevel
import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class InputNode(Node):

    def __init__(self):
        super().__init__('agent_input_node')

        self.input_publisher = self.create_publisher(
            String,
            '/agent/input',
            10,
        )

        self.output_subscription = self.create_subscription(
            HighLevel,
            '/agent/output',
            self.handle_output,
            10,
        )

        # ให้ ROS spin อยู่บน main thread ขณะที่ input() รออยู่ในอีก thread
        self.input_thread = threading.Thread(
            target=self.read_terminal,
            daemon=True,
        )
        self.input_thread.start()

    def read_terminal(self) -> None:
        while rclpy.ok():
            try:
                user_input = input(
                    'กรอกคำสั่ง เช่น "ไปห้องครัว" (/quit เพื่อออก): '
                ).strip()
            except UnicodeDecodeError as error:
                self.get_logger().error(
                    f'Cannot decode terminal input as '
                    f'{sys.stdin.encoding}: {error}. '
                    'Please configure the terminal to use UTF-8.'
                )
                continue
            except EOFError:
                rclpy.shutdown()
                return

            if user_input == '/quit':
                rclpy.shutdown()
                return

            if not user_input:
                continue

            msg = String()
            msg.data = user_input
            self.input_publisher.publish(msg)

            self.get_logger().info(
                f'Published input: {user_input}'
            )

    def handle_output(self, msg: HighLevel) -> None:
        print(
            f'\nAgent command: {msg.command}, '
            f'destination: {msg.destination}',
            flush=True,
        )


def main(args=None):
    rclpy.init(args=args)
    node = InputNode()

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
