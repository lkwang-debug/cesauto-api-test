import copy
import json
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest

from common.desktop_recording.api import RecordingApi, recordings_ready
from common.desktop_recording.config import EnvironmentBlocked, MODES, Settings, TIMINGS, media_duration
from common.desktop_recording.scenario import RecordingScenarioRunner
from common.desktop_recording.suite import run_suite
from common.desktop_recording.windows import REQUIRED, WindowsDesktop, validate_profile


class Config:
    config_file = 'data/config.ini'

    def __init__(self, values=None):
        self.values = {'account_username': 'A', 'client_exe_path': 'client.exe',
                       'document_file': 'a.pptx', 'media_file': 'a.mp4', **(values or {})}

    def get(self, section, key, default=None):
        return self.values.get(key, default)

    def getboolean(self, section, key, default=False):
        return str(self.values.get(key, default)).lower() == 'true'


@pytest.fixture
def settings(tmp_path):
    paths = [tmp_path / name for name in ('client.exe', 'a.pptx', 'a.mp4', 'profile.json')]
    for path in paths:
        path.write_text('{}', encoding='utf-8')
    mvhd = struct.pack('>I4s', 28, b'mvhd') + b'\0'*12 + struct.pack('>II', 1000, 30000)
    paths[2].write_bytes(struct.pack('>I4s', len(mvhd)+8, b'moov') + mvhd)
    return Settings(True, paths[0], 'A', paths[1], paths[2], paths[3], dict(TIMINGS))


class Clock:
    def __init__(self):
        self.value = 0

    def now(self):
        return self.value

    def sleep(self, seconds):
        assert seconds >= 0
        self.value += seconds


def groups(user_id=7, split=False):
    files = [{'recordId': 'global', 'fileId': 'f-global', 'userId': 0,
              'recordScope': 1, 'status': 6, 'playUrl': 'https://test.invalid/file',
              'videoPlayUrl': 'https://test.invalid/play', 'recordFileName': 'global.mp4', 'mediaType': 'MP4', 'duration': 30, 'md5': 'a'*32}]
    if split:
        files.append({'recordId': 'single', 'fileId': 'f-single', 'userId': user_id,
                      'recordScope': 2, 'status': 6, 'playUrl': 'https://test.invalid/single',
                      'videoPlayUrl': 'https://test.invalid/play-single', 'recordFileName': 'single.mp4', 'mediaType': 'MP4', 'duration': 30, 'md5': 'b'*32})
    return [{'summary': {'roomId': 7654, 'groupId': 'group'},
             'tasks': [{'recordId': f['recordId'], 'status': 6} for f in files], 'files': files}]


class FakeApi:
    def __init__(self, mode='full'):
        self.mode = mode
        self.recording = 2
        self.ended = False
        self.created = 0
        self.snapshots = None

    def user(self, account):
        return {'userName': account, 'userId': 7}

    def check_recording_capability(self):
        pass

    def department(self):
        return {'departId': 42, 'departName': 'test'}

    def create_room(self, name, department_id):
        self.created += 1
        assert department_id == 42
        assert name.startswith('DR-')
        return 7654

    def create_batch_users(self, prefix, department_id):
        return [{'userName': prefix+'00', 'userId': 8}, {'userName': prefix+'01', 'userId': 9}]

    def authorize(self, room, user, batch):
        return [{**user, 'meetingRole': 3}, {**batch[0], 'meetingRole': 3}, {**batch[1], 'meetingRole': 2}]

    def verify_authorizations(self, room, assignments):
        pass

    def configure(self, mode, room_id, user):
        assert room_id == 7654 and user['userId'] == 7
        return {'recordMode': MODES[mode][0], 'enableExtFullRecord': mode != 'full'}

    def joined(self, room, user):
        return {'userName': 'A', 'userId': 7, 'managerState': 2, 'videoState': [{'state': 2}]}

    def control(self, room, operation, param=None):
        assert room == 7654 and operation == 'MEETING_INFO'
        return {'meetingId': 'meeting-1', 'recordState': self.recording}

    def closed(self, room):
        return self.ended

    def recording_snapshot(self, room, started):
        assert room == 7654 and started
        return copy.deepcopy(self.snapshots if self.snapshots is not None else groups(split=self.mode == 'user-split'))


