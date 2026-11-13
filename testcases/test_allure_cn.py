import json
from pathlib import Path

import pytest

from common.allure_cn import build_presentation, normalize_behavior_features


def write(folder, name, value):
    (folder / name).write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def sample(folder):
    folder.mkdir()
    write(folder, 'request.json', {'method': 'POST', 'url': 'http://test.invalid/api/user', 'headers': {'Authorization': '[redacted]'},
                                  'body_present': True, 'body': {'users': [{'name': 'test'}]}})
    (folder / 'response.txt').write_text('status: 200\n\nbody:\n{"code":"0","data":null}', encoding='utf-8')
    result = {'uuid': 'id', 'historyId': 'history', 'name': 'case', 'status': 'passed', 'start': 1, 'stop': 20,
              'parameters': [{'name': 'test_case', 'value': repr({'sheet_name': '用户管理', 'case_data': {'用例ID': 'U10_003', '请求方法': 'POST', '接口路径': '/api/user'}})}],
              'attachments': [{'name': 'actual_request', 'source': 'request.json', 'type': 'application/json'},
                              {'name': 'response', 'source': 'response.txt', 'type': 'text/plain'}],
              'steps': [{'name': '$.code: 0', 'status': 'passed', 'start': 2, 'stop': 3},
                        {'name': "$.data.records: {'op': 'all', 'rules': {'$.name': 'test'}}", 'status': 'passed', 'steps': [{'name': '$.data.records[0]$.name: test', 'status': 'passed'}]},
                        {'name': 'business verification: /api/user/list', 'status': 'passed', 'start': 4, 'stop': 12}]}
    write(folder, 'id-result.json', result)
    write(folder, 'setup-container.json', {'uuid': 'setup', 'children': ['id'], 'befores': [{'name': 'request_util', 'status': 'passed'}, {'name': 'callback_server', 'status': 'failed', 'statusDetails': {'message': 'port in use'}}]})
    return result


def test_presentation_preserves_original_evidence_and_outcomes(tmp_path):
    source, view = tmp_path / 'raw', tmp_path / 'view'
    original = sample(source)
    before = {f.name: f.read_bytes() for f in source.iterdir()}
    build_presentation(source, view)
    assert {f.name: f.read_bytes() for f in source.iterdir()} == before
    result = json.loads((view / 'id-result.json').read_text(encoding='utf-8'))
    for key in ('status', 'uuid', 'historyId', 'start', 'stop'):
        assert result[key] == original[key]
    assert [p['name'] for p in result['parameters']] == ['执行顺序', '用例编号', '模块', '主接口']
    assert result['name'].startswith('[001] ')
    assert result['steps'][1]['name'] == '主接口请求'
    call = result['steps'][1]['steps'][0]
    names = [a['name'] for a in call['attachments']]
    assert names == ['请求路径', '请求头', '请求体', '响应（HTTP 200）']
    body = next(a for a in call['attachments'] if a['name'] == '请求体')
    assert json.loads((view / body['source']).read_text()) == {'users': [{'name': 'test'}]}
    assert any(s['name'] == '结果验证' for s in result['steps'])
    fixtures = json.loads((view / 'setup-container.json').read_text(encoding='utf-8'))
    assert len(fixtures['befores']) == 1
    assert fixtures['befores'][0]['status'] == 'failed'


def test_failed_nested_assertion_keeps_evidence_in_compact_details(tmp_path):
    source, view = tmp_path / 'raw', tmp_path / 'view'
    original = sample(source)
    original['status'] = 'failed'
    original['statusDetails'] = {'message': 'wrong name'}
    original['steps'][1]['status'] = 'failed'
    original['steps'][1]['steps'][0].update(status='failed', statusDetails={'message': 'expected test, actual wrong'})
    write(source, 'id-result.json', original)
    build_presentation(source, view)
    result = json.loads((view / 'id-result.json').read_text(encoding='utf-8'))
    assert result['status'] == 'failed' and result['statusDetails'] == original['statusDetails']
    group = next(s for s in result['steps'] if s['name'].startswith('断言'))
    assert group['status'] == 'failed'
    compact = group['steps'][1]
    assert compact['steps'] == []
    detail = compact['attachments'][-1]
    rows = json.loads((view / detail['source']).read_text(encoding='utf-8'))
    assert any(row['失败原因'] == 'expected test, actual wrong' for row in rows)


