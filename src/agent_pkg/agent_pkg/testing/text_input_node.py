"""Publish typed requests without running the intent pipeline."""

import time
from uuid import uuid4

from agent_pkg.catalog.settings import TEXT_REQUEST_VALID_FOR_SEC, USER_REQUEST_TOPIC
from ai_interfaces.msg import UserRequest
import rclpy
from rclpy.duration import Duration
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node


class TextInputNode(Node):
    """Send one request per nonblank line to the official input topic."""

    def __init__(self, **node_kwargs):
        """Create the request publisher without starting any pipeline nodes."""
        super().__init__('text_input_node', **node_kwargs)
        self._publisher = self.create_publisher(
            UserRequest, USER_REQUEST_TOPIC, 10,
        )
        self.get_logger().info(
            f'Text input publishes to {self._publisher.topic_name} '
            f'in ROS domain {self.context.get_domain_id()}.'
        )

    def publish_text(self, text) -> bool:
        """Wait briefly for a receiver and report local publication only."""
        if not text.strip():
            return False
        discovery_deadline = time.monotonic() + 5.0
        while (
            rclpy.ok(context=self.context)
            and self._publisher.get_subscription_count() == 0
            and time.monotonic() < discovery_deadline
        ):
            time.sleep(0.1)
        if (
            not rclpy.ok(context=self.context)
            or self._publisher.get_subscription_count() == 0
        ):
            self.get_logger().warning(
                f'No subscriber on {self._publisher.topic_name} in ROS domain '
                f'{self.context.get_domain_id()}; text not sent. '
                'Start intent_node in the same domain and check ROS remapping.'
            )
            return False
        request = UserRequest()
        request.request_id = str(uuid4())
        request.session_id = 'mock-session-metadata-only'
        request.text = text
        request.valid_until = (
            self.get_clock().now() + Duration(seconds=TEXT_REQUEST_VALID_FOR_SEC)
        ).to_msg()
        self._publisher.publish(request)
        self.get_logger().info(
            f'Published {request.request_id} on {self._publisher.topic_name}; '
            f'check intent_node for Received request {request.request_id}.'
        )
        return True


def main(args=None):
    """Read repeated lines until EOF, Ctrl+C, or ROS shutdown."""
    rclpy.init(args=args)
    node = None
    try:
        node = TextInputNode()
        while rclpy.ok(context=node.context):
            try:
                text = input('ข้อความ > ')
                text.encode('utf-8')
            except UnicodeError:
                node.get_logger().warning(
                    'Invalid UTF-8 input; line not sent. Check the terminal '
                    'UTF-8 locale and run `stty iutf8` before restarting.'
                )
                continue
            if text.strip():
                node.publish_text(text)
    except (EOFError, KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
