"""API fixtures and read-only recording discovery for a unique test room."""
import json
import secrets

import allure
from common.record_list_contract import validate_records
import requests

from common.request_util import RequestUtil

from .config import MODES, EnvironmentBlocked


class DesktopApiClient(RequestUtil):
    """Reuse auth/attachment helpers without loading legacy sample variables."""
    def __init__(self, config):
        self.session = requests.Session()
        self.base_url = config.get('api', 'base_url')
        self.timeout = config.getint('api', 'timeout', 30)
        self.extract_dict, self.case_cache = {}, {}


def same_id(actual, expected):
    return actual is not None and str(actual) == str(expected)


def report_body(value):
    if isinstance(value, dict):
        return {key: '[redacted]' if key.lower() in ('password', 'authorization', 'secret', 'token')
                else report_body(item) for key, item in value.items()}
    if isinstance(value, list):
        return [report_body(item) for item in value]
    return value


def boolean(value):
    if value in (True, 1, '1', 'true', 'True'):
        return True
    if value in (False, 0, '0', 'false', 'False'):
        return False
    raise AssertionError(f'非法布尔值: {value!r}')


class RecordingApi:
    def __init__(self, client):
        self.client = client

    def call(self, method, path, data=None, accepted=('0',)):
        with allure.step(f'接口：{method} {path}'):
            url = self.client._normalize_url(path)
            headers = self.client._normalize_headers({}, default_content_type=method != 'GET')
            allure.attach(json.dumps({'method': method, 'url': url, 'parameters': report_body(data or {}),
                                      'headers': {k: '[redacted]' if k.lower() == 'authorization' else v
                                                  for k, v in headers.items()}}, ensure_ascii=False, indent=2),
                          '实际接口请求', allure.attachment_type.JSON)
            kwargs = {'params' if method == 'GET' else 'json': data or {}}
            response = self.client.session.request(method, url, headers=headers,
                                                   timeout=self.client.timeout, verify=False, **kwargs)
            try:
                result = response.json()
            except ValueError:
                allure.attach(response.text, f'响应（HTTP {response.status_code}）', allure.attachment_type.TEXT)
                raise AssertionError(f'接口未返回JSON: {path}')
            # User queries may return a password digest; it is not needed for
            # this suite and must not be published in reports/logs.
            allure.attach(json.dumps(report_body(result), ensure_ascii=False, indent=2),
                          f'响应（HTTP {response.status_code}）', allure.attachment_type.JSON)
            assert response.status_code == 200, f'HTTP {response.status_code}: {path}'
            assert str(result.get('code')) in accepted, f'{path}: {report_body(result)}'
            return result

    def pages(self, method, path, data):
        result, seen = [], set()
        for number in range(1, 101):
            page = self.call(method, path, {**data, 'pageNumber': number, 'pageSize': 100})['data']
            assert isinstance(page, dict) and isinstance(page.get('records'), list), '分页结构错误'
            rows = page['records']
            fingerprint = json.dumps(rows, sort_keys=True, ensure_ascii=False)
            assert not rows or fingerprint not in seen, '接口重复返回同一页'
            seen.add(fingerprint)
            result.extend(rows)
            total = page.get('total')
            if total is not None and len(result) >= int(total):
                assert len(result) == int(total), '分页总数不一致'
                return result
            if not rows or page.get('pages') is not None and number >= int(page['pages']):
                assert total is None or len(result) == int(total), '分页提前结束'
                return result
        raise AssertionError('超过分页查询上限')

    def user(self, account):
        rows = self.pages('POST', '/api/v1/user/list', {'searchKey': account, 'searchType': 1})
        users = [row for row in rows if row.get('userName') == account]
        assert len(users) == 1 and int(users[0]['userId']) > 0, '固定账号A必须存在且唯一'
        return {'userName': account, 'userId': int(users[0]['userId'])}

    def check_recording_capability(self):
        """Read-only probe before allocating a test room on an old server."""
        try:
            self.call('GET', '/api/v1/room/record-summaries/room',
                      {'roomId': 2147483000, 'type': 1, 'pageNumber': 1, 'pageSize': 1},
                      accepted=('0', '1021', '0002'))
        except AssertionError as exc:
            raise EnvironmentBlocked('当前API环境不支持本套件录制摘要查询或接口异常，未创建会议室: ' + str(exc)) from exc

    def department(self):
        rows = self.pages('POST', '/api/v1/department/list', {})
        roots = [row for row in rows if same_id(row.get('parentDepartId'), 0)]
        assert len(roots) == 1, '当前环境应有唯一根组织；不能任意选取列表第一条'
        root = roots[0]
        assert int(root['departId']) > 0
        return {'departId': int(root['departId']), 'departName': root.get('departName')}

    def create_room(self, name, department_id):
        response = self.call('POST', '/api/v1/room/addRoomInfo', {
            'roomName': name, 'verifyMode': 1, 'maxUserCount': 10, 'autoRecord': 1,
            'roomMode': 'standard', 'meetingMinutes': False, 'terminalReInvite': False,
            'departId': department_id})
        room = response['data']
        assert int(room['roomId']) > 0
        return int(room['roomId'])

    def create_batch_users(self, prefix, department_id):
        # A is never included: keep its remembered client credentials intact.
        response = self.call('POST', '/api/v1/user/addBatch', {
            'userName': prefix, 'password': 'Dr9!' + secrets.token_hex(10),
            'passwordType': 0, 'number': 2, 'departId': department_id, 'adminRole': 2})
        rows = response['data']
        assert isinstance(rows, list) and len(rows) == 2, '独立前缀应成功新增2个测试账号'
        assert len({row['userName'] for row in rows}) == 2
        users = []
        for row in rows:
            assert row['userName'].startswith(prefix) and same_id(row['departId'], department_id)
            # addBatch on legacy servers returns DTOs with userId=null even
            # though insertion succeeded. Query by the returned exact name.
            actual = self.user(row['userName'])
            users.append(actual)
        return users

    def authorize(self, room_id, user, batch_users):
        assignments = [{'userName': user['userName'], 'userId': user['userId'], 'meetingRole': 3}]
        assignments += [{**row, 'meetingRole': 3 if index == 0 else 2} for index, row in enumerate(batch_users)]
        assert len({row['userName'] for row in assignments}) == len(assignments), '账号A不应与批量测试账号重复'
        self.call('POST', '/api/v1/room/authUser', {
            'roomId': room_id, 'authType': '1',
            'roomUserStr': '#'.join(f"{row['userName']},{row['meetingRole']}" for row in assignments)})
        return assignments

    def configure(self, mode, room_id, user):
        record_mode, extra = MODES[mode]
        body = {'roomId': room_id, 'standard': False, 'autoRecord': True,
                'recordMode': record_mode, 'recordVideoResolution': 2,
                'dataDisplayMode': 1, 'videoDisplayMode': 3, 'recordLayoutMode': 1,
                'recordFileSlice': False, 'sliceInterval': 60, 'endRecordInterval': 60,
                'watermarkSwitch': [False, False, False], 'watermarkText': '',
                'watermarkTextCss': '{}', 'timestampInfoLocation': 3,
                'watermarkPicture': '', 'watermarkPictureCss': '{}',
                'enableExtFullRecord': extra}
        if mode != 'full':
            body['recordUsers'] = [user['userId']]
        self.call('POST', '/api/v1/room/editRoomRecordSettings', body)
        configured = self.call('GET', '/api/v1/room/queryRoomRecordSettings', {'roomId': room_id})['data']
        assert same_id(configured.get('roomId'), room_id), '回读会议室不匹配'
        assert int(configured['recordMode']) == record_mode
        assert boolean(configured['autoRecord']) and not boolean(configured['recordFileSlice'])
        if mode != 'full':
            assert boolean(configured['enableExtFullRecord']), '额外全局录制未开启'
            ids = [value.get('userId') if isinstance(value, dict) else value
                   for value in configured.get('recordUsers', [])]
            assert sorted(map(str, ids)) == [str(user['userId'])], '指定录制用户不匹配'
        return configured

    def verify_authorizations(self, room_id, assignments):
        for user in assignments:
            authorized = self.call('GET', '/api/v1/room/roomList/' + user['userName'])['data']
            assert any(same_id(item.get('roomId'), room_id) for item in authorized), '目标用户未获得本轮会议权限: ' + user['userName']

    def control(self, room_id, operation, param=None):
        result = self.call('POST', f'/api/v1/control/{room_id}', {'operate': operation, 'param': param or {}})['data']
        assert isinstance(result, dict) and result.get('result') == 0, f'{operation}未成功: {result}'
        return result

    def joined(self, room_id, user):
        body = self.control(room_id, 'USER_INFO', {'userId': user['userId']})
        matches = [row for row in body.get('userInfo', []) if same_id(row.get('userId'), user['userId'])]
        assert len(matches) == 1 and matches[0].get('userName') == user['userName'], '实际入会用户不匹配'
        assert int(matches[0].get('managerState', 0)) == 2, '实际入会用户不是管理员'
        return matches[0]

    def closed(self, room_id):
        body = self.call('POST', f'/api/v1/control/{room_id}',
                         {'operate': 'MEETING_INFO', 'param': {}}, accepted=('0', '4014'))
        return str(body['code']) == '4014'

    def recording_snapshot(self, room_id, started_at):
        groups = {}
        # meetingMinutes=false produces type=1, but accept servers returning type=3.
        for kind in (1, 3):
            for row in self.pages('GET', '/api/v1/room/record-summaries/room',
                                  {'roomId': room_id, 'type': kind, 'beginTime': started_at}):
                assert same_id(row.get('roomId'), room_id), '录制摘要来自其他会议室'
                assert int(row.get('type', 0)) in (1, 3), '录制摘要不是录制类型'
                assert row.get('groupId'), '录制摘要没有groupId'
                groups[row['groupId']] = row
        snapshot = []
        for group, row in groups.items():
            tasks = self.pages('GET', f'/api/v1/room/record-summaries/{group}/record-tasks', {})
            files = self.pages('GET', f'/api/v1/room/record-summaries/{group}/records', {})
            snapshot.append({'summary': row, 'tasks': tasks, 'files': files})
        return snapshot


