import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from common.ces440 import Runtime
from common.excel_reader import CASE_ID, REQ_DATA, RESP_ASSERT, EXTRACT_RULES, REQ_HEADERS
from common.record_list_contract import validate_records, split_urls, probe_url, identity
from testcases.test_ces440_runtime import engine


def record(**changes):
    return {'recordId': 'r', 'fileId': 'f', 'recordFileName': 'video.mp4', 'mediaType': 'MP4',
            'userId': 0, 'recordScope': 1, 'status': 6, 'duration': 30,
            'playUrl': 'https://download.invalid/file?a=1&b=2',
            'videoPlayUrl': 'https://play.invalid/video', 'md5': 'a'*32, **changes}


@pytest.mark.parametrize('changes', [
    {'downloadUrl': None}, {'download': ''}, {'videoPlayUrl': None}, {'playUrl': ''},
    {'status': 1}, {'status': 2}, {'status': True}, {'recordScope': 2}, {'duration': -1},
    {'md5': 'bad'}, {'videoPlayUrl': 'http://test.invalid:wrong/a'},
])
def test_invalid_record_contract_is_not_accepted(changes):
    with pytest.raises(AssertionError):
        validate_records([record(**changes)])


@pytest.mark.parametrize('status', [3, 4])
def test_transient_records_allow_unallocated_files(status):
    validate_records([{'status': status, 'recordScope': 2, 'userId': 7}])
    validate_records([])


def test_urls_dual_stack_and_same_download_play_are_valid():
    urls = 'http://192.0.2.1:8080/a?x=1; https://[2001:db8::1]:8443/b?token=abc'
    assert len(split_urls(urls)) == 2
    validate_records([record(playUrl=urls, videoPlayUrl=urls, md5='a'*32)])


@pytest.mark.parametrize('url', ['https://test.invalid/a;', ';https://test.invalid/a',
                                'file:///a.mp4', 'https://test.invalid/a b', 'https://user:pass@test.invalid/a'])
def test_bad_url_lists_rejected(url):
    with pytest.raises(AssertionError):
        split_urls(url)


def test_identity_ignores_url_signature_and_rejects_duplicates():
    assert identity([record()]) == identity([record(playUrl='https://new.invalid/new-signature')])
    with pytest.raises(AssertionError):
        identity([record(), record()])


def http_session(status=206, content=b'\x00'*1024, media_type='application/octet-stream'):
    session, response = MagicMock(), MagicMock()
    session.__enter__.return_value = session
    session.get.return_value.__enter__.return_value = response
    response.status_code, response.url, response.history = status, 'https://media.invalid/a', []
    response.headers = {'Content-Type': media_type}
    response.iter_content.return_value = iter([content, b'must-not-read'])
    return session, response


@pytest.mark.parametrize('status', [200, 206])
def test_probe_reads_only_first_kib_and_uses_independent_session(status):
    session, response = http_session(status)
    result = probe_url('https://media.invalid/a?signature=123', lambda: session)
    assert result['bytes_read'] == 1024
    assert session.trust_env is False and session.max_redirects == 3
    assert session.get.call_args.kwargs == {'headers': {'Range': 'bytes=0-1023'}, 'stream': True,
                                            'timeout': (3, 10), 'allow_redirects': True}
    assert next(response.iter_content.return_value) == b'must-not-read'
    session.get.return_value.__exit__.assert_called_once()
    session.__exit__.assert_called_once()


@pytest.mark.parametrize('status,content,media_type', [(404, b'error', 'text/plain'),
    (200, b'', 'video/mp4'), (200, b'<html>login', 'text/html'),
    (200, b'{"code":403}', 'application/octet-stream')])
def test_probe_rejects_errors_empty_and_login_pages(status, content, media_type):
    session, _ = http_session(status, content, media_type)
    with pytest.raises(AssertionError):
        probe_url('https://media.invalid/a', lambda: session)
    session.__exit__.assert_called_once()


def test_samples_use_two_configured_rooms_and_only_gets():
    runtime = engine()
    runtime.config = SimpleNamespace(get=lambda section, key, default: {
        ('record', 'room_id'): '700', ('ces440', 'single_user_record_room_id'): '800'}.get((section, key), default))
    seen = []
    def pages(method, path, payload):
        seen.append((method, path, payload))
        runtime.last_http_status = 200
        return {'data': {'records': [{'roomId': payload['roomId'], 'type': payload['type'], 'groupId': str(payload['roomId'])}]}}
    runtime.pages = pages
    runtime.record_list_pages = lambda path, query, validate=False: [record()]
    runtime.configured_record_samples(1)
    runtime.configured_record_samples(2)
    assert [x[2]['roomId'] for x in seen] == [700, 700, 800, 800]
    assert all(x[0] == 'GET' for x in seen)


def test_required_sample_absent_fails_but_insufficient_pagination_skips():
    runtime = engine()
    runtime.configured_record_samples = lambda scope: []
    with pytest.raises(AssertionError, match='不等于后台没有录制任务'):
        runtime.prepare_record_list({'record_source': 1}, {})
    runtime.configured_record_samples = lambda scope: [('g', [record()])]
    with pytest.raises(pytest.skip.Exception, match='groupId'):
        runtime.prepare_record_list({'record_source': 1, 'record_pagination': True}, {})