class FakeDesktop:
    def __init__(self, api, fail=None):
        self.api, self.fail = api, fail
        self.room_confirmed = False
        self.events = []

    def ready(self):
        self.events.append('ready')
        if self.fail == 'account':
            raise EnvironmentBlocked('账号不匹配')

    def join(self, fixture):
        self.room_confirmed = True
        self.events.append('join')

    def camera(self):
        self.events.append('camera')

    def wait(self, name):
        self.events.append(name)

    def share(self, kind):
        self.events.append('share-' + kind)
        if self.fail == kind:
            raise EnvironmentBlocked('共享失败')

    def stop_share(self):
        self.events.append('stop_share')

    def recording(self, enabled):
        self.events.append('record-' + str(enabled))
        self.api.recording = 2 if enabled else 0

    def end(self):
        self.events.append('end')
        if self.fail == 'cleanup':
            raise EnvironmentBlocked('结束会议失败')
        self.room_confirmed = False
        self.api.ended = True

    def capture(self, label):
        pass


@pytest.mark.parametrize('mode', list(MODES))
def test_three_modes_complete_and_manual_acceptance_remains_pending(settings, tmp_path, mode):
    api, clock = FakeApi(mode), Clock()
    desktop = FakeDesktop(api)
    runner = RecordingScenarioRunner(settings, api, desktop, tmp_path / 'runs', clock.sleep, clock.now)
    result = runner.run(mode)
    assert result['automated_status'] == 'passed' and result['manual_status'] == '待验收'
    if mode == 'full':
        assert desktop.events.index('record-False') < desktop.events.index('record-True') < desktop.events.index('end')
        assert result['record_stop_at'] and result['record_restart_at']
    else:
        assert 'record-False' not in desktop.events and 'record-True' not in desktop.events
        assert 'record_stop_at' not in result and 'record_restart_at' not in result
    assert [e for e in desktop.events if e.startswith('share-')] == [
        'share-screen', 'share-whiteboard', 'share-document', 'share-media']
    assert desktop.events.count('stop_share') == 4
    assert clock.value >= (60 if mode == 'full' else 40) + TIMINGS['encode_poll_interval']
    folder = next((tmp_path / 'runs').iterdir())
    assert (folder / 'handoff.json').is_file() and (folder / 'handoff.md').is_file()
    assert all(value == '待验收' for value in result['manual_checks'].values())


@pytest.mark.parametrize('kind', ['missing', 'account', 'disabled'])
def test_preflight_failures_never_create_a_room(settings, tmp_path, kind):
    api, clock = FakeApi(), Clock()
    if kind == 'missing':
        settings.document.unlink()
    if kind == 'disabled':
        from dataclasses import replace
        settings = replace(settings, enabled=False)
    runner = RecordingScenarioRunner(settings, api, FakeDesktop(api, 'account' if kind == 'account' else None),
                                    tmp_path / 'runs', clock.sleep, clock.now)
    with pytest.raises(EnvironmentBlocked):
        runner.run('full')
    assert api.created == 0
    result = json.loads(next((tmp_path / 'runs').glob('*/handoff.json')).read_text(encoding='utf-8'))
    assert result['automated_status'] == 'blocked' and result['error']


def test_share_failure_preserves_cause_and_attempts_to_end_only_own_room(settings, tmp_path):
    api, clock = FakeApi(), Clock()
    desktop = FakeDesktop(api, 'document')
    runner = RecordingScenarioRunner(settings, api, desktop, tmp_path / 'runs', clock.sleep, clock.now)
    with pytest.raises(EnvironmentBlocked, match='共享失败'):
        runner.run('full')
    assert desktop.events[-1] == 'end'
    assert 'record-True' not in desktop.events


