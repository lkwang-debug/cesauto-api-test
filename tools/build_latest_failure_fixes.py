"""Emit targeted workbook patches from the November Allure review. No XLSX writes."""
import copy
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.excel_reader import ExcelReader, CASE_ID, CASE_TITLE, REQ_DATA, RESP_ASSERT

PASSWORD_MESSAGE = '密码长度必须位于8-32之间，支持全角字符，数字、字母、特殊符号；由数字、字母等混合组成。'
ROOM_IDS = ('S20_010', 'S20_011', 'S20_013', 'S20_023', 'S20_024', 'S20_026', 'S26_013')


def room_assertions(cid):
    field, values = ('weeks', '0, 1, 2, 3, 4, 5, 6') if cid == 'S26_013' else (
        ('enableChairPwd', '0, 1') if cid in ROOM_IDS[:3] else ('verifyMode', '1, 2, 3'))
    return {'$.code': '9003', '$.msg': '非法的数据格式，参数没有经过校验',
            '$.data[0].field': field,
            '$.data[0].message': r'regex:^必须为指定值:(?:\[\])?' + re.escape('[' + values + ']') + '$'}


def password_rows():
    samples = [
        ('密码7位，低于下限', 'Ab12345', False),
        ('密码8位，数字字母混合', 'Ab123456', True),
        ('密码32位，上边界', 'Ab' + '1' * 30, True),
        ('密码33位，超过上限', 'Ab' + '1' * 31, False),
        ('8位纯数字', '12345678', False),
        ('8位纯字母', 'Abcdefgh', False),
        ('8位纯特殊符号', '!@#$%^&*', False),
        ('8位字母与特殊符号混合', 'Abcd!@#$', True),
        ('8位数字与特殊符号混合', '1234!@#$', True),
        ('8位数字字母特殊符号混合', 'Ab12!@34', True),
        ('8位半角字母数字符号混合', 'Ab123!X9', True),
        ('8位半角全角混合', 'Ab12！＠34', True),
    ]
    rows = []
    for index, (title, password, valid) in enumerate(samples, 1):
        cid = f'U11_{index:03d}'
        rules = {'$.code': '0', '$.msg': 'SUCCESS'} if valid else {
            '$.code': '9003', '$.msg': '非法的数据格式，参数没有经过校验',
            '$.data': [{'field': 'password', 'message': PASSWORD_MESSAGE}]}
        rows.append([cid, '修改用户密码规则 | ' + title, 'POST', '/api/v1/user/edit', {},
                     {'userName': f'pw{index:02d}_${{timestamp}}${{random_digits}}',
                      'password': password, 'passwordType': 0, 'adminRole': 2}, {}, rules, {}, '是'])
    return rows


def department_empty_name_rules(cid):
    if cid in ('dept_004', 'dept_013'):
        return {'$.code': '2006', '$.msg': '部门名称在同级节点下已存在', '$.data': None}
    if cid == 'dept_014':
        return {'$.code': '0', '$.msg': 'SUCCESS', '$.data': None}
    raise ValueError(cid)


def patches():
    reader = ExcelReader(str(ROOT / 'data/test_data_v2.xlsx'))
    try:
        cases = {row[CASE_ID]: (sheet, row) for sheet in reader.workbook.sheetnames
                 for row in reader.get_sheet_data(sheet)}
    finally:
        reader.close()
    result = []

    def patch(cid, field, value, column):
        sheet, row = cases[cid]
        result.append({'case_id': cid, 'sheet': sheet, 'column': column,
                       'before': row[field], 'after': value})

    for cid in ROOM_IDS:
        patch(cid, RESP_ASSERT, room_assertions(cid), 'H')
    sheet, original = cases['U05_002']
    data = {key: original[REQ_DATA][key] for key in ('userName', 'departId', 'adminRole')}
    patch('U05_002', REQ_DATA, data, 'F')
    for cid in ('MC01_031', 'MC01_033', 'MC99_002'):
        patch(cid, RESP_ASSERT, {'$.code': '0', '$.msg': 'SUCCESS', '$.data.result': 0}, 'H')
    for cid in ('MC01_031', 'MC01_033'):
        request = copy.deepcopy(cases[cid][1][REQ_DATA])
        request['param']['state'] = int(request['param']['state'])
        patch(cid, REQ_DATA, request, 'F')
    invite = copy.deepcopy(cases['MC07_001'][1][REQ_DATA])
    invite['param'].pop('sns', None)
    patch('MC07_001', REQ_DATA, invite, 'F')
    # Check the precise device after each action, not just USER_INFO success.
    for cid, (_, case) in cases.items():
        if cid.startswith('MC01_021') and cid.endswith('Q'):
            action = cases[cid[:-1]][1][REQ_DATA]
            param = action['param']
            key = 'videoState' if action['operate'] == 'USER_VIDEO_CONTROL' else 'audioState'
            device = param[key]
            rules = copy.deepcopy(case[RESP_ASSERT])
            rules['$.data.userInfo[0].userId'] = param['userId']
            rules[f"$.data.userInfo[0].{key}[?(@.deviceId=={device['deviceId']})].state"] = device['state']
            patch(cid, RESP_ASSERT, rules, 'H')
            wait_id = cid[:-1] + 'W'
            filters = copy.deepcopy(cases[wait_id][1][REQ_DATA])
            filters[f'data.{key}.deviceId'] = device['deviceId']
            filters[f'data.{key}.state'] = device['state']
            patch(wait_id, REQ_DATA, filters, 'F')
    return {'patches': result, 'append_sheet': '用户管理', 'rows': password_rows()}


if __name__ == '__main__':
    output = ROOT / '.codex-temp/latest-failure-fixes.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(patches(), ensure_ascii=False, indent=2), encoding='utf-8')
    print('Workbook payload:', output)
