"""Explicit protocol families for the user-confirmed 4.40 interface changes."""
import copy
import json
import re
from common.api_versions import normalize, VERSIONS

from common.excel_reader import REQ_DATA, RESP_ASSERT, EXTRACT_RULES

SOURCE = '2026-11-11批准方案：4.40等于4.40.0；4.40.1单独选择协议；9个历史接口支持四档版本'
PROFILES = {
    'close_legacy': {'request': '保留旧CLOSE请求及原响应断言；旧文档param无参数', 'response': '不追加4.40 result或授权保留断言'},
    'close_440': {'request': 'CLOSE不传clearAuthUsers', 'response': 'data.result=0；保留授权业务验证由4.40专属场景执行'},
    'auth_legacy': {'request': '保留原授权名单及authType，不执行4.40空名单整室清权场景', 'response': '原有响应断言'},
    'auth_440': {'request': '支持authType=0、roomUserStr=""整室清权', 'response': '清权后账号及其他会议权限反查限4.40专属场景'},
    'batch_440': {'request': '批量创建、已有用户更新及授权', 'response': '4.40用户资料及授权后置验证'},
    'records_4398': {'request': '原分页参数，不传4.40 recordScope/status', 'response': 'playUrl=播放，downloadUrl=下载；沿用原断言，不要求videoPlayUrl/md5'},
    'records_440': {'request': '支持recordScope及status=3/4/6', 'response': 'playUrl=下载，videoPlayUrl=播放，移除downloadUrl；完成文件md5必检'},
    'department_create_440': {'request': '4.40创建第三方部门参数', 'response': 'data为正整数departId'},
    'department_update_440': {'request': 'Query code；根不传parentCode，非根传parentCode', 'response': 'data=null，4.40根/非根组织状态验证'},
    'department_root_440': {'request': '原4.40根初始化接口独立保留', 'response': '不用于旧版本'},
}
PROFILES.update({
    'close_4400': {'request': '4.40.0保留旧CLOSE参数能力', 'response': '原响应断言'},
    'records_4400': {'request': 'recordScope和status=1/2/6', 'response': '旧playUrl/downloadUrl，不要求videoPlayUrl或MD5'},
    'tasks_legacy': {'request': '任务状态1/2/6', 'response': '原响应断言'},
    'tasks_4401': {'request': '任务状态3/4/6', 'response': '逐任务验证状态及recordId'},
    'department_create_4400': {'request': '创建非根部门传parentCode', 'response': '通过查询取得部门ID'},
    'department_update_4400': {'request': '修改非根部门传名称和parentCode', 'response': '原4.40.0约定'},
    'batch_4400': {'request': '批量新增、删除及授权', 'response': '不要求已存在用户更新'},
})
for _name in ('close_440','auth_440','batch_440','records_440','department_create_440','department_update_440'):
    PROFILES[_name]={key:'4.40.1：'+value for key,value in PROFILES[_name].items()}


def payload(case, method):
    data = case[REQ_DATA]
    if isinstance(data, dict) and data.get('$request') is True:
        return data.get('query' if method == 'GET' else 'body', {})
    return data


def profile(method, path, data, family):
    family = normalize(family)
    if method == 'POST' and re.fullmatch(r'/api/v1/control/[^/]+', path) and isinstance(data, dict) and data.get('operate') == 'CLOSE':
        return 'close_440' if family == '4.40.1' else ('close_4400' if family == '4.40.0' else 'close_legacy')
    if method == 'POST' and path == '/api/v1/room/authUser':
        return 'auth_440' if family == '4.40.1' else 'auth_legacy'
    if method == 'GET' and re.fullmatch(r'/api/v1/room/record-summaries/[^/]+/records', path):
        return 'records_440' if family == '4.40.1' else ('records_4400' if family == '4.40.0' else ('records_4398' if family == '4.39.8' else None))
    if method == 'GET' and re.fullmatch(r'/api/v1/room/record-summaries/[^/]+/record-tasks', path):
        return 'tasks_4401' if family == '4.40.1' else 'tasks_legacy'
    if family in ('4.40.0', '4.40.1'):
        if method == 'POST' and path == '/api/v1/user/batch':
            return 'batch_440' if family == '4.40.1' else 'batch_4400'
        if path == '/api/v1/departments/third':
            return ({'POST': 'department_create_440', 'PUT': 'department_update_440'} if family == '4.40.1'
                    else {'POST': 'department_create_4400', 'PUT': 'department_update_4400'}).get(method)
        if method == 'PUT' and path == '/api/v1/departments/third/root':
            return 'department_root_440'
    return None


def bindings(method, path, data):
    return {family: selected for family in VERSIONS
            if (selected := profile(method, path, data, family))}