def test_failed_cleanup_blocks_next_scenario(settings, tmp_path):
    api, clock = FakeApi(), Clock()
    desktop = FakeDesktop(api, 'cleanup')
    runner = RecordingScenarioRunner(settings, api, desktop, tmp_path / 'runs', clock.sleep, clock.now)
    with pytest.raises(EnvironmentBlocked):
        runner.run('full')
    assert runner.cleanup_failed
    with pytest.raises(EnvironmentBlocked, match='停止后续场景'):
        runner.run('user-split')
    assert api.created == 1


def test_encoding_timeout_preserves_latest_snapshot(settings, tmp_path):
    api, clock = FakeApi(), Clock()
    api.snapshots = []
    runner = RecordingScenarioRunner(settings, api, FakeDesktop(api), tmp_path / 'runs', clock.sleep, clock.now)
    with pytest.raises(AssertionError, match='编码超时'):
        runner.run('full')
    doc = json.loads(next((tmp_path / 'runs').glob('*/handoff.json')).read_text(encoding='utf-8'))
    assert doc['groups'] == [] and doc['last_encoding_check_at']


def test_cross_room_snapshot_never_passes(settings, tmp_path):
    api, clock = FakeApi(), Clock()
    api.snapshots = groups()
    api.snapshots[0]['summary']['roomId'] = 10000
    runner = RecordingScenarioRunner(settings, api, FakeDesktop(api), tmp_path / 'runs', clock.sleep, clock.now)
    with pytest.raises(AssertionError, match='串会'):
        runner.run('full')


@pytest.mark.parametrize('value', ['0', '-1', 'nan', 'inf', 'bad'])
def test_invalid_timing_is_rejected(value):
    with pytest.raises(ValueError):
        Settings.load(Config({'share_duration': value}))


@pytest.mark.parametrize('account', ['', 'A,B', 'A#B', 'A\nB'])
def test_invalid_account_is_rejected(account):
    with pytest.raises(ValueError):
        Settings.load(Config({'account_username': account}))


def test_relative_paths_are_resolved_against_project_root():
    from common.desktop_recording.config import ROOT
    setting = Settings.load(Config())
    assert setting.document == ROOT / 'a.pptx'
    assert (ROOT / 'run_tests.py').is_file()


def test_media_duration_is_checked_before_any_fixture_creation(settings):
    assert media_duration(settings.media) == 30
    settings.timings['share_duration'] = 31
    with pytest.raises(EnvironmentBlocked, match='时长'):
        settings.validate_files()


def test_invalid_mp4_does_not_pass_as_a_shareable_asset(settings):
    settings.media.write_bytes(b'not an mp4')
    with pytest.raises(EnvironmentBlocked, match='时长'):
        settings.validate_files()


def test_uncalibrated_profile_cannot_execute_actions():
    profile = {'calibrated': False, 'locators': {k: [{'uia': {'title_re': '^test$'}}] for k in REQUIRED}}
    with pytest.raises(EnvironmentBlocked, match='校准'):
        validate_profile(profile)


def test_relative_locator_cycle_is_rejected_before_client_actions():
    profile = {'calibrated': True, 'locators': {k: [{'uia': {'title_re': '^test$'}}] for k in REQUIRED}}
    profile['locators']['join_button'][0]['relative_to'] = 'room_item'
    profile['locators']['room_item'][0]['relative_to'] = 'join_button'
    with pytest.raises(ValueError, match='循环'):
        validate_profile(profile)


def test_image_locator_requires_calibrated_window_size(tmp_path):
    template = tmp_path / 'template.png'
    template.write_bytes(b'example')
    profile = {'calibrated': True, 'locators': {k: [{'uia': {'title_re': '^test$'}}] for k in REQUIRED}}
    profile['locators']['share_button'] = [{'image': str(template)}]
    with pytest.raises(ValueError, match='window_size'):
        validate_profile(profile)


def test_dynamic_room_patterns_are_escaped_and_not_replaced_by_static_image(settings):
    driver = WindowsDesktop(settings, {})
    driver.context.update(room_id=1234, room_name='DR-a.b')
    import re
    assert re.fullmatch(driver._pattern('^{room_name}$'), 'DR-a.b')
    assert not re.fullmatch(driver._pattern('^{room_name}$'), 'DR-axb')
    pattern = driver._pattern(r'(?<!\d){room_id}(?!\d)')
    assert re.search(pattern, '会议号1234') and not re.search(pattern, '912345')