def test_global_pagination_does_not_require_single_user_room():
    runtime = engine()
    def samples(scope):
        assert scope == 1
        return [('g', [record(), record(fileId='f2')])]
    runtime.configured_record_samples = samples
    runtime.prepare_record_list({'record_source': 1, 'record_pagination': True}, {})
    assert runtime.values['v440_record_group'] == 'g'


@pytest.mark.parametrize('status', [3, 4])
def test_empty_transient_query_passes_and_reports_limit(status, monkeypatch):
    runtime = engine()
    runtime.specs = {'R': {'record_source': 1, 'record_contract': True, 'record_transient': True,
                           'page_contract': True, 'http_status': 200}}
    runtime.prepare_record_list = lambda spec, query: runtime.values.update(v440_record_group='g')
    runtime.client._log_response = lambda r: None
    runtime.client.session.send.return_value.json.return_value = {'code': '0', 'msg': 'SUCCESS',
        'data': {'records': [], 'total': 0, 'pages': 0, 'current': 1, 'size': 10}}
    attached = []
    monkeypatch.setattr('common.ces440.allure.attach', lambda content, name, kind: attached.append((content, name)))
    case = {CASE_ID: 'R', '请求方法': 'GET', '接口路径': '/api/v1/room/record-summaries/g/records',
            REQ_DATA: {'pageNumber': 1, 'pageSize': 10, 'status': status}, REQ_HEADERS: {},
            RESP_ASSERT: {'$.code': '0'}, EXTRACT_RULES: {}}
    runtime.run(case)
    assert runtime.results['R'] == 'passed'
    assert any(json.loads(c)['sample_count'] == 0 for c, name in attached if name == '瞬态任务覆盖说明')


def test_records_pagination_checks_contract_on_every_page():
    runtime = engine()
    def send(method, path, query):
        runtime.last_http_status = 200
        row = record(fileId=str(query['pageNumber']))
        if query['pageNumber'] == 2:
            row.pop('videoPlayUrl')
        return {'code': '0', 'msg': 'SUCCESS', 'data': {'records': [row], 'total': 2,
                'pages': 2, 'current': query['pageNumber'], 'size': 1}}
    runtime.send = send
    with pytest.raises(AssertionError):
        runtime.record_list_pages('/records', {'pageSize': 1})


def test_record_list_suite_is_440_only_and_has_no_write_dependencies():
    import run_tests
    from common.ces440 import manifest
    from common.case_version import catalog
    chosen, _ = run_tests.version_plan('record-list', '4.40.1')
    ids = {item['case_data'][CASE_ID] for item in chosen}
    assert len(ids) == 15
    assert not ids & {'R05_044', 'R05_045'}
    assert {f'R05_{n:03d}' for n in (41, 42, 43, 46)} <= ids
    for item in chosen:
        case = item['case_data']
        assert case['请求方法'] == 'GET' and case['接口路径'].endswith('/records')
        assert manifest()['cases'][case[CASE_ID]]['depends'] == []
    assert all(catalog()['cases'][cid]['min_version'] in ('4.40.0','4.40.1') for cid in ids)
    for version in ('4.39.7', '4.39.8'):
        with pytest.raises(ValueError, match='4.40'):
            run_tests.version_plan('record-list', version)


def test_unreachable_record_list_generates_blocked_report_without_sending_requests(monkeypatch, tmp_path):
    import os
    import run_tests
    monkeypatch.setattr(run_tests, '_run_preflight', lambda _: False)
    monkeypatch.setitem(run_tests.SUITES, 'record-list', {
        **run_tests.SUITES['record-list'], 'results_dir': str(tmp_path/'results'), 'report_dir': str(tmp_path/'report')})
    seen = []
    def collect_blocked(args):
        seen.append(os.environ.get('CES_RECORD_LIST_BLOCKED'))
        (tmp_path/'results').mkdir()
        return 0
    monkeypatch.setattr(run_tests.pytest, 'main', collect_blocked)
    monkeypatch.setattr(run_tests.runner_util, 'generate_allure_report', lambda *args: True)
    monkeypatch.delenv('CES_RECORD_LIST_BLOCKED', raising=False)
    assert run_tests.run('record-list', test_version='4.40.1', open_report=False) == 2
    assert seen and 'API' in seen[0]
    assert 'CES_RECORD_LIST_BLOCKED' not in os.environ
    selection = json.loads((tmp_path/'results/case-selection.json').read_text(encoding='utf-8'))
    assert selection['read_only'] is True and selection['environment_block']
    assert len(selection['selected_case_ids']) == 15


@pytest.mark.parametrize('status', [3, 4])
def test_transient_query_rejects_mismatched_nonempty_status(status):
    from common.ces440 import assertions
    with pytest.raises(AssertionError):
        assertions({'data': {'records': [record(status=6)]}},
                   {'$.data.records': {'op': 'all', 'rules': {'$.status': status}}})
