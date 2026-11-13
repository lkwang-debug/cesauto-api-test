import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests

from common.ces440 import Runtime, MISSING, assertions, at, check, ordered_cases, resolve, selected_specs, choose_record_group, choose_filter_group
from common.excel_reader import CASE_ID, REQ_DATA, RESP_ASSERT, EXTRACT_RULES


def engine():
    r = Runtime.__new__(Runtime)
    session = requests.Session()
    response = Mock(status_code=200)
    response.json.return_value = {"code": "0", "msg": "SUCCESS", "data": {}}
    session.send = Mock(return_value=response)
    r.client = SimpleNamespace(session=session, timeout=1, _normalize_url=lambda p: "http://test.invalid" + p,
                               _normalize_headers=lambda h, default_content_type: {"Content-Type": "application/json"} if default_content_type else {},
                               _log_response=lambda response: None)
    r.values, r.results, r.specs = {}, {}, {}
    r.root_restore = None
    r.root_restore_failed = False
    return r


def test_typed_variables_and_missing():
    assert resolve({"id": "${id}", "ids": "${ids}", "flag": "${flag}", "path": "/${id}"}, {"id": 0, "ids": [1, 2], "flag": False}) == {
        "id": 0, "ids": [1, 2], "flag": False, "path": "/0"}
    with pytest.raises(KeyError):resolve("${missing}", {})


@pytest.mark.parametrize('payload,expected', [({"$request": True}, None), ({"$request": True, "body": None}, b'null'),
    ({"$request": True, "body": ""}, b'""'), ({"$request": True, "body": []}, b'[]'), ({"$request": True, "body": {}}, b'{}')])
def test_exact_body(payload, expected):
    r = engine()
    r.send('PUT', '/test', payload)
    assert r.client.session.send.call_args.args[0].body == expected


def test_query_and_body_are_independent():
    r = engine()
    r.send('PUT', '/test', {'$request': True, 'query': {'code': '00 &中', 'empty': '', 'null': 'null'}, 'body': {'name': 'ok'}})
    p = r.client.session.send.call_args.args[0]
    assert 'code=00+%26%E4%B8%AD' in p.url and 'empty=' in p.url and 'null=null' in p.url
    assert json.loads(p.body) == {'name': 'ok'}
    with pytest.raises(ValueError):r.send('GET', '/test', {'x': None})


def test_error_code_prefix_and_null_missing():
    with pytest.raises(AssertionError):check('0002', 'regex:(0|200)')
    with pytest.raises(AssertionError):check('0002', 2)
    with pytest.raises(AssertionError):assertions({}, {'$.data': None})
    assertions({'data': None}, {'$.data': None})
    assert at({}, '$.data') is MISSING


def test_array_checks_cover_every_item():
    with pytest.raises(AssertionError):check([{'type': 1}, {'type': 2}], {'op': 'all', 'rules': {'$.type': 1}})
    with pytest.raises(AssertionError):check([], {'op': 'all', 'nonempty': True, 'rules': {}})
    check([{'id': 2}, {'id': 1}], {'op': 'set_equals', 'value': [{'id': 1}, {'id': 2}]})


def test_key_set_equals_is_order_independent_and_exact():
    rule = {'op': 'key_set_equals', 'key': 'userName', 'value': ['alice', 'bob'], 'detail': 'error'}
    check([{'userName': 'bob', 'error': 'bad role'}, {'userName': 'alice', 'error': 'bad department'}], rule)
    for bad in ([{'userName': 'alice', 'error': 'x'}],
                [{'userName': 'alice', 'error': 'x'}, {'userName': 'alice', 'error': 'y'}],
                [{'userName': 'alice', 'error': ''}, {'userName': 'bob', 'error': 'x'}]):
        with pytest.raises(AssertionError):
            check(bad, rule)


def test_order_missing_and_cycles():
    available = {'b': 'B', 'a': 'A'}
    assert ordered_cases(available, {'b': {'depends': ['a']}, 'a': {}}) == ['A', 'B']
    with pytest.raises(ValueError):ordered_cases(available, {'b': {'depends': ['c']}})
    with pytest.raises(ValueError):ordered_cases(available, {'b': {'depends': ['a']}, 'a': {'depends': ['b']}})