def test_record_toggle_is_not_retried_when_verification_times_out(settings):
    driver = WindowsDesktop(settings, {})
    driver.context['record_mode'] = 1
    clicked = []
    driver.present = lambda name: False
    driver.click = clicked.append
    driver.wait = lambda name: (_ for _ in ()).throw(EnvironmentBlocked('状态超时'))
    with pytest.raises(EnvironmentBlocked):
        driver.recording(True)
    assert clicked == ['record_start']


@pytest.mark.parametrize('record_mode', [None, 4, 8])
@pytest.mark.parametrize('enabled', [True, False])
def test_specified_user_modes_never_click_a_record_button(settings, record_mode, enabled):
    driver = WindowsDesktop(settings, {})
    driver.context['record_mode'] = record_mode
    driver.present = lambda *args: pytest.fail('禁止检查或操作录制按钮')
    driver.click = lambda *args: pytest.fail('禁止点击录制按钮')
    with pytest.raises(EnvironmentBlocked, match='指定用户模式禁止'):
        driver.recording(enabled)


@pytest.mark.parametrize('kind,title,width,height,accepted', [
    ('HtmlHandle', 'HtmlHandle', 6, 6, False),
    ('PerryShadowWnd', '', 970, 635, False),
    ('tooltips_class32', '', 235, 44, False),
    ('UnknownTip', '', 235, 44, False),
    ('MeetingFrontHomeView', '好视通云会议', 960, 625, True),
    ('#32770', '打开', 800, 600, True),
    ('ShareToolbar', '屏幕共享', 600, 44, True),
])
def test_noninteractive_helper_windows_are_not_screenshot_targets(settings, kind, title, width, height, accepted):
    driver = WindowsDesktop(settings, {})
    window = SimpleNamespace(class_name=lambda: kind, window_text=lambda: title,
                             rectangle=lambda: SimpleNamespace(width=lambda: width, height=lambda: height))
    assert driver.action_window(window) is accepted


def test_pending_task_without_file_cannot_hide_behind_a_completed_file():
    snapshot = groups()
    snapshot[0]['tasks'].append({'recordId': 'pending', 'status': 2})
    assert not recordings_ready(snapshot, 'full', 7)


def test_api_refuses_configuration_readback_for_another_room():
    api = RecordingApi(None)
    replies = iter([{'data': None}, {'data': {'roomId': 10000}}])
    api.call = lambda *args, **kwargs: next(replies)
    with pytest.raises(AssertionError, match='会议室不匹配'):
        api.configure('full', 7654, {'userName': 'A', 'userId': 7})


def test_capability_probe_uses_reads_only_and_blocks_old_server():
    api = RecordingApi(None)
    sent = []
    def request(method, path, data, accepted):
        sent.append((method, path, data))
        raise AssertionError('HTTP 404')
    api.call = request
    with pytest.raises(EnvironmentBlocked, match='未创建会议室'):
        api.check_recording_capability()
    assert len(sent) == 1 and sent[0][0] == 'GET'


def test_capability_failure_in_preflight_never_allocates_a_room(settings, tmp_path):
    api, clock = FakeApi(), Clock()
    def unavailable():
        raise EnvironmentBlocked('接口404')
    api.check_recording_capability = unavailable
    runner = RecordingScenarioRunner(settings, api, FakeDesktop(api), tmp_path / 'runs', clock.sleep, clock.now)
    with pytest.raises(EnvironmentBlocked, match='404'):
        runner.run('full')
    assert api.created == 0


