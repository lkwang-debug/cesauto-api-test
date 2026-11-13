"""Create a read-only, per-case audit from the saved workbook and Allure evidence."""
import ast
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
NEW_PREFIXES = ('dept_440_', 'U09_', 'U10_', 'R05_', 'MC09_', 'S28_')


def attachments(node):
    yield from node.get('attachments', [])
    for step in node.get('steps', []):
        yield from attachments(step)


def main():
    specs = json.loads((ROOT / 'data/ces440_manifest.json').read_text(encoding='utf-8'))['cases']
    workbook = openpyxl.load_workbook(ROOT / 'data/test_data_v2.xlsx')
    rows = {r[0]: (sheet.title, r) for sheet in workbook for r in sheet.iter_rows(min_row=2, values_only=True) if r[0]}
    folder = ROOT / 'reports/ces440-allure-results'
    results = {}
    for file in folder.glob('*-result.json'):
        result = json.loads(file.read_text(encoding='utf-8'))
        param = next((x for x in result.get('parameters', []) if x['name'] == 'test_case'), None)
        if param:
            case = ast.literal_eval(param['value'])['case_data']
            cid = case['用例ID']
            if cid not in results or result['start'] > results[cid][0]['start']:
                results[cid] = (result, file.name)
    total, new_counts, reused = Counter(), Counter(), Counter()
    entries = []
    for cid, spec in specs.items():
        sheet, row = rows[cid]
        enabled = str(row[9]).upper() in ('是', 'Y', 'YES', 'TRUE', '1')
        result, filename = results.get(cid, ({}, None))
        state = result.get('status', '未执行') if enabled else '默认不执行'
        reason = result.get('statusDetails', {}).get('message', '') if enabled else '手工准备会议状态；已按用户实测设置预期'
        total[state] += 1
        (new_counts if cid.startswith(NEW_PREFIXES) else reused)[state] += 1
        rules = spec.get('assertions', json.loads(row[7] or '{}'))
        evidence = []
        for field in rules:
            if field not in ('code', '$.code', 'msg', '$.msg'):
                evidence.append(field)
        for probe in spec.get('after', []):
            fields = list(probe.get('assert', {}).keys())
            evidence.append('后置 ' + probe['path'] + ': ' + ', '.join(fields))
        if spec.get('find'):
            evidence.append('全分页后按目标字段定位，拒绝歧义记录；不能替代服务端筛选正确性证明')
        if spec.get('root_update'):
            evidence.append('修改后名称/编码/ID核对；finally恢复原值并核对组织关系')
        if spec.get('record_filter'):
            evidence.append('当前页内容、条数、total与稳定基线比较；全部分页集合一致性')
        if spec.get('page_contract'):
            evidence.append('请求页码/每页数与响应一致，分页计数检查')
        if spec.get('snapshots'):
            evidence.append('请求前保存状态，失败后校验未被修改')
        limits = spec.get('verification_limit', '')
        if spec.get('manual'):
            limits = '默认不执行；' + spec.get('business_expected', '')
            if cid.startswith('MC09_0') and cid in ('MC09_007', 'MC09_008', 'MC09_012', 'MC09_013', 'MC09_014'):
                limits += '；响应断言不等于授权持久状态验证，依赖用户手工验证'
        if spec.get('pending'):
            limits = '未确定协议预期；没有把观察请求标为通过'
        entries.append({'id': cid, 'sheet': sheet, 'title': row[1], 'endpoint': row[2] + ' ' + row[3], 'state': state,
                        'main_assertions': rules, 'business_checks': evidence, 'limitation': limits,
                        'reason': reason, 'allure_file': filename, 'response_count': sum(a['name'] == 'response' for a in attachments(result))})
    summary = {'total': dict(total), 'new': dict(new_counts), 'reused': dict(reused)}
    (ROOT / 'reports/ces440-assertion-audit.json').write_text(json.dumps({'summary': summary, 'cases': entries}, ensure_ascii=False, indent=2), encoding='utf-8')
    start = min(d[0]['start'] for d in results.values())
    lines = ['# CES 4.40.0 执行与断言有效性审查', '',
             '报告执行时间：' + datetime.fromtimestamp(start / 1000).strftime('%Y-%m-%d %H:%M:%S') + '（本机时区）。', '',
             '依据：4.40.0api.html、改动清单、用户后续确认、当前工作簿、执行清单及本轮Allure实际请求/响应。', '',
             '## 执行统计', '', '| 范围 | 通过 | 失败 | 跳过 | 默认不执行 |', '|---|---:|---:|---:|---:|']
    for label, counts in [('新增68条', new_counts), ('复用14条', reused), ('合计82条', total)]:
        lines.append(f"| {label} | {counts['passed']} | {counts['failed'] + counts['broken']} | {counts['skipped']} | {counts['默认不执行']} |")
    lines += ['', '当前显式依赖/环境阻塞为0；recordScope=3因协议未确认而跳过1条。默认不执行的8条不能计成执行通过，也不能与跳过重复计数。', '',
              '本轮首次执行恰逢ces-manager重启，HTTP502导致21失败/53依赖跳过，证据保留在reports/ces440-audit-502-evidence；恢复后重新执行的结果才是上表。未重启或修改远端服务。', '',
              '## 本次修正', '',
              '- 创建会议室校验返回ID类型、名称及验证模式，名称与请求一致。',
              '- 部门创建/修改/删除在同条用例反查；核对名称、编码、父编码/父ID，查询部门ID与前置同一条记录对应。',
              '- 新增/修改用户核对返回userName、多流完整集合，数字兼容场景增加查询确认；数据格式错误时新增用户不存在，修改用户的privateData/publicData保持原值。',
              '- userStatus缺失/null/空值与混合批次失败增加对应用户不存在反查；错误信息核对字段与message。',
              '- 批量meetingRole=4成功后反查用户创建和会议授权；不存在会议室返回1021并反查用户不存在，撤回早先仅凭insert日志推断提交成功的结论。',
              '- 用户本人创建查询校验全部creatorUserId；room列表校验全部roomId/type/时长类型，时间查询逐条检查startTime在区间内。',
              '- 录制校验实际请求页的记录及total，全部分页结果与稳定基线一致；文件ID、名称、时长及范围/用户ID关系校验。分页未读完却返回空页时不能用空结果证明对象不存在。',
              '- 防误判测试覆盖成功code但错误roomId/type/creator、错误分页、超出时间范围、修改失败却覆盖原数据、单用户录制userId必须为正数；本次本地测试26项通过。最后追加的userId断言已用本轮4条真实响应重放验证通过，未再重复业务写请求。', '',
              '## 通过不等于所有业务语义均已验证', '',
              '- 批量角色2/3：查询接口没有角色字段，现有断言只证明注册和授权存在，不证明管理员/参会人行为差异；不虚构$.data.meetingRole。',
              '- 正确MD5：验证请求被接受、用户已创建，但没有客户端认证链路，不等价于证明该密码可登录。',
              '- status=1/2：用户明确要求只断言HTTP200与code成功；仍按该规则执行，不称为完整筛选验证。',
              '- root/departments/batch等写接口实际data可能为null且文档未细化结构，应使用对应查询接口反查，不编造不存在的data字段。',
              '- 用户确认的数字流字段、meetingRole=4兼容性优先于旧文档类型限制；用例不能将已接受行为重新当成Bug。',
              '- 旧用例通过清单复用时，入参及断言可能覆盖；Excel中的原行不是实际执行规则的唯一来源，下表已综合主断言、前后置和运行时验证。', '',
              '## 逐条审查（全部82条）', '', '| 用例ID | 用例名称 | 方法及路径 | 本轮结果 | 有效字段/业务验证 | 限制或待确认项 |', '|---|---|---|---|---|---|']
    for e in entries:
        vals = [e['id'], e['title'], e['endpoint'], e['state'], '; '.join(e['business_checks']) or '精确code/msg；具体规则见工作簿', e['limitation'] or e['reason'] or '无额外已知限制；不代表穷举所有场景']
        lines.append('| ' + ' | '.join(v.replace('|', '\\|').replace('\n', ' ') for v in vals) + ' |')
    (ROOT / 'docs/CES-4.40.0-assertion-audit.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
