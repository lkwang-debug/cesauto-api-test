from unittest.mock import Mock

import pytest

from common import runner_util


def reply(status, content, body=None):
    r = Mock(status_code=status, content=content, headers={'Content-Type': 'text/html' if content.startswith(b'<') else 'application/json'})
    if body is None:
        r.json.side_effect = ValueError('Expecting value')
    else:
        r.json.return_value = body
    return r


@pytest.mark.parametrize('status,content', [(404, b'<html>not found</html>'), (502, b'<html>bad gateway</html>'),
                                         (200, b'<html>login</html>'), (200, b'')])
def test_transport_failure_reports_actual_http_without_claiming_room_closed(monkeypatch, status, content):
    monkeypatch.setattr(runner_util, 'create_auth', lambda: 'do-not-print-auth')
    monkeypatch.setattr(runner_util.requests, 'post', lambda *args, **kwargs: reply(status, content))
    ready, message = runner_util.check_control_room_ready()
    assert not ready and f'HTTP {status}' in message and '/api/v1/control/' in message
    assert '尚不能判断会议室开启状态' in message
    assert 'do-not-print-auth' not in message


def test_json_business_room_closed_is_distinguished_from_http_errors(monkeypatch):
    monkeypatch.setattr(runner_util, 'control_request', lambda *args: {'code': '4014', 'msg': 'room is not open', 'data': None})
    ready, message = runner_util.check_control_room_ready()
    assert not ready and 'room is not open' in message and '4014' in message


@pytest.mark.parametrize('result,expected', [(0, True), (False, False), ('0', False), (1, False)])
def test_only_real_success_result_allows_control_suite(monkeypatch, result, expected):
    monkeypatch.setattr(runner_util, 'control_request', lambda *args: {'code': '0', 'data': {'result': result}})
    assert runner_util.check_control_room_ready()[0] is expected


def test_json_array_response_does_not_raise_unhelpful_attribute_error(monkeypatch):
    monkeypatch.setattr(runner_util, 'create_auth', lambda: 'secret-auth')
    monkeypatch.setattr(runner_util.requests, 'post', lambda *args, **kwargs: reply(200, b'[]', []))
    ready, message = runner_util.check_control_room_ready()
    assert not ready and 'JSON顶层不是对象' in message