def test_selected_specs_includes_complete_dependency_closure_in_manifest_order():
    specs = {'root': {}, 'other': {}, 'S29_002': {'depends': ['S29_001']}, 'S29_001': {'depends': ['root']}}
    assert list(selected_specs(specs, ['S29_'])) == ['root', 'S29_002', 'S29_001']
    available = {key: key for key in specs}
    assert ordered_cases(available, selected_specs(specs, ['S29_'])) == ['root', 'S29_001', 'S29_002']


def test_manual_cases_follow_excel_run_flag_without_hiding_broken_dependencies():
    specs = {'normal': {}, 'close': {'manual': True}}
    assert ordered_cases({'normal': 'normal'}, specs) == ['normal']
    assert ordered_cases({'normal': 'normal', 'close': 'close'}, specs) == ['normal', 'close']
    with pytest.raises(ValueError):
        ordered_cases({'normal': 'normal'}, {'normal': {'depends': ['close']}, 'close': {'manual': True}})


def case():
    return {CASE_ID: 'X', '请求方法': 'POST', '接口路径': '/test', REQ_DATA: {}, RESP_ASSERT: {'$.code': '0'}, EXTRACT_RULES: {'out': '$.data.id'}}


def test_failed_prerequisite_never_sends_and_clears_stale_output():
    r = engine();r.specs = {'X': {'depends': ['P']}};r.values = {'out': 99};r.results = {'P': 'failed'}
    with pytest.raises(pytest.skip.Exception):r.run(case())
    assert 'out' not in r.values
    r.client.session.send.assert_not_called()


def test_failed_assertion_does_not_publish_and_zero_is_valid():
    r = engine();r.specs = {'X': {}}
    r.client.extract_dict = {'out': 99}
    r.client.session.send.return_value.json.return_value = {'code': '0002', 'data': {'id': 5}}
    with pytest.raises(AssertionError):r.run(case())
    assert 'out' not in r.values
    assert 'out' not in r.client.extract_dict
    r.client.session.send.return_value.json.return_value = {'code': '0', 'data': {'id': 0}}
    r.run(case())
    assert r.values['out'] == 0 and r.results['X'] == 'passed'
    assert r.client.extract_dict['out'] == 0


def test_side_effect_probes_still_run_after_planned_response_mismatch():
    r = engine()
    r.specs = {'X': {'verify_after_on_failure': True,
                     'after': [{'method': 'GET', 'path': '/probe', 'data': {}, 'assert': {}}]}}
    r.client.session.send.return_value.json.return_value = {'code': '9003', 'data': None}
    r.verify_probe = Mock()
    with pytest.raises(AssertionError, match='响应断言失败'):
        r.run(case())
    r.verify_probe.assert_called_once()
    assert 'out' not in r.values


def test_auth_set_treats_nonexistent_tracked_user_as_not_authorized(monkeypatch):
    monkeypatch.setattr('common.ces440.allure.attach', Mock())
    r = engine()
    r.send = Mock(side_effect=[
        {'code': '1012', 'msg': '用户不存在', 'data': None},
        {'code': '0', 'msg': 'SUCCESS', 'data': [{'roomId': 12}]},
    ])
    assert r.capture_auth_set(12, ['new-user', 'existing-user'], 'evidence') == ['existing-user']


def test_pagination_collects_target_beyond_first_page():
    r = engine()
    r.send = Mock(side_effect=[{'code': '0', 'data': {'records': [{'id': 1}], 'pages': 2}}, {'code': '0', 'data': {'records': [{'id': 2}], 'pages': 2}}])
    assert r.pages('POST', '/list', {})['data']['records'] == [{'id': 1}, {'id': 2}]


def test_root_restore_runs_even_after_failure():
    r = engine();r.specs = {'X': {'root_update': True}}
    r.pages = Mock(return_value={'data': {'records': [{'parentDepartId': 0, 'departId': 1, 'departName': 'old', 'code': 'old'}]}})
    r.send = Mock(side_effect=AssertionError('backend'))
    r.restore_root = Mock()
    with pytest.raises(AssertionError):r.run(case())
    r.restore_root.assert_called_once()


