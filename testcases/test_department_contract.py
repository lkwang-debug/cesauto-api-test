import copy
from types import SimpleNamespace

import pytest

from common.department_contract import DepartmentContract, success
from common.record_list_contract import md5_map, validate_records
from testcases.test_ces440_runtime import engine
from testcases.test_record_list_contract import record


@pytest.mark.parametrize('value', [True, False, 1.0, '1', None, {}, 0, -1])
def test_create_id_must_be_a_positive_integer(value):
    with pytest.raises(AssertionError):
        success({'code': '0', 'msg': 'SUCCESS', 'data': value}, created=True)


@pytest.mark.parametrize('message', ['SUCCESS', 'success', 'Success'])
def test_success_message_and_null_update_response(message):
    success({'code': '0', 'msg': message, 'data': 12}, created=True)
    success({'code': '0', 'msg': message, 'data': None})
    with pytest.raises(AssertionError):
        success({'code': '0', 'msg': 'prefix SUCCESS', 'data': 12}, created=True)


@pytest.mark.parametrize('value', [None, '', 'z'*32, 'a'*31, 12])
def test_completed_md5_cannot_be_missing_or_invalid(value):
    with pytest.raises(AssertionError):
        validate_records([record(md5=value)])


def test_md5_map_is_case_insensitive_and_detects_same_file_mismatch():
    assert md5_map([record(md5='A'*32)]) == md5_map([record(md5='a'*32)])
    with pytest.raises(AssertionError):
        md5_map([record(), record(md5='b'*32)])
    for status in (3, 4):
        validate_records([{'status': status, 'userId': 0, 'recordScope': 1, 'md5': None}])


def department_engine():
    e = engine()
    e.values = {'v440_run': 'testrun'}
    e.rows = [dict(departId=1, departName='原根名称', code='actual-root-code', parentCode=None, parentDepartId=0)]
    e.calls = []
    def pages(method, path, payload):
        e.last_http_status = 200
        rows = [r for r in e.rows if not payload.get('code') or r['code'] == payload['code']]
        return {'code': '0', 'msg': 'SUCCESS', 'data': {'records': copy.deepcopy(rows), 'total': len(rows)}}
    def send(method, path, payload):
        e.last_http_status = 200
        e.calls.append((method, copy.deepcopy(payload)))
        if method == 'POST':
            parent = next(r for r in e.rows if r['code'] == payload['parentCode'])
            row = {'departId': max(r['departId'] for r in e.rows)+1, **payload, 'parentDepartId': parent['departId']}
            e.rows.append(row)
            return {'code': '0', 'msg': 'success', 'data': row['departId']}
        query = payload.get('query', payload)
        row = next(r for r in e.rows if r['code'] == query['code'])
        if method == 'GET':
            return {'code': '0', 'msg': 'SUCCESS', 'data': row['departId']}
        body = payload['body']
        row.update(body)
        if 'parentCode' in body:
            row['parentDepartId'] = next(r['departId'] for r in e.rows if r['code'] == body['parentCode'])
        return {'code': '0', 'msg': 'success', 'data': None}
    e.pages, e.send = pages, send
    return e


def test_fixture_uses_actual_root_and_creates_separate_tree_without_root_writes():
    e = department_engine()
    tree = DepartmentContract(e).fixture()
    assert e.values['v440_root_code'] == 'actual-root-code'
    assert tree['a']['parentCode'] == tree['b']['parentCode'] == 'actual-root-code'
    assert tree['d']['parentCode'] == tree['c']['code']
    assert all(row['departName'].endswith('_testrun') for row in tree.values())
    assert all(method != 'PUT' for method, _ in e.calls)


def test_existing_root_code_is_reused_even_when_initialization_is_enabled():
    e = department_engine()
    row = DepartmentContract(e).root(initialize_missing_code=True)
    assert row['code'] == 'actual-root-code' and not e.calls


def test_root_restores_with_same_endpoint_query_code_and_no_parent_even_after_failure():
    e = department_engine()
    c = DepartmentContract(e)
    before = c.all()
    with pytest.raises(AssertionError, match='original failure'):
        with c.guard(before):
            e.rows[0]['departName'] = '修改后的根名称'
            raise AssertionError('original failure')
    assert e.rows == before
    restore = next(payload for method, payload in e.calls if method == 'PUT')
    assert restore == {'$request': True, 'query': {'code': 'actual-root-code'}, 'body': {'departName': '原根名称'}}


def test_accidental_cycle_is_broken_by_restoring_test_node_parent():
    e = department_engine()
    c = DepartmentContract(e)
    tree = c.fixture()
    before = c.all()
    with c.guard(before):
        node = next(r for r in e.rows if r['code'] == tree['c']['code'])
        node.update(parentCode=tree['d']['code'], parentDepartId=tree['d']['departId'])
    assert e.rows == before


def test_restore_failure_blocks_subsequent_mutations_without_masking_original():
    e = department_engine()
    c = DepartmentContract(e)
    before = c.all()
    with pytest.raises(AssertionError, match='primary'):
        with c.guard(before):
            e.rows[0]['code'] = 'unexpected-code'
            raise AssertionError('primary')
    assert e.root_restore_failed


def test_unexpected_root_change_in_nonroot_scenario_is_repaired_without_masking_failure():
    e = department_engine()
    c = DepartmentContract(e)
    before = c.all()
    original_send = e.send
    def send(method, path, payload):
        if method=='PUT' and path == '/api/v1/departments/third' and not payload.get('body',{}).get('parentCode'):
            e.last_http_status = 200
            e.rows[0].update(departName=payload['body']['departName'], code=payload['query']['code'])
            return {'code': '0', 'msg': 'SUCCESS', 'data': None}
        return original_send(method, path, payload)
    e.send = send
    with pytest.raises(AssertionError, match='invalid update accepted'):
        with c.guard(before):
            e.rows[0].update(code='missing-test', departName='unexpected name')
            raise AssertionError('invalid update accepted')
    assert e.rows == before
    assert e.root_restore_failed


