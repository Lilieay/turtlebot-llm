"""Defaults shared by the intent model, ROS bridge, and evaluation CLI."""

USER_REQUEST_TOPIC = '/guide/user_request'
NAVIGATION_STATE_TOPIC = '/robot/navigation_state'
NAVIGATE_ACTION = '/guide/navigate'

MODEL_NAME = 'openai/gpt-oss-20b'
MODEL_TIMEOUT_SEC = 10.0
MODEL_MAX_RETRIES = 0
STATE_FRESHNESS_SEC = 2.0
ACTION_RESPONSE_TIMEOUT_SEC = 5.0
ACTION_RESULT_TIMEOUT_SEC = 60.0
POLL_INTERVAL_SEC = 0.05
TEXT_REQUEST_VALID_FOR_SEC = 30.0
