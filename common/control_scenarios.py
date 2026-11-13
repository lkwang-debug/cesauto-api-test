"""State-transition prerequisites for the legacy Excel control scenarios."""
import time

import allure
import pytest

from common.callback_server import callback_store


def dependency(case_id):
    if case_id.startswith('MC01_021') and case_id.endswith(('W', 'Q')):
        return case_id[:-1]
    return {'MC01_032': 'MC01_031', 'MC01_032_01': 'MC01_031',
            'MC99_002_01': 'MC99_002'}.get(case_id)


def control_query(client, url, operation, param, assert_util):
    body = client.post(url, indata={'operate': operation, 'param': param}).json()
    assert_util.assert_response_simple(body, {'$.code': '0', '$.data.result': 0})
    return body


def prepare_control(case_id, payload, url, client, assert_util):
    previous = dependency(case_id)
    if previous and getattr(client, 'control_case_results', {}).get(previous) != 'passed':
        pytest.skip(f'DEPENDENCY: {previous}未成功，不能验证其事件或结果')
    if not isinstance(payload, dict):
        return
    if payload.get('operate') == 'INVITE_USER':
        # The protocol requires numeric IDs; config interpolation yields strings.
        param = payload['param']
        param['users'] = [int(value) for value in param.get('users', [])]
    if not (case_id.startswith('MC01_021') and payload.get('operate') in
            ('USER_VIDEO_CONTROL', 'USER_AUDIO_CONTROL')) and case_id != 'MC99_002':
        return
    param = payload['param']
    with allure.step('前置：检查目标用户和设备状态'):
        body = client.post(url, indata={'operate': 'USER_INFO', 'param': {'userId': int(param['userId'])}}).json()
        assert_util.assert_response_simple(body, {'$.code': '0'})
        if body.get('data', {}).get('result') != 0:
            pytest.skip('ENVIRONMENT: USER_INFO未成功，目标用户不具备操作前置条件')
        users = body.get('data', {}).get('userInfo', [])
        users = [user for user in users if str(user.get('userId')) == str(param['userId'])]
        if len(users) != 1:
            pytest.skip('ENVIRONMENT: 配置的目标用户不在线；不发送操作或等待离会事件')
        if case_id == 'MC99_002':
            return
        key = 'videoState' if payload['operate'] == 'USER_VIDEO_CONTROL' else 'audioState'
        target = param[key]
        devices = [device for device in users[0].get(key, [])
                   if str(device.get('deviceId')) == str(target['deviceId'])]
        if len(devices) != 1:
            pytest.skip('ENVIRONMENT: 用户未报告目标音视频设备')
        if int(devices[0]['state']) != int(target['state']):
            return
        opposite = 0 if int(target['state']) == 2 else 2
        with allure.step('前置：建立相反设备状态，保证本次操作发生状态变更'):
            control_query(client, url, payload['operate'], {'userId': int(param['userId']),
                          key: {'deviceId': int(target['deviceId']), 'state': opposite}}, assert_util)
            for attempt in range(10):
                current = control_query(client, url, 'USER_INFO', {'userId': int(param['userId'])}, assert_util)
                matched = [device for user in current['data'].get('userInfo', [])
                           if str(user.get('userId')) == str(param['userId']) for device in user.get(key, [])
                           if str(device.get('deviceId')) == str(target['deviceId'])]
                if len(matched) == 1 and int(matched[0]['state']) == opposite:
                    callback_store.clear(client.extract_dict.get('control_room_id'))
                    return
                if attempt < 9:
                    time.sleep(0.5)
            pytest.skip('ENVIRONMENT: 无法建立相反设备状态，不能证明状态变更事件')
