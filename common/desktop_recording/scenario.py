"""Three recording scenarios, explicit state checks and durable manual handoff."""
import hashlib
import json
import os
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import allure

from .api import recordings_ready
from .config import EnvironmentBlocked, MODES

CN_TIME = timezone(timedelta(hours=8))


def now():
    return datetime.now(CN_TIME).isoformat(timespec='milliseconds')


class Journal:
    def __init__(self, folder, mode, settings):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=False)
        self.data = {'run_id': self.folder.name, 'scenario': mode, 'started_at': now(),
                     'automated_status': 'running', 'manual_status': '待验收',
                     'settings': settings.evidence(), 'actions': [], 'groups': [],
                     'cleanup_errors': [], 'manual_checks': {
                         item: '待验收' for item in ('下载正常', '文件播放正常', '摄像头及共享内容',
                                                      '影音声音画面', '停止和重录时间', '录制模式及额外全局产物', '无串会串轮次')}}
        self.save()

    def save(self):
        content = json.dumps(self.data, ensure_ascii=False, indent=2)
        temp = self.folder / 'handoff.json.tmp'
        temp.write_text(content, encoding='utf-8')
        temp.replace(self.folder / 'handoff.json')
        text = lambda value: str(value).replace('|', '\\|').replace('\n', ' ')
        lines = ['# 单用户录制人工验收', '', '人工验收：待验收（自动通过不代表人工验收通过）', '',
                 f"运行编号：{self.data['run_id']}", f"模式：{self.data['scenario']}",
                 f"自动检查：{self.data['automated_status']}",
                 '执行范围：' + self.data.get('execution_scope', 'initializing'),
                 '说明：' + self.data.get('acceptance_note', '文件下载、播放和内容均待人工验收'),
                 '会议信息：' + text(self.data.get('fixture', {})), '',
                 '## 录制产物', '', '| groupId | recordId | fileId | userId | 范围 | 状态 | 时长 | 下载地址 playUrl | 播放地址 videoPlayUrl |',
                 '|---|---|---|---|---|---|---|---|---|']
        for group in self.data['groups']:
            for file in group['files']:
                values = [group['summary']['groupId'], *[file.get(k, '') for k in
                          ('recordId', 'fileId', 'userId', 'recordScope', 'status', 'duration')],
                          file.get('playUrl', ''), file.get('videoPlayUrl', '')]
                lines.append('| ' + ' | '.join(map(text, values)) + ' |')
        lines += ['', '合流与额外全局产物可能无法仅凭元数据区分，请对照任务、文件及实际内容人工确认。',
                  '本工具不下载、不播放文件。完整配置、时间线、失败原因和所有任务见 handoff.json。', '',
                  '## 人工核查', '']
        lines += [f'- [ ] {key}；结果/备注：' for key in self.data['manual_checks']]
        lines += ['', '验收人：', '验收时间：', '最终结论：待验收', '']
        (self.folder / 'handoff.md').write_text('\n'.join(lines), encoding='utf-8')

    @contextmanager
    def step(self, name):
        action = {'name': name, 'started_at': now(), 'status': 'running'}
        self.data['actions'].append(action)
        self.save()
        with allure.step(name):
            try:
                yield
                action['status'] = 'passed'
            except BaseException as exc:
                action.update(status='failed', error=f'{type(exc).__name__}: {exc}')
                raise
            finally:
                action['finished_at'] = now()
                self.save()

    def attach(self):
        self.save()
        for filename, kind in [('handoff.json', allure.attachment_type.JSON), ('handoff.md', allure.attachment_type.TEXT)]:
            allure.attach.file(str(self.folder / filename), name=filename, attachment_type=kind)


