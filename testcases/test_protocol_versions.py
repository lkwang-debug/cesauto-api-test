import copy
from types import SimpleNamespace

import pytest

from common.case_version import catalog, select_version_cases
from common.excel_reader import REQ_DATA, RESP_ASSERT, EXTRACT_RULES, DB_ASSERT
from common.protocol_versions import verify_response
from testcases.test_case_version import workbook_cases
from testcases.test_record_list_contract import record


def original(cid):
    return copy.deepcopy(next(item for item in workbook_cases() if item['case_data']['用例ID'] == cid))


@pytest.mark.parametrize('version', ['4.39.7', '4.39.8'])
def test_new_business_scenarios_never_enter_old_versions(version):
    chosen, _ = select_version_cases(workbook_cases(), version)
    ids = {item['case_data']['用例ID'] for item in chosen}
    assert not ids & {f'U10_{n:03}' for n in range(69,76)}
    assert not any(cid.startswith(('dept_440_', 'R05_', 'MC09_', 'S29_')) for cid in ids)


@pytest.mark.parametrize('version', ['4.39.7', '4.39.8', '4.40.1'])
def test_original_close_wire_parameters_are_preserved(version):
    item = original('MC99_003')
    chosen, _ = select_version_cases([item], version)
    assert chosen[0]['case_data'][REQ_DATA] == item['case_data'][REQ_DATA] == {'operate': 'CLOSE', 'param': {}}
    assert chosen[0]['version_info']['protocol_profile'] == ('close_440' if version == '4.40.1' else 'close_legacy')
    verify_response({'code': '0', 'data': None}, 'close_legacy')
    with pytest.raises(AssertionError):
        verify_response({'code': '0', 'data': None}, 'close_440')
    verify_response({'code': '0', 'data': {'result': 0}}, 'close_440')


def test_latest_close_never_silently_strips_retired_flag_and_runs():
    item = original('MC99_003')
    item['case_data'][REQ_DATA]['param']['clearAuthUsers'] = True
    chosen, excluded = select_version_cases([item], '4.40.1')
    assert not chosen and 'clearAuthUsers' in excluded[0]['reason']
    assert item['case_data'][REQ_DATA]['param']['clearAuthUsers'] is True
    for version in ('4.39.7', '4.39.8'):
        chosen, excluded = select_version_cases([item], version)
        assert not chosen and excluded[0]['min_version'] == '4.40.0'


@pytest.mark.parametrize('wrapped', [False, True])
def test_nested_empty_authorization_cannot_bypass_version_guard(wrapped):
    item = original('S14_004')
    body = {'roomId': 10000, 'authType': '0', 'roomUserStr': ''}
    item['case_data'][REQ_DATA] = {'$request': True, 'body': body} if wrapped else body
    for version in ('4.39.7', '4.39.8'):
        chosen, excluded = select_version_cases([item], version)
        assert not chosen and excluded[0]['min_version'] == '4.40.1'
    chosen, _ = select_version_cases([item], '4.40.1')
    assert chosen[0]['version_info']['protocol_profile'] == 'auth_440'


def test_normal_authorization_keeps_original_body_in_all_versions():
    item = original('S14_004')
    for version in ('4.39.7', '4.39.8', '4.40.1'):
        chosen, _ = select_version_cases([item], version)
        assert chosen[0]['case_data'] == item['case_data']
        assert chosen[0]['version_info']['protocol_profile'] == ('auth_440' if version == '4.40.1' else 'auth_legacy')


@pytest.mark.parametrize('field,value', [('status', 3), ('recordScope', 2)])
def test_wrapped_record_query_cannot_send_new_filters_to_4398(field, value):
    item = original('R04_028')
    item['case_data'][REQ_DATA] = {'$request': True, 'query': {'pageNumber': 1, 'pageSize': 10, field: value}}
    chosen, excluded = select_version_cases([item], '4.39.8')
    assert not chosen and excluded[0]['min_version'] == ('4.40.1' if field=='status' else '4.40.0')


@pytest.mark.parametrize('field', ['md5', 'videoPlayUrl', 'recordScope', 'status'])
def test_new_response_assertion_is_never_required_on_4398(field):
    item = original('R04_028')
    item['case_data'][RESP_ASSERT][f'$.data.records[0].{field}'] = 'not_null'
    chosen, excluded = select_version_cases([item], '4.39.8')
    assert not chosen and excluded[0]['min_version'] == ('4.40.1' if field in ('md5','videoPlayUrl') else '4.40.0')


def test_4398_record_links_keep_old_meaning_and_440_paths_preserve_intent():
    item = original('R04_028')
    item['case_data'][RESP_ASSERT] = {'$.code': '0', '$.data.records[0].downloadUrl': 'not_null', '$.data.records[0].playUrl': 'not_null'}
    item['case_data'][EXTRACT_RULES] = {'download': '$.data.records[0].downloadUrl', 'play': '$.data.records[0].playUrl'}
    saved = copy.deepcopy(item)
    old, _ = select_version_cases([item], '4.39.8')
    new, _ = select_version_cases([item], '4.40.1')
    assert old[0]['case_data'] == saved['case_data']
    assert new[0]['case_data'][REQ_DATA] == saved['case_data'][REQ_DATA]
    assert new[0]['case_data'][EXTRACT_RULES] == {'download': '$.data.records[0].playUrl', 'play': '$.data.records[0].videoPlayUrl'}
    assert '$.data.records[0].videoPlayUrl' in new[0]['case_data'][RESP_ASSERT]
    assert item == saved


def test_record_response_contracts_are_separate():
    old = {'code': '0', 'data': {'records': [{'recordId': 'r', 'playUrl': 'http://old/play', 'downloadUrl': 'http://old/download', 'duration': '00:00:30'}]}}
    verify_response(old, 'records_4398')
    with pytest.raises(AssertionError):
        verify_response(old, 'records_440')
    verify_response({'code': '0', 'data': {'records': [record()]}}, 'records_440')


def test_catalog_has_explicit_families_and_retirements():
    definitions = catalog()['cases']
    assert definitions['R04_028']['protocol_profiles'] == {'4.39.8': 'records_4398', '4.40.0':'records_4400','4.40.1': 'records_440'}
    for cid in ('U10_069', 'U10_074', 'dept_440_071'):
        assert set(definitions[cid]['protocol_profiles']) == {'4.40.1'}
        assert definitions[cid]['min_version'] == '4.40.1'
    assert definitions['dept_440_002']['min_version']=='4.40.0'
    assert definitions['MC09_012']['retired_from']=='4.40.1'


@pytest.mark.parametrize('version', ['4.39.8', '4.40.1'])
def test_common_execution_uses_selected_schema_and_unchanged_request_without_network(version):
    from common.assert_util import AssertUtil
    from testcases.test_all_api import TestAllAPI
    item = original('R04_028')
    item['case_data'][RESP_ASSERT] = {'$.code': '0'}
    item['case_data'][EXTRACT_RULES] = {}
    item['case_data'][DB_ASSERT] = {}
    selected, _ = select_version_cases([item], version)
    body = {'code': '0', 'data': {'records': [record()] if version == '4.40.1' else [{'recordId': 'r', 'downloadUrl': 'old', 'duration': '00:00:30'}]}}
    seen = []
    def get(**kwargs):
        seen.append(kwargs['indata'])
        return SimpleNamespace(json=lambda: body, status_code=200)
    client = SimpleNamespace(get=get, replace_data=copy.deepcopy)
    TestAllAPI().test_dynamic_cases(client, AssertUtil(), selected[0])
    assert seen == [item['case_data'][REQ_DATA]]
