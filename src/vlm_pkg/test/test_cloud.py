"""Exercise real JPEG encoding and mocked provider contracts."""

import base64
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import Mock

import cv2
import numpy as np
import pytest
import requests

from vlm_pkg import cloud


@pytest.fixture
def response(monkeypatch):
    """Install a provider response stub; keep OpenCV encoding real."""
    result = Mock(status_code=200, headers={})
    result.json.return_value = {
        'choices': [
            {
                'message': {'content': '  ด้านหน้ามีเก้าอี้  '},
                'finish_reason': 'stop',
            }
        ]
    }
    monkeypatch.setattr(cloud.requests, 'post', Mock(return_value=result))
    return result


@pytest.mark.parametrize(
    'shape,expected',
    [
        ((336, 336, 3), (336, 336)),
        ((1080, 1920, 3), (432, 768)),
        ((1920, 1080, 3), (768, 432)),
        ((1, 4000, 3), (1, 768)),
    ],
)
def test_encoding_and_payload(response, shape, expected):
    """Preserve aspect ratio and use the documented multimodal API contract."""
    assert (
        cloud.describe_frame(
            np.zeros(shape, dtype=np.uint8), 'dummy-key', 'test-model'
        )
        == 'ด้านหน้ามีเก้าอี้'
    )
    args, kwargs = cloud.requests.post.call_args
    assert args == (cloud.URL,)
    assert kwargs['headers'] == {'Authorization': 'Bearer dummy-key'}
    assert kwargs['timeout'] == (10, 60)
    payload = kwargs['json']
    assert payload['model'] == 'test-model'
    assert payload['reasoning_effort'] == 'none'
    assert (
        'Do not assess danger or safety'
        in payload['messages'][0]['content'][0]['text']
    )
    uri = payload['messages'][0]['content'][1]['image_url']['url']
    assert uri.startswith('data:image/jpeg;base64,')
    jpeg = np.frombuffer(base64.b64decode(uri.split(',', 1)[1]), np.uint8)
    assert cv2.imdecode(jpeg, cv2.IMREAD_COLOR).shape[:2] == expected
    response.close.assert_called_once()


@pytest.mark.parametrize(
    'frame',
    [
        None,
        np.zeros((0, 4, 3), dtype=np.uint8),
        np.zeros((2, 2), dtype=np.uint8),
        np.zeros((2, 2, 4), dtype=np.uint8),
        np.zeros((2, 2, 3), dtype=np.float32),
    ],
)
def test_invalid_images_never_call_cloud(response, frame):
    """Reject absent, empty, or incorrectly encoded frames before upload."""
    with pytest.raises(ValueError):
        cloud.describe_frame(frame, 'key', 'model')
    cloud.requests.post.assert_not_called()


def test_encode_failure(response, monkeypatch):
    """Do not upload if JPEG encoding fails."""
    monkeypatch.setattr(cloud.cv2, 'imencode', lambda *args: (False, None))
    with pytest.raises(ValueError, match='encode'):
        cloud.describe_frame(np.zeros((5, 5, 3), np.uint8), 'key', 'model')
    cloud.requests.post.assert_not_called()


@pytest.mark.parametrize(
    'status,permanent',
    [
        (400, True),
        (401, True),
        (403, True),
        (404, True),
        (413, True),
        (422, True),
        (429, False),
        (500, False),
        (502, False),
        (503, False),
    ],
)
def test_http_error_policy(response, status, permanent):
    """Classify configuration failures and respect rate limit retry timing."""
    response.status_code = status
    response.headers = {'Retry-After': '120'}
    with pytest.raises(cloud.CloudError) as caught:
        cloud.describe_frame(np.zeros((5, 5, 3), np.uint8), 'secret', 'model')
    assert caught.value.status == status
    assert caught.value.permanent == permanent
    assert caught.value.retry_after == 120
    assert 'secret' not in str(caught.value)
    response.json.assert_not_called()
    response.close.assert_called_once()


@pytest.mark.parametrize(
    'result',
    [
        {},
        None,
        [],
        {'choices': []},
        {'choices': [None]},
        {'choices': [{'message': {'content': None}, 'finish_reason': 'stop'}]},
        {'choices': [{'message': {'content': ' '}, 'finish_reason': 'stop'}]},
        {
            'choices': [
                {'message': {'content': ['text']}, 'finish_reason': 'stop'}
            ]
        },
        {
            'choices': [
                {'message': {'content': 'partial'}, 'finish_reason': 'length'}
            ]
        },
        {
            'choices': [
                {
                    'message': {'content': 'blocked'},
                    'finish_reason': 'content_filter',
                }
            ]
        },
    ],
)
def test_bad_responses(response, result):
    """Do not publish empty, malformed, or truncated provider output."""
    response.json.return_value = result
    with pytest.raises(ValueError):
        cloud.describe_frame(np.zeros((5, 5, 3), np.uint8), 'key', 'model')
    response.close.assert_called_once()


def test_bad_json(response):
    """Normalize a JSON decode failure and release its response."""
    response.json.side_effect = ValueError('bad JSON')
    with pytest.raises(ValueError, match='invalid response'):
        cloud.describe_frame(np.zeros((5, 5, 3), np.uint8), 'key', 'model')
    response.close.assert_called_once()


@pytest.mark.parametrize('error', [requests.Timeout, requests.ConnectionError])
def test_network_failure(response, error):
    """Pass transient network errors to the node cooldown handler."""
    cloud.requests.post.side_effect = error('network unavailable')
    with pytest.raises(error):
        cloud.describe_frame(np.zeros((5, 5, 3), np.uint8), 'key', 'model')


@pytest.mark.parametrize(
    'value,expected',
    [
        (None, 60),
        ('bad-date', 60),
        ('0', 60),
        ('-3', 60),
        ('120.5', 120.5),
        ('nan', 60),
        ('inf', 60),
    ],
)
def test_retry_after_seconds(value, expected):
    """Handle invalid and nonfinite headers safely."""
    assert cloud.retry_seconds(value) == expected


def test_retry_after_http_date():
    """Also accept the HTTP-date form of Retry-After."""
    future = datetime.now(timezone.utc) + timedelta(seconds=180)
    assert (
        178 <= cloud.retry_seconds(format_datetime(future, usegmt=True)) <= 180
    )