def test_md5_consistency_checks_every_page_without_media_access():
    e = engine()
    e.record_list_pages = lambda path, query: [] if query.get('recordScope') == 2 else [record()]
    e.verify_record_md5('/record-summaries/g/records')
    def changed(path, query):
        return [] if query.get('recordScope') == 2 else [record(md5='b'*32 if query.get('pageSize') == 1 else 'a'*32)]
    e.record_list_pages = changed
    with pytest.raises(AssertionError, match='md5'):
        e.verify_record_md5('/record-summaries/g/records')


def test_missing_root_code_requires_explicit_initialization_step():
    e = department_engine()
    e.rows[0]['code'] = None
    with pytest.raises(AssertionError, match='先执行根部门接口初始化'):
        DepartmentContract(e).root()
    assert not e.calls


def test_root_precondition_initializes_missing_code_via_api_and_is_idempotent():
    e = department_engine()
    e.rows[0]['code'] = None
    e.rows.append(dict(departId=2, departName='原子部门', code=None, parentCode=None, parentDepartId=1))
    old_send = e.send
    writes = []
    def send(method, path, payload):
        if method == 'PUT' and path == '/api/v1/departments/third':
            writes.append(copy.deepcopy(payload))
            e.last_http_status = 200
            e.rows[0]['code'] = payload['query']['code']
            return {'code': '0', 'msg': 'SUCCESS', 'data': None}
        return old_send(method, path, payload)
    e.send = send
    c = DepartmentContract(e)
    case = {'用例ID': 'dept_440_001'}
    spec = {'department_action': 'root_read', 'initialize_missing_root_code': True}
    c.run(case, spec)
    c.run(case, spec)
    assert len(writes) == 1
    assert writes[0] == {'$request': True, 'query': {'code': 'auto_root_testrun'},
                         'body': {'departName': '原根名称'}}
    assert e.values['v440_root_id'] == 1 and e.values['v440_root_code'] == 'auto_root_testrun'
    assert e.rows[1]['departName'] == '原子部门' and e.rows[1]['parentDepartId'] == 1


@pytest.mark.parametrize('corruption', ['name', 'parent', 'duplicate'])
def test_root_initialization_detects_unexpected_organization_changes(corruption):
    e = department_engine()
    e.rows[0]['code'] = None
    def send(method, path, payload):
        e.last_http_status = 200
        e.rows[0]['code'] = payload['query']['code']
        if corruption == 'name':
            e.rows[0]['departName'] = '不应改变名称'
        elif corruption == 'parent':
            e.rows[0]['parentDepartId'] = 99
        else:
            e.rows.append({**e.rows[0], 'departId': 2})
        return {'code': '0', 'msg': 'SUCCESS', 'data': None}
    e.send = send
    with pytest.raises(AssertionError, match='异常变化'):
        DepartmentContract(e).root(initialize_missing_code=True)
    assert e.root_restore_failed


def test_ambiguous_roots_do_not_issue_initialization_writes():
    e = department_engine()
    e.rows.append({**e.rows[0], 'departId': 2, 'code': None})
    with pytest.raises(AssertionError, match='唯一根部门'):
        DepartmentContract(e).root(initialize_missing_code=True)
    assert not e.calls


def test_three_changes_suite_order_versions_and_opt_in_root_creation():
    import run_tests
    from common.case_version import catalog
    chosen, _ = run_tests.version_plan('md5-departments', '4.40.1')
    ids = [item['case_data']['用例ID'] for item in chosen]
    assert len(ids) == 28 and ids[:3] == ['R05_047', 'R05_048', 'R05_049']
    assert ids[-2:] == ['dept_440_070', 'dept_440_078'] and 'dept_440_079' not in ids
    assert 'dept_440_066' not in ids and 'dept_440_069' not in ids
    new_ids = [f'R05_{n:03d}' for n in (47, 48, 49)] + [f'dept_440_{n:03d}' for n in range(70,80)]
    assert all(catalog()['cases'][cid]['min_version'] == '4.40.1' for cid in new_ids)


def test_nonroot_rename_and_single_invalid_parameter_cases_supply_valid_parent():
    from common.excel_reader import ExcelReader
    reader = ExcelReader('data/test_data_v2.xlsx')
    try:
        cases = {row['用例ID']: row for rows in reader.get_test_cases().values() for row in rows}
    finally:
        reader.close()
    for n in (71, 76, 77, 78):
        body = cases[f'dept_440_{n:03d}']['请求数据']['body']
        assert body['parentCode'] == '${v440_dept_tree_a_code}'


def test_optional_parent_code_population_does_not_look_like_hierarchy_mutation():
    root = dict(departId=1, departName='root', code='ORG_ROOT', parentDepartId=0, parentCode=None)
    child = dict(departId=2, departName='child', code='CHILD', parentDepartId=1, parentCode=None)
    filled = {**child, 'parentCode': 'ORG_ROOT'}
    assert DepartmentContract.shape([root, child]) == DepartmentContract.shape([root, filled])
    with pytest.raises(AssertionError, match='parentCode'):
        DepartmentContract.shape([root, {**child, 'parentCode': 'WRONG'}])
    changed = {**child, 'parentDepartId': 0}
    assert DepartmentContract.shape([root, child]) != DepartmentContract.shape([root, changed])