class RecordingScenarioRunner:
    def __init__(self, settings, api, desktop, output, sleep=time.sleep, monotonic=time.monotonic):
        self.settings, self.api, self.desktop = settings, api, desktop
        self.output = Path(output)
        self.sleep, self.monotonic = sleep, monotonic
        self.cleanup_failed = False

    def _wait(self, predicate, timeout, message):
        deadline = self.monotonic() + timeout
        last = ''
        while True:
            try:
                if predicate():
                    return
            except AssertionError as exc:
                last = str(exc)
            if self.monotonic() >= deadline:
                raise AssertionError(message + (': ' + last if last else ''))
            self.sleep(min(0.5, max(0, deadline-self.monotonic())))

    def _delay(self, seconds):
        deadline = self.monotonic() + seconds
        while self.monotonic() < deadline:
            self.sleep(min(1, deadline-self.monotonic()))

    def run(self, mode, prepare_only=False):
        if mode not in MODES:
            raise ValueError('未知录制模式: ' + mode)
        journal = Journal(self.output / (mode + '-' + uuid.uuid4().hex[:10]), mode, self.settings)
        journal.data['execution_scope'] = 'api-preparation-only' if prepare_only else 'end-to-end'
        sharing = False
        try:
            if self.cleanup_failed:
                raise EnvironmentBlocked('上个场景无法确认已退出测试会议，停止后续场景')
            if not prepare_only:
                with journal.step('前置：检查配置、素材、客户端及录制查询能力'):
                    if not self.settings.enabled:
                        raise EnvironmentBlocked('[desktop_recording] enabled=false，专用套件未启用')
                    self.settings.validate_files()
                    self.desktop.ready()
                    self.api.check_recording_capability()
                    journal.data['assets'] = [{'path': str(path), 'bytes': path.stat().st_size,
                                              'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
                                             for path in (self.settings.document, self.settings.media)]
            with journal.step('接口前置1：查询组织列表并提取根组织'):
                department = self.api.department()
                journal.data['department'] = department
            with journal.step('检查固定账号A（不修改账号或密码）'):
                user = self.api.user(self.settings.account)
            with journal.step('接口前置2：创建本轮独立会议室'):
                name = 'DR-' + mode + '-' + uuid.uuid4().hex[:12]
                room_id = self.api.create_room(name, department['departId'])
                fixture = {'room_id': room_id, 'room_name': name, 'user': user, 'mode': mode}
                journal.data['fixture'] = fixture
                journal.save()
            with journal.step('接口前置3：按独立前缀批量新增授权测试账号'):
                fixture['batch_users'] = self.api.create_batch_users('dr' + uuid.uuid4().hex[:14], department['departId'])
            with journal.step('接口前置4：授权A及本轮批量账号'):
                fixture['authorizations'] = self.api.authorize(room_id, user, fixture['batch_users'])
            with journal.step('接口前置5/6：配置录制模式并查询回读'):
                fixture['record_settings'] = self.api.configure(mode, room_id, user)
            with journal.step('结果验证：逐个查询授权用户的会议权限'):
                self.api.verify_authorizations(room_id, fixture['authorizations'])
            if prepare_only:
                journal.data['automated_status'] = 'prepared'
                journal.data['acceptance_note'] = '仅六步API前置通过；未入会、未录制、未验证文件'
                return journal.data
            with journal.step('客户端：选择本轮会议室并入会'):
                self.desktop.join(fixture)
                self._wait(lambda: bool(self.api.joined(room_id, user)),
                           self.settings.timings['join_timeout'], 'API未确认A以管理员身份入会')
                journal.data['meeting'] = self.api.control(room_id, 'MEETING_INFO')
                self.desktop.capture('本轮会议身份')
            with journal.step('客户端：开启摄像头并确认自动录制'):
                self.desktop.camera()
                self._wait(lambda: any(int(v.get('state', 0)) == 2 for v in
                                       self.api.joined(room_id, user).get('videoState', [])),
                           self.settings.timings['action_timeout'], '摄像头未广播')
                self.desktop.wait('recording_on')
                self._wait(lambda: int(self.api.control(room_id, 'MEETING_INFO')['recordState']) == 2,
                           self.settings.timings['action_timeout'], '自动录制未开启')
                self.desktop.capture('摄像头及自动录制')
            for kind in ('screen', 'whiteboard', 'document', 'media'):
                with journal.step('客户端：共享-' + kind):
                    self.desktop.share(kind)
                    sharing = True
                    self.desktop.capture('共享-' + kind)
                    self._delay(self.settings.timings['share_duration'])
                with journal.step('客户端：停止共享-' + kind):
                    self.desktop.stop_share()
                    sharing = False
                    self.desktop.capture('停止共享-' + kind)
                    self._delay(self.settings.timings['between_share_wait'])
            if mode == 'full':
                with journal.step('客户端：停止录制并等待（仅完整录制）'):
                    self.desktop.recording(False)
                    self._wait(lambda: int(self.api.control(room_id, 'MEETING_INFO')['recordState']) == 0,
                               self.settings.timings['action_timeout'], '录制未停止')
                    journal.data['record_stop_at'] = now()
                    self.desktop.capture('停止录制')
                    self._delay(self.settings.timings['record_stop_wait'])
                with journal.step('客户端：重新录制并保持（仅完整录制）'):
                    self.desktop.recording(True)
                    self._wait(lambda: int(self.api.control(room_id, 'MEETING_INFO')['recordState']) == 2,
                               self.settings.timings['action_timeout'], '重新录制未开启')
                    journal.data['record_restart_at'] = now()
                    self.desktop.capture('重新录制')
                    self._delay(self.settings.timings['record_restart_duration'])
            else:
                with journal.step('指定用户模式：只验证自动录制，不操作录制按钮'):
                    assert int(self.api.control(room_id, 'MEETING_INFO')['recordState']) == 2, '自动录制未持续'
                    journal.data['manual_recording'] = '不适用：指定用户合流/分流禁止手动录制'
            with journal.step('客户端：结束会议'):
                self.desktop.end()
                self._wait(lambda: self.api.closed(room_id), self.settings.timings['action_timeout'], '会议仍处于开启状态')
                journal.data['meeting_end_at'] = now()
                self.desktop.capture('已结束本轮会议')
            with journal.step('接口：收集本轮录制任务并等待编码完成'):
                self._collect(journal, mode, room_id, user['userId'])
            journal.data['automated_status'] = 'passed'
        except BaseException as exc:
            journal.data.update(automated_status='blocked' if isinstance(exc, EnvironmentBlocked) else 'failed',
                                error=f'{type(exc).__name__}: {exc}')
            self.desktop.capture('失败现场')
            if self.desktop.room_confirmed:
                if sharing:
                    try:
                        self.desktop.stop_share()
                    except Exception as cleanup_error:
                        journal.data['cleanup_errors'].append(str(cleanup_error))
                try:
                    self.desktop.end()
                    room_id = journal.data['fixture']['room_id']
                    self._wait(lambda: self.api.closed(room_id), self.settings.timings['action_timeout'],
                               '收尾未确认本轮会议关闭')
                except Exception as cleanup_error:
                    self.cleanup_failed = True
                    journal.data['cleanup_errors'].append(str(cleanup_error))
            raise
        finally:
            journal.data['finished_at'] = now()
            journal.attach()
        return journal.data

    def _collect(self, journal, mode, room_id, user_id):
        deadline = self.monotonic() + self.settings.timings['encode_timeout']
        # Unique newly-created room is the primary ownership evidence. The
        # timestamp supplements it; do not choose an unrelated first record.
        started = datetime.fromisoformat(journal.data['started_at']).strftime('%Y-%m-%d %H:%M:%S')
        stable = None
        while True:
            groups = self.api.recording_snapshot(room_id, started)
            journal.data['groups'] = groups
            journal.data['last_encoding_check_at'] = now()
            journal.save()
            meeting_id = journal.data.get('meeting', {}).get('meetingId')
            for group in groups:
                summary = group['summary']
                assert str(summary['roomId']) == str(room_id), '录制串会'
                if summary.get('startTime'):
                    group_start = datetime.fromisoformat(summary['startTime'].replace('Z', '+00:00'))
                    if group_start.tzinfo is None:
                        group_start = group_start.replace(tzinfo=CN_TIME)
                    lower = datetime.fromisoformat(journal.data['started_at'])-timedelta(seconds=5)
                    upper = datetime.fromisoformat(journal.data['meeting_end_at'])+timedelta(seconds=5)
                    assert lower <= group_start <= upper, '录制摘要时间不属于本轮会议窗口'
                if summary.get('meetingId') and meeting_id:
                    assert summary['meetingId'] == meeting_id, '录制会议实例不匹配'
            from common.api_versions import normalize
            ready = recordings_ready(groups, mode, user_id, normalize(os.environ.get('CES_DESKTOP_VERSION','4.40.1')))
            signature = sorted((g['summary']['groupId'], str(f['recordId']), str(f['fileId']))
                               for g in groups for f in g['files']) if ready else None
            if ready and signature == stable:
                return
            stable = signature
            if self.monotonic() >= deadline:
                raise AssertionError('录制编码超时或指定用户/额外全局录制产物不完整，见最后查询证据')
            self._delay(min(self.settings.timings['encode_poll_interval'], deadline-self.monotonic()))