def test_read_poll_is_bounded_and_never_retries_mutations(monkeypatch):
    monkeypatch.setattr('common.ces440.time.sleep', lambda _: None)
    r = engine()
    r.send = Mock(return_value={'code': '0', 'data': {'flag': True}})
    probe = {'method': 'POST', 'path': '/api/v1/room/userInRoom', 'assert': {'$.data.flag': False}}
    with pytest.raises(AssertionError):r.verify_probe(probe)
    assert r.send.call_count == 3
    r.send.reset_mock()
    with pytest.raises(AssertionError):r.verify_probe({'method': 'POST', 'path': '/api/v1/user/add', 'assert': {}})
    r.send.assert_not_called()


def test_orthogonal_matrix_pair_coverage():
    matrix = [(a, b, (a + b) % 3) for a in range(3) for b in range(3)]
    for i, j in ((0, 1), (0, 2), (1, 2)):
        assert len({(r[i], r[j]) for r in matrix}) == 9


def test_isolated_request_override_ignores_legacy_variables():
    r = engine();r.specs = {'X': {'request': {'roomId': '${dedicated}'}}};r.values = {'dedicated': 12}
    original = case();original[REQ_DATA] = {'roomId': '${legacy_missing}'};original[EXTRACT_RULES] = {}
    r.run(original)
    assert json.loads(r.client.session.send.call_args.args[0].body) == {'roomId': 12}


def test_record_selection_prefers_mixed_and_accepts_available_scope():
    assert choose_record_group([('empty', []), ('global', [{'recordScope': 1}])]) == 'global'
    assert choose_record_group([('global', [{'recordScope': 1}] * 5), ('mixed', [{'recordScope': 1}, {'recordScope': 2}])]) == 'mixed'
    assert choose_record_group([('empty', [])]) is None


def test_filter_selects_single_user_group_even_when_global_group_is_larger():
    pool = [('global', [{'recordScope': 1, 'status': 6}] * 3), ('single', [{'recordScope': 2, 'status': 6}])]
    assert choose_filter_group(pool, {'recordScope': 2, 'status': 6}) == 'single'
    assert choose_filter_group(pool, {'recordScope': 1}) == 'global'
    assert choose_filter_group(pool, {'status': 1}) is None


def test_single_user_filter_discovers_configured_room_and_preserves_global_baseline():
    r = engine()
    r.values['v440_single_user_record_room_id'] = 10235
    global_rows = [{'recordScope': 1, 'status': 6}]
    single_rows = [{'recordScope': 2, 'status': 6, 'userId': 7}]
    r.record_samples = [('global', global_rows)]
    r.pages = Mock(side_effect=[
        {'data': {'records': [{'roomId': 10235, 'type': 1, 'groupId': 'single', 'durationSeconds': 10}]}},
        {'data': {'records': []}},
        {'data': {'records': single_rows}},
    ])
    r.prepare_record_filter({'recordScope': 2, 'status': 6})
    assert r.values['v440_record_group'] == 'single'
    assert r.values['v440_record_baseline'] == single_rows
    assert r.pages.call_args_list[0].args[2] == {'roomId': 10235, 'type': 1}
    r.prepare_record_filter({'recordScope': 2})
    assert r.pages.call_count == 3  # same configured-room baseline reused
    r.prepare_record_filter({'recordScope': 1})
    assert r.values['v440_record_group'] == 'global'
    assert r.values['v440_record_baseline'] == global_rows


def test_configured_single_user_room_without_files_does_not_use_other_room():
    r = engine()
    r.values['v440_single_user_record_room_id'] = 10235
    r.record_samples = [('other-room', [{'recordScope': 2, 'status': 6}])]
    r.pages = Mock(return_value={'data': {'records': []}})
    with pytest.raises(pytest.skip.Exception, match='configured single-user room 10235'):
        r.prepare_record_filter({'recordScope': 2})
    assert 'v440_record_group' not in r.values


def test_configured_recording_room_rejects_unexpected_room_in_response():
    r = engine()
    r.pages = Mock(return_value={'data': {'records': [
        {'roomId': 10000, 'type': 1, 'groupId': 'wrong', 'durationSeconds': 10}]} })
    with pytest.raises(AssertionError, match='another room'):
        r.recording_samples_from_room(10235)


