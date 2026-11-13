import copy
from types import SimpleNamespace

import pytest

from common.assert_util import AssertUtil
from common.control_scenarios import prepare_control
from tools.build_latest_failure_fixes import password_rows, room_assertions, ROOM_IDS


class Client:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.sent = []
        self.extract_dict = {'control_room_id': 123}
        self.control_case_results = {}

    def post(self, url, indata):
        self.sent.append(copy.deepcopy(indata))
        reply = next(self.replies)
        return SimpleNamespace(json=lambda: reply)


def user(state):
    return {'code': '0', 'data': {'result': 0, 'userInfo': [
        {'userId': 1, 'videoState': [{'deviceId': 1, 'state': state}]}]}}


def test_video_already_open_is_reset_before_testing_a_transition(monkeypatch):
    from common.control_scenarios import callback_store
    cleared = []
    monkeypatch.setattr(callback_store, 'clear', lambda room: cleared.append(room))
    client = Client([user(2), {'code': '0', 'data': {'result': 0}}, user(0)])
    payload = {'operate': 'USER_VIDEO_CONTROL', 'param': {'userId': '1', 'videoState': {'deviceId': 1, 'state': 2}}}
    prepare_control('MC01_021_03', payload, '/control', client, AssertUtil())
    assert client.sent[1]['param']['videoState'] == {'deviceId': 1, 'state': 0}
    assert cleared == [123]
    assert payload['param']['videoState']['state'] == 2


def test_video_closed_requires_no_extra_mutation():
    client = Client([user(0)])
    prepare_control('MC01_021_03', {'operate': 'USER_VIDEO_CONTROL',
                    'param': {'userId': '1', 'videoState': {'deviceId': 1, 'state': 2}}},
                    '/control', client, AssertUtil())
    assert len(client.sent) == 1


@pytest.mark.parametrize('cid', ['MC01_032', 'MC01_032_01', 'MC99_002_01', 'MC01_021_03W'])
def test_failed_action_skips_dependent_observation_without_network(cid):
    client = Client([])
    with pytest.raises(pytest.skip.Exception, match='DEPENDENCY'):
        prepare_control(cid, {}, '/control', client, AssertUtil())
    assert client.sent == []


def test_offline_cleanup_user_does_not_trigger_kick_or_timeout():
    client = Client([{'code': '0', 'data': {'result': 3}}])
    with pytest.raises(pytest.skip.Exception, match='ENVIRONMENT'):
        prepare_control('MC99_002', {'operate': 'USER_REMOVE', 'param': {'userId': 1}},
                        '/control', client, AssertUtil())
    assert [request['operate'] for request in client.sent] == ['USER_INFO']


def test_invite_ids_use_protocol_number_type():
    payload = {'operate': 'INVITE_USER', 'param': {'users': ['123']}}
    prepare_control('MC07_001', payload, '/control', Client([]), AssertUtil())
    assert payload['param']['users'] == [123]


@pytest.mark.parametrize('cid', ROOM_IDS)
def test_room_validation_messages_accept_both_recorded_formats_only(cid):
    rules = room_assertions(cid)
    message = {'enableChairPwd': '0, 1', 'verifyMode': '1, 2, 3', 'weeks': '0, 1, 2, 3, 4, 5, 6'}
    field = rules['$.data[0].field']
    for prefix in ('', '[]'):
        body = {'code': '9003', 'msg': '非法的数据格式，参数没有经过校验',
                'data': [{'field': field, 'message': f'必须为指定值:{prefix}[{message[field]}]'}]}
        AssertUtil().assert_response_simple(body, rules)
        body['data'][0]['message'] += ' unrelated'
        with pytest.raises(AssertionError):
            AssertUtil().assert_response_simple(body, rules)


def test_password_samples_cover_boundaries_and_use_independent_users():
    rows = password_rows()
    assert len(rows) == 12
    assert [len(row[5]['password']) for row in rows[:4]] == [7, 8, 32, 33]
    assert len({row[5]['userName'] for row in rows}) == len(rows)
    assert all(row[5]['passwordType'] == 0 for row in rows)
    assert len(rows[-1][5]['password']) == len(rows[-2][5]['password']) == 8
    assert rows[10][5]['password'] == 'Ab123!X9' and rows[10][5]['password'].isascii()
    assert '半角字母数字符号混合' in rows[10][1]


def test_department_empty_name_assertions_are_440_only():
    from common.case_version import select_version_cases
    from tools.build_latest_failure_fixes import department_empty_name_rules
    from testcases.test_case_version import workbook_cases
    source=[item for item in workbook_cases() if item['case_data']['用例ID'] in ('dept_004','dept_013','dept_014')]
    for version in ('4.39.7','4.39.8'):
        selected,_=select_version_cases(source,version)
        assert all(item['case_data']['响应断言']['code']=='9003' for item in selected)
        assert all(item['version_info']['case_variant'] for item in selected)
    selected,_=select_version_cases(source,'4.40')
    for item in selected:
        cid=item['case_data']['用例ID']
        assert item['case_data']['响应断言']==department_empty_name_rules(cid)