def test_new_runtime_request_step_is_not_nested_twice(tmp_path):
    source, view = tmp_path / 'raw', tmp_path / 'view'
    original = sample(source)
    call = {'name': '请求路径：POST /api/user', 'status': 'passed', 'start': 1, 'stop': 3, 'attachments': original.pop('attachments')}
    original['steps'] = [{'name': '主接口请求', 'status': 'passed', 'steps': [call]}]
    write(source, 'id-result.json', original)
    build_presentation(source, view)
    result = json.loads((view / 'id-result.json').read_text(encoding='utf-8'))
    call = result['steps'][1]['steps'][0]
    assert call['steps'] == [] and len(call['attachments']) == 4


def test_presentation_preserves_business_checks_before_publishing_extractions(tmp_path):
    source, view = tmp_path / 'raw', tmp_path / 'view'
    original = sample(source)
    original['attachments'] = []
    original['steps'] = [{'name': name, 'status': 'passed'} for name in
                         ('前置依赖检查', '主接口请求', '响应断言', '业务反查：/api/user/list', '提取值（断言通过后发布）')]
    write(source, 'id-result.json', original)
    build_presentation(source, view)
    result = json.loads((view / 'id-result.json').read_text(encoding='utf-8'))
    assert [step['name'] for step in result['steps'][1:6]] == [
        '前置依赖检查', '主接口请求', '响应断言', '结果验证', '提取值（断言通过后发布）']


def test_chinese_presentation_retains_execution_version_labels(tmp_path):
    import ast
    source, view = tmp_path / 'raw', tmp_path / 'view'
    result = sample(source)
    parsed = ast.literal_eval(result['parameters'][0]['value'])
    parsed['version_info'] = {'execution_version': '4.40.0.6', 'min_version': '4.39.8'}
    result['parameters'][0]['value'] = repr(parsed)
    write(source, 'id-result.json', result)
    build_presentation(source, view)
    shown = json.loads((view / 'id-result.json').read_text(encoding='utf-8'))
    parameters = {item['name']: item['value'] for item in shown['parameters']}
    assert parameters['执行版本'] == '4.40.0.6'
    assert parameters['功能最低版本'] == '4.39.8'


def test_behavior_normalization_preserves_outcomes_and_other_labels(tmp_path):
    original = sample(tmp_path / 'results')
    folder = tmp_path / 'results'
    original.update(status='failed', statusDetails={'message': 'original failure'}, labels=[
        {'name': 'feature', 'value': 'CES API Test'},
        {'name': 'feature', 'value': '用户管理'},
        {'name': 'story', 'value': 'update user'},
        {'name': 'suite', 'value': 'testcases'},
    ])
    write(folder, 'id-result.json', original)
    assert normalize_behavior_features(folder) == 1
    actual = json.loads((folder / 'id-result.json').read_text(encoding='utf-8'))
    expected = {**original, 'labels': original['labels'][1:]}
    assert actual == expected
    assert normalize_behavior_features(folder) == 0


def test_behavior_normalization_keeps_a_sole_feature_and_unrelated_groups(tmp_path):
    for index, features in enumerate([['CES API Test'], ['one', 'two'], []]):
        write(tmp_path, f'{index}-result.json', {
            'labels': [{'name': 'feature', 'value': value} for value in features]})
    before = {file.name: file.read_bytes() for file in tmp_path.iterdir()}
    assert normalize_behavior_features(tmp_path) == 0
    assert {file.name: file.read_bytes() for file in tmp_path.iterdir()} == before


@pytest.mark.parametrize('result_name', ['allure-results', 'regression-allure-results', 'ces440-allure-results'])
def test_report_generation_normalizes_a_copy_for_every_suite(tmp_path, monkeypatch, result_name):
    from common import runner_util
    from types import SimpleNamespace
    source, report = tmp_path / result_name, tmp_path / 'report'
    original = sample(source)
    original['labels'] = [{'name': 'feature', 'value': value}
                          for value in ['CES API Test', '用户管理']]
    write(source, 'id-result.json', original)
    before = {file.name: file.read_bytes() for file in source.iterdir()}
    monkeypatch.setattr(runner_util, 'find_allure_command', lambda: ['allure'])

    def generate(command, check):
        view = Path(command[2])
        result = json.loads((view / 'id-result.json').read_text(encoding='utf-8'))
        assert [label['value'] for label in result['labels'] if label['name'] == 'feature'] == ['用户管理']
        assert result['uuid'] == original['uuid'] and result['status'] == original['status']
        assert (view / 'request.json').read_bytes() == before['request.json']
        report.mkdir()
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(runner_util.subprocess, 'run', generate)
    assert runner_util.generate_allure_report(str(source), str(report))
    assert {file.name: file.read_bytes() for file in source.iterdir()} == before