def test_explicit_http_status_is_checked_even_when_business_code_succeeds():
    r = engine();r.specs = {'X': {'http_status': 200}}
    r.client.session.send.return_value.status_code = 201
    with pytest.raises(AssertionError, match='HTTP status expected 200'):
        r.run(case())


def test_success_code_cannot_hide_wrong_room_type_or_creator():
    rules = {'$.code': '0', '$.data.records': {'op': 'all', 'nonempty': True, 'rules': {'$.roomId': 12, '$.type': 4, '$.creatorUserId': 7}}}
    good = {'code': '0', 'data': {'records': [{'roomId': 12, 'type': 4, 'creatorUserId': 7}]}}
    assertions(good, rules)
    import copy
    for field in ('roomId', 'type', 'creatorUserId'):
        bad = copy.deepcopy(good);bad['data']['records'].append({**good['data']['records'][0], field: -1})
        with pytest.raises(AssertionError):assertions(bad, rules)


def test_pagination_and_date_contract_reject_wrong_success_data():
    body = {'data': {'records': [{'id': 1}], 'current': 1, 'size': 5, 'total': 1, 'pages': 1}}
    Runtime.check_page(body, {'pageNumber': 1, 'pageSize': 5})
    for key, value in [('current', 2), ('total', 2), ('size', 10), ('pages', 2)]:
        import copy
        bad = copy.deepcopy(body);bad['data'][key] = value
        with pytest.raises(AssertionError):Runtime.check_page(bad, {'pageNumber': 1, 'pageSize': 5})
    rule = {'op': 'time_range', 'begin': '2026-01-01 00:00:00', 'end': '2026-12-31 23:59:59'}
    check('2026-06-01 12:00:00', rule)
    with pytest.raises(AssertionError):check('2027-01-01 00:00:00', rule)


def test_pagination_cannot_claim_absence_when_total_not_fetched():
    r = engine();r.send = Mock(return_value={'code': '0', 'data': {'records': [], 'total': 10, 'pages': 1}})
    with pytest.raises(AssertionError, match='before total'):r.pages('POST', '/list', {})


def test_unchanged_snapshot_assertion_detects_partial_update():
    rule = {'op': 'equals', 'value': {'streams': [{'name': 'old', 'addr': 'rtsp://test/live'}]}}
    check(rule['value'], rule)
    with pytest.raises(AssertionError):check({'streams': [{'name': 'new', 'addr': 'rtsp://test/live'}]}, rule)


def test_single_user_filter_rejects_global_or_non_numeric_user_id():
    rules = {'$.data.records': {'op': 'all', 'nonempty': True, 'rules': {'$.recordScope': 2, '$.userId': {'op': 'gt', 'value': 0}}}}
    assertions({'data': {'records': [{'recordScope': 2, 'userId': 123}]}}, rules)
    for bad in (0, -1, True, '123', None):
        with pytest.raises(AssertionError):assertions({'data': {'records': [{'recordScope': 2, 'userId': bad}]}}, rules)


@pytest.mark.parametrize('body', [{'privateData': {'streams': [{'name': 'camera', 'addr': 'rtsp://test/live'}]}}, [1, 2], None, '', '{"literal":"string"}'])
def test_request_attachment_uses_json_value_without_changing_wire_body(monkeypatch, body):
    attached = Mock()
    monkeypatch.setattr('common.ces440.allure.attach', attached)
    r = engine()
    r.send('POST', '/test', {'$request': True, 'body': body})
    artifact = json.loads(attached.call_args.args[0])
    assert artifact['body'] == body
    assert artifact['body_present'] is True
    assert json.loads(r.client.session.send.call_args.args[0].body) == body


def test_request_attachment_distinguishes_no_body_from_json_null(monkeypatch):
    attached = Mock()
    monkeypatch.setattr('common.ces440.allure.attach', attached)
    r = engine()
    r.send('GET', '/test', {})
    artifact = json.loads(attached.call_args.args[0])
    assert artifact['body'] is None and artifact['body_present'] is False
