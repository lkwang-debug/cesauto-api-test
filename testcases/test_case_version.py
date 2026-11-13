import copy
import json
from pathlib import Path

import pytest

from common.case_version import catalog, legacy_single_stream, select_version_cases, version_family
from common.excel_reader import ExcelReader

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('raw,family', [
    ('4.39.7', '4.39.7'), ('4.39.7.9', '4.39.7'), ('4.39.6', '4.39.7'),
    ('4.39.7及之前', '4.39.7'), ('4.39.8', '4.39.8'), ('4.39.8.3', '4.39.8'),
    ('4.40', '4.40.0'), ('4.40.0.6', '4.40.0'), ('4.40.0.X', '4.40.0'), ('4.40.1.3', '4.40.1'),
])
def test_version_family(raw, family):
    assert version_family(raw) == family


@pytest.mark.parametrize('raw', ['', 'all', '4.39', '4.39.9', '4.41', 'not-a-version'])
def test_invalid_version_cannot_silently_run_all(raw):
    with pytest.raises(ValueError):
        version_family(raw)


def workbook_cases(enabled=False):
    reader = ExcelReader(str(ROOT / 'data/test_data_v2.xlsx'))
    try:
        data = reader.get_test_cases() if enabled else {
            sheet: reader.get_sheet_data(sheet) for sheet in reader.workbook.sheetnames}
        return [{'sheet_name': sheet, 'case_data': case} for sheet, cases in data.items() for case in cases]
    finally:
        reader.close()


def test_catalog_covers_every_excel_case_and_old_versions_exclude_new_features():
    cases = workbook_cases()
    metadata = catalog()
    assert {item['case_data']['用例ID'] for item in cases} == set(metadata['cases'])
    old, _ = select_version_cases(cases, '4.39.7', metadata)
    middle, _ = select_version_cases(cases, '4.39.8', metadata)
    newest, _ = select_version_cases(cases, '4.40.1', metadata)
    ids = lambda selected: {item['case_data']['用例ID'] for item in selected}
    assert ids(old) < ids(middle) < ids(newest)
    assert 'S27_002' not in ids(old) and 'S27_002' in ids(middle)
    assert 'RW01_001_01' not in ids(old) and 'RW01_001_01' in ids(middle)
    assert 'R04_003' not in ids(old) and 'R04_003' in ids(middle)
    assert 'R04_014_01' not in ids(middle) and 'R04_014_01' in ids(newest)
    assert all(not cid.startswith(('U09_', 'U10_', 'S29_', 'R05_', 'MC09_', 'dept_440_')) for cid in ids(middle))
    assert all('privateData' not in json.dumps(item['case_data']['请求数据'])
               and 'publicData' not in json.dumps(item['case_data']['请求数据']) for item in old
               if item['case_data']['接口路径'] in ('/api/v1/user/add', '/api/v1/user/edit', '/api/v1/user/addBatch'))


def test_4398_single_stream_adaptation_preserves_data_and_response_paths():
    original = next(item for item in workbook_cases() if item['case_data']['用例ID'] == 'U08_002')
    snapshot = copy.deepcopy(original)
    old, _ = select_version_cases([original], '4.39.8')
    new, _ = select_version_cases([original], '4.40.1')
    stream = original['case_data']['请求数据']['privateData']['streams'][0]
    assert old[0]['case_data']['请求数据']['privateData']['stream'] == stream
    assert 'streams' not in old[0]['case_data']['请求数据']['privateData']
    assert new[0]['case_data']['请求数据']['privateData']['streams'] == [stream]
    assert original == snapshot
    assert legacy_single_stream({'响应断言': {'$.data.privateData.streams[0].addr': 'rtsp://test'}}) == {
        '响应断言': {'$.data.privateData.stream.addr': 'rtsp://test'}}


def test_multi_stream_edit_cannot_lose_data_on_4398():
    item = next(item for item in workbook_cases() if item['case_data']['用例ID'] == 'U08_002')
    item['case_data']['请求数据']['privateData']['streams'].append({'name': 'second', 'addr': 'rtsp://second'})
    selected, excluded = select_version_cases([item], '4.39.8')
    assert selected == [] and excluded[0]['min_version'] == '4.40.0'


def test_new_field_added_to_old_id_is_still_excluded_on_old_version():
    item = next(item for item in workbook_cases() if item['case_data']['用例ID'] == 'dept_001')
    item['case_data'].update({'请求方法': 'POST', '接口路径': '/api/v1/user/add',
                             '请求数据': {'userName': 'test', 'publicData': {'userType': 1}}})
    selected, excluded = select_version_cases([item], '4.39.7')
    assert not selected and excluded[0]['min_version'] == '4.39.8'