def introduced_440(method, path, data, assertions=None):
    """Check behavior/value combinations as well as top-level fields."""
    if path in ('/api/v1/user/batch', '/api/v1/departments/third', '/api/v1/departments/third/root'):
        return '本轮批量用户和第三方部门协议仅属于4.40'
    if method == 'POST' and re.fullmatch(r'/api/v1/control/[^/]+', path) and isinstance(data, dict):
        if data.get('operate') == 'CLOSE' and isinstance(data.get('param'), dict) and 'clearAuthUsers' in data['param']:
            return 'clearAuthUsers为已退役的4.40旧修订字段，不发送给4.39.x'
    if method == 'POST' and path == '/api/v1/room/authUser' and isinstance(data, dict):
        if str(data.get('authType')) == '0' and data.get('roomUserStr') == '':
            return '空名单全量清除授权为4.40行为'
    if method == 'GET' and re.fullmatch(r'/api/v1/room/record-summaries/[^/]+/records', path):
        if isinstance(data, dict) and any(key in data for key in ('recordScope', 'status')):
            return '录制范围及任务状态筛选为4.40请求参数'
        text = json.dumps(assertions or {}, ensure_ascii=False)
        if re.search(r'(?:\.|\$\.)?(?:videoPlayUrl|md5|recordScope|status)(?:["\[\s])', text):
            return '新录制返回字段断言仅属于4.40'
        if 'record_fields' in text:
            return '4.40录制字段统一校验器不能用于旧协议'
    return None


def retired_reason(method, path, data, family):
    if normalize(family) == '4.40.1' and profile(method, path, data, family) == 'close_440':
        if isinstance(data.get('param'), dict) and 'clearAuthUsers' in data['param']:
            return '4.40最新CLOSE协议已移除clearAuthUsers，该历史参数场景不执行'
    return None


def protocol_minimum(method, path, data, rules=None):
    text = json.dumps(rules or {}, ensure_ascii=False)
    if path.endswith('/chat/export') or path == '/api/v1/room/authUserBatch':
        return '4.40.1'
    if path == '/api/v1/room/authUser' and isinstance(data, dict) and str(data.get('authType')) == '0' and data.get('roomUserStr') == '':
        return '4.40.1'
    if re.fullmatch(r'/api/v1/room/record-summaries/[^/]+/(records|record-tasks)', path):
        if any(word in text for word in ('videoPlayUrl', 'md5', 'record_fields')) or isinstance(data, dict) and data.get('status') in (3, 4):
            return '4.40.1'
        if path.endswith('/records') and isinstance(data, dict) and any(k in data for k in ('recordScope', 'status')):
            return '4.40.0'
    if path in ('/api/v1/user/batch', '/api/v1/departments/third', '/api/v1/departments/third/root'):
        return '4.40.0'
    if introduced_440(method, path, data, rules):
        return '4.40.0'
    return '4.39.7'


def adapt_record_paths(case):
    """Translate old response field meanings only in the selected 4.40 copy."""
    result = copy.deepcopy(case)
    def path(value):
        if not isinstance(value, str) or not value.startswith('$'):
            return value
        return re.sub(r'(?<=\.)(downloadUrl|playUrl)(?=\.|\[|$)',
                      lambda m: {'downloadUrl': 'playUrl', 'playUrl': 'videoPlayUrl'}[m[0]], value)
    def convert(value, extraction=False):
        if isinstance(value, dict):
            return {path(key): ({'downloadUrl': 'playUrl', 'playUrl': 'videoPlayUrl'}.get(item, item)
                               if extraction and key == 'field' and isinstance(item, str) else convert(item, extraction))
                    for key, item in value.items()}
        if isinstance(value, list):
            return [convert(item, extraction) for item in value]
        return path(value) if extraction else value
    result[RESP_ASSERT] = convert(result.get(RESP_ASSERT, {}))
    result[EXTRACT_RULES] = convert(result.get(EXTRACT_RULES, {}), True)
    return result


def verify_response(body, selected):
    if str(body.get('code')) != '0':
        return
    if selected == 'records_440':
        from common.record_list_contract import validate_records
        assert isinstance(body.get('data'), dict) and 'records' in body['data'], '4.40录制列表缺少records'
        validate_records(body['data']['records'])
    elif selected == 'close_440':
        assert isinstance(body.get('data'), dict) and type(body['data'].get('result')) is int and body['data']['result'] == 0, '4.40 CLOSE缺少data.result=0'
    elif selected == 'tasks_4401':
        assert isinstance(body.get('data'), dict) and isinstance(body['data'].get('records'), list), '任务分页结构错误'
        for row in body['data']['records']:
            assert isinstance(row.get('recordId'), str) and row['recordId'], '任务缺少recordId'
            assert type(row.get('status')) is int and row['status'] in (3, 4, 6), '4.40.1任务状态不属于3/4/6'
    # Legacy profiles intentionally retain their original case assertions.