def test_scenario_preview_does_not_validate_assets_or_mutate_report(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert run_suite(Config(), '4.40', collect_only=True) == 0
    assert list(tmp_path.iterdir()) == []
    assert run_suite(Config(), '4.39.7', collect_only=True) == 2
    assert list(tmp_path.iterdir()) == []


def test_split_requires_global_and_A_specific_files():
    assert recordings_ready(groups(split=True), 'user-split', 7)
    assert not recordings_ready(groups(), 'user-split', 7)
    with pytest.raises(AssertionError, match='不属于A'):
        recordings_ready(groups(user_id=8, split=True), 'user-split', 7)


@pytest.mark.parametrize('field', ['fileId', 'recordId'])
def test_completed_files_require_identifiers(field):
    data = groups()
    data[0]['files'][0].pop(field)
    if field == 'recordId':
        assert not recordings_ready(data, 'full', 7)
    else:
        with pytest.raises(AssertionError):
            recordings_ready(data, 'full', 7)


def test_pending_and_failed_tasks_are_not_accepted_as_completed():
    data = groups()
    data[0]['tasks'][0]['status'] = 2
    assert not recordings_ready(data, 'full', 7)
    data[0]['tasks'][0]['status'] = 9
    with pytest.raises(AssertionError):
        recordings_ready(data, 'full', 7)


@pytest.mark.parametrize('mode', list(MODES))
def test_api_fixture_configuration_uses_only_A_and_checks_readback(mode):
    class Api(RecordingApi):
        def __init__(self):
            self.calls = []

        def call(self, method, path, data=None):
            self.calls.append((method, path, copy.deepcopy(data)))
            if 'queryRoomRecordSettings' in path:
                settings = self.calls[0][2]
                return {'data': copy.deepcopy(settings)}
            if 'roomList/' in path:
                return {'data': [{'roomId': 7654}]}
            return {'data': None}

    api = Api()
    api.configure(mode, 7654, {'userName': 'A', 'userId': 7})
    body = api.calls[0][2]
    assert body['autoRecord'] is True and body['recordFileSlice'] is False
    assert body['recordMode'] == MODES[mode][0]
    assert body['enableExtFullRecord'] == (mode != 'full')
    assert body.get('recordUsers', []) == ([] if mode == 'full' else [7])
    assert api.calls[1][1] == '/api/v1/room/queryRoomRecordSettings'
    assert not any('/user/batch' in path or '/user/add' in path for _, path, _ in api.calls)


def test_pagination_rejects_repeated_pages():
    api = RecordingApi(None)
    api.call = lambda *args, **kwargs: {'data': {'records': [{'userId': 7}], 'total': 2, 'pages': 2}}
    with pytest.raises(AssertionError, match='同一页'):
        api.pages('POST', '/list', {})


def test_user_password_digest_is_not_in_report_evidence():
    from common.desktop_recording.api import report_body
    body = {'data': {'records': [{'userName': 'A', 'password': 'private-digest'}]},
            'playUrl': 'https://test.invalid/file'}
    actual = report_body(body)
    assert actual['data']['records'][0]['password'] == '[redacted]'
    assert body['data']['records'][0]['password'] == 'private-digest'
    assert actual['playUrl'] == body['playUrl']


def test_cli_desktop_dispatch_does_not_collect_excel(monkeypatch):
    import run_tests
    from common.desktop_recording import suite
    monkeypatch.setattr(run_tests, 'version_plan', lambda *args: pytest.fail('不应收集Excel'))
    seen = []
    monkeypatch.setattr(suite, 'run_suite', lambda *args, **kwargs: seen.append(kwargs) or 0)
    assert run_tests.main(['--suite', 'desktop-recording', '--recording-mode', 'user-split',
                           '--test-version', '4.40', '--collect-only', '--no-open-report']) == 0
    assert seen[0]['mode'] == 'user-split' and seen[0]['collect_only']


def test_desktop_client_does_not_load_legacy_room_or_password_variables(monkeypatch):
    from common.request_util import RequestUtil
    from common.desktop_recording.api import DesktopApiClient
    from common.config_util import config_util
    monkeypatch.setattr(RequestUtil, '_init_record_variables', lambda self: pytest.fail('不应读取旧录制会议室'))
    monkeypatch.setattr(RequestUtil, '_init_control_variables', lambda self: pytest.fail('不应读取会控样本'))
    client = DesktopApiClient(config_util)
    assert client.extract_dict == {}


def test_desktop_execution_rejects_parallelism(monkeypatch):
    from desktop_tests.conftest import pytest_configure
    monkeypatch.setenv('CES_DESKTOP_RUN', '1')
    with pytest.raises(pytest.UsageError, match='串行'):
        pytest_configure(SimpleNamespace(option=SimpleNamespace(numprocesses=2)))


def test_desktop_arguments_cannot_change_an_API_suite():
    import run_tests
    with pytest.raises(SystemExit):
        run_tests.parse_args(['--suite', 'all', '--recording-mode', 'full'])


def test_prepare_only_does_not_require_client_login_or_enabled(settings, tmp_path):
    from dataclasses import replace
    api, clock = FakeApi(), Clock()
    desktop = FakeDesktop(api, 'account')
    settings = replace(settings, enabled=False)
    settings.document.unlink()
    runner = RecordingScenarioRunner(settings, api, desktop, tmp_path / 'runs', clock.sleep, clock.now)
    result = runner.run('user-split', prepare_only=True)
    assert result['automated_status'] == 'prepared'
    assert result['execution_scope'] == 'api-preparation-only'
    assert result['manual_status'] == '待验收'
    assert desktop.events == [] and result['groups'] == []
    assert api.created == 1 and len(result['fixture']['authorizations']) == 3


def test_six_interface_preparation_order_and_null_batch_ids_are_resolved():
    class Api(RecordingApi):
        def __init__(self):
            self.calls = []
            self.configured = {}

        def call(self, method, path, data=None, **kwargs):
            self.calls.append((method, path, copy.deepcopy(data)))
            if path == '/api/v1/department/list':
                return {'data': {'records': [{'departId': 42, 'parentDepartId': 0}], 'total': 1}}
            if path == '/api/v1/room/addRoomInfo':
                assert data['departId'] == 42
                return {'data': {'roomId': 7654}}
            if path == '/api/v1/user/addBatch':
                assert data['number'] == 2 and data['departId'] == 42
                return {'data': [{'userName': 'new00', 'userId': None, 'departId': 42},
                                 {'userName': 'new01', 'userId': None, 'departId': 42}]}
            if path == '/api/v1/user/list':
                name = data['searchKey']
                return {'data': {'total': 1, 'records': [{'userName': name, 'userId': {'A': 7, 'new00': 8, 'new01': 9}[name]}]}}
            if path == '/api/v1/room/editRoomRecordSettings':
                self.configured = data
            if path == '/api/v1/room/queryRoomRecordSettings':
                return {'data': self.configured}
            if path.startswith('/api/v1/room/roomList/'):
                return {'data': [{'roomId': 7654}]}
            return {'data': None}

    api = Api()
    department = api.department()
    user = api.user('A')
    room = api.create_room('DR-test', department['departId'])
    batch = api.create_batch_users('new', department['departId'])
    assigned = api.authorize(room, user, batch)
    api.configure('user-split', room, user)
    api.verify_authorizations(room, assigned)
    endpoints = ['/api/v1/department/list', '/api/v1/room/addRoomInfo', '/api/v1/user/addBatch',
                 '/api/v1/room/authUser', '/api/v1/room/editRoomRecordSettings', '/api/v1/room/queryRoomRecordSettings']
    assert [path for _, path, _ in api.calls if path in endpoints] == endpoints
    assert [u['userId'] for u in batch] == [8, 9]
    assert [u['meetingRole'] for u in assigned] == [3, 3, 2]
    authorization = next(body for _, path, body in api.calls if path.endswith('/authUser'))
    assert authorization['roomUserStr'] == 'A,3#new00,3#new01,2'


def test_UIA_regex_and_auto_id_are_filtered_without_invalid_descendant_arguments():
    control = SimpleNamespace(window_text=lambda: '云会议室', element_info=SimpleNamespace(automation_id='99'))
    calls = []
    window = SimpleNamespace(descendants=lambda **kwargs: calls.append(kwargs) or [control])
    assert WindowsDesktop.matching_controls(window, {'title_re': '^云会议室$', 'auto_id': '99', 'control_type': 'Text'}) == [control]
    assert calls == [{'control_type': 'Text'}]