def test_unclassified_new_case_cannot_be_sent():
    item = next(iter(workbook_cases()))
    item['case_data']['用例ID'] = 'UNCLASSIFIED_001'
    with pytest.raises(ValueError, match='缺少版本标识'):
        select_version_cases([item], '4.40.1')


def test_new_endpoint_on_existing_id_cannot_bypass_version_filter():
    item = next(iter(workbook_cases()))
    item['case_data'].update({'请求方法': 'POST', '接口路径': '/api/v1/room/authUserBatch', '请求数据': {}})
    chosen, excluded = select_version_cases([item], '4.39.7')
    assert not chosen and excluded[0]['min_version'] == '4.40.1'
    item['case_data']['接口路径'] = '/api/v1/unknown-api'
    with pytest.raises(ValueError, match='尚未审计'):
        select_version_cases([item], '4.40.1')


def test_version_preflight_rejects_440_suite_on_old_server_before_network(monkeypatch):
    import run_tests
    monkeypatch.setenv('CES_TEST_VERSION', '4.40.1')
    monkeypatch.setattr(run_tests, '_run_preflight', lambda _: pytest.fail('network preflight must not run'))
    monkeypatch.setattr(run_tests.runner_util, 'cleanup_path', lambda _: pytest.fail('reports must not be cleaned'))
    assert run_tests.run('ces440', open_report=False, test_version='4.39.7') == 2
    assert run_tests.run('all', open_report=False, test_version='invalid') == 2


def test_disabled_type4_stays_disabled_in_440_plan():
    import run_tests
    chosen, _ = run_tests.version_plan('ces440', '4.40.1')
    assert 'R04_014_01' not in {item['case_data']['用例ID'] for item in chosen}


def test_revised_batch_update_and_clear_cases_are_440_only_and_close_retirements_stay_disabled():
    cases = {item['case_data']['用例ID']: item['case_data'] for item in workbook_cases()}
    metadata = catalog()['cases']
    new_ids = {f'U10_{index:03d}' for index in range(69, 76)}
    assert new_ids <= cases.keys()
    assert all(metadata[cid]['min_version'] == '4.40.1' for cid in new_ids)
    retired = {item['case_data']['用例ID']: item['case_data']['是否运行']
               for item in workbook_cases() if item['case_data']['用例ID'] in {'MC09_008', 'MC09_012', 'MC09_013'}}
    assert retired == {'MC09_008': '否', 'MC09_012': '否', 'MC09_013': '否'}


def test_full_regression_dependency_order_and_s29_snapshot_producers():
    from common.case_version import order_runtime_cases
    items, _ = select_version_cases(workbook_cases(enabled=True), '4.40.1')
    ordered = order_runtime_cases(items)
    positions = {item['case_data']['用例ID']: index for index, item in enumerate(ordered)}
    assert positions['dept_440_001'] < positions['dept_440_002'] < positions['dept_440_003']
    assert 'dept_440_066' not in catalog()['cases']['dept_440_002']['runtime_depends']
    assert catalog()['cases']['R05_002']['runtime_depends'] == []
    assert positions['S28_001'] < positions['S24_017']
    for cid in ('S29_001', 'S29_002', 'S29_003', 'S29_004'):
        assert positions[cid] < positions['S29_005']
    assert next(item for item in ordered if item['case_data']['用例ID'] == 'R05_002')['version_runtime']


def test_old_version_retains_legacy_order_and_does_not_bootstrap_440_producers():
    from common.case_version import order_runtime_cases
    items, _ = select_version_cases(workbook_cases(enabled=True), '4.39.8')
    before = [item['case_data']['用例ID'] for item in items]
    ordered = order_runtime_cases(items)
    # The newly added historical online cases have their own one-join order;
    # all original legacy cases must still keep their relative order.
    coverage_prefixes=tuple('S'+str(n)+'_' for n in range(30,39))
    legacy=lambda ids:[cid for cid in ids if not cid.startswith(coverage_prefixes)]
    assert legacy([item['case_data']['用例ID'] for item in ordered]) == legacy(before)
    assert all(not item.get('version_runtime') for item in ordered if not item['case_data']['用例ID'].startswith(tuple('S'+str(n) for n in range(30,39))))
