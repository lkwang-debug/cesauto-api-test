"""Independent edit-password scenarios: verify identity and persistence."""
import hashlib

import allure


def run_password_case(case, client, assert_util):
    payload = client.replace_data(case['请求数据'])
    username = payload['userName']
    query = {'searchKey': username, 'searchType': 1}
    baseline_password = 'PasswordInit9'
    with allure.step('前置：创建独立密码测试用户'):
        existing = client.post('/api/v1/user/list', indata=query).json()
        assert_util.assert_response_simple(existing, {'$.code': '0', '$.data.records': []})
        created = client.post('/api/v1/user/add', indata={
            'userName': username, 'password': baseline_password, 'passwordType': 0,
            # Keep the endpoint's default nickname equal to userName so this
            # suite isolates password validation from optional-field defaults.
            'nickName': username, 'adminRole': 2}).json()
        assert_util.assert_response_simple(created, {'$.code': '0'})
        before = client.post('/api/v1/user/list', indata=query).json()
        assert_util.assert_response_simple(before, {'$.code': '0', '$.data.total': 1})
        original = before['data']['records'][0]
    with allure.step('主接口：修改密码'):
        response = client.post(case['接口路径'], indata=payload).json()
    # Always collect persistence evidence, including for rejected requests.
    with allure.step('结果验证：查询用户及密码摘要'):
        actual = client.post('/api/v1/user/list', indata=query).json()
        response_error = None
        try:
            assert_util.assert_response_simple(response, case['响应断言'])
        except AssertionError as exc:
            response_error = exc
        success = str(response.get('code')) == '0'
        digest = hashlib.md5(payload['password'].encode('utf-8')).hexdigest().upper() if success else original['password']
        assert_util.assert_response_simple(actual, {
            '$.code': '0', '$.data.total': 1,
            '$.data.records[0].userName': username, '$.data.records[0].userId': original['userId'],
            '$.data.records[0].displayName': original['displayName'],
            '$.data.records[0].departId': original['departId'],
            '$.data.records[0].password': digest,
        })
        if response_error:
            raise response_error