def recordings_ready(groups, mode, user_id, protocol_version='4.40.1'):
    """No fixed file count: all discovered tasks must finish with matching files."""
    if not groups:
        return False
    scopes = set()
    for group in groups:
        tasks, files = group['tasks'], group['files']
        if not tasks or not files:
            return False
        for task in tasks:
            if int(task['status']) not in ((3,4,6) if protocol_version == '4.40.1' else (1,2,6)):
                raise AssertionError(f'录制任务失败或未知状态: {task}')
            if int(task['status']) != 6:
                return False
            if not task.get('recordId') or not any(same_id(f.get('recordId'), task['recordId']) for f in files):
                return False
        for file in files:
            if int(file['status']) not in ((3,4,6) if protocol_version == '4.40.1' else (1,2,6)):
                raise AssertionError(f'录制文件失败或未知状态: {file}')
            if int(file['status']) != 6:
                return False
            assert file.get('recordId') and file.get('fileId'), '完成的录制文件缺少标识'
            validate_records([file],protocol=protocol_version)
            scope = int(file['recordScope'])
            if scope == 2:
                assert same_id(file.get('userId'), user_id), '单用户文件不属于A'
            else:
                assert scope == 1 and int(file.get('userId', -1)) == 0, '全局录制元数据错误'
            scopes.add(scope)
    return {1, 2}.issubset(scopes) if mode == 'user-split' else 1 in scopes
