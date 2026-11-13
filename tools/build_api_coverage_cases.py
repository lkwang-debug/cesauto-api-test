"""Generate the approved 58 common + 11 revision-specific business cases.

Emits an Artifact Tool payload; never writes XLSX with Python.
"""
import json
import copy
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.excel_reader import ExcelReader, CASE_ID, REQ_DATA, RESP_ASSERT
from common.online_sequence import REJOIN_CASES, SINGLE_JOIN_ORDER

GROUPS = {
    'S30': ('authRoom', ['单会议管理员授权', '多会议管理员和参会人授权', '撤销单会议且保留其他权限', '重复授权不产生重复关系',
                       '用户不存在', '会议不存在', '缺少userName', '缺少roomUserStr', '授权名单格式错误']),
    'S31': ('roomUserList', ['完整授权名单及用户归属', '小分页合并无遗漏重复', '无业务授权时保留系统权限基线', '缺少roomId', '会议不存在']),
    'S32': ('reservation', ['固定转预约及默认开关', '周例转预约及显式开关', '结束早于开始', '缺少开始时间', '缺少结束时间',
                          '时间格式错误', '缺少roomId', '会议不存在']),
    'S33': ('fixed', ['预约转固定', '周例转固定', '重复设置固定会议室', '缺少roomId', '会议不存在']),
    'S34': ('roomLog', ['独立部门无参会记录', '核对真实入会离会记录', '时间范围倒置', '缺少开始时间', '缺少结束时间']),
    'S35': ('userNum', ['空会议人数为零', '已知两用户在线人数', '用户离会前后人数变化', '缺少roomId', '会议不存在']),
    'S36': ('participant', ['空会议用户列表', '已知在线用户列表', '在线用户分页完整性', '缺少roomId', '会议不存在']),
    'S37': ('kickOut', ['按ID请出单用户', '按用户名请出及自定义提示', '按ID请出多用户', '按用户名请出多用户',
                      '已离会用户返回成功', '非法userFieldType', '缺少userFieldValue', '会议不存在']),
    'S38': ('sendMsg', ['按ID发送给单用户', '按用户名发送及自定义字段', '按ID发送给多用户', '按用户名发送给多用户',
                      '离线用户返回成功', '非法userFieldType', '缺少userFieldValue', '会议不存在']),
}
ONLINE = {'S34_002', 'S35_002', 'S35_003', 'S36_002', 'S36_003'} | {
    f'{g}_{n:03d}' for g in ('S37', 'S38') for n in range(1, 6)}


def var(name):
    return '${cov_' + name + '}'


def body(group, n):
    room, other, a, b = map(var, ('room', 'other', 'a', 'b'))
    if group == 'S30':
        p = {'userName': a, 'roomUserStr': room + ',3'}
        if n in (2, 3): p['roomUserStr'] = room + (',0' if n == 3 else ',3#' + other + ',2')
        if n == 5: p['userName'] = var('missing_user')
        if n == 6: p['roomUserStr'] = var('missing_room') + ',2'
        if n == 7: p.pop('userName')
        if n == 8: p.pop('roomUserStr')
        if n == 9: p['roomUserStr'] = 'bad-format'
        return p
    if group in ('S31', 'S35', 'S36'):
        p = {'roomId': room, 'pageNumber': 1, 'pageSize': 1 if group == 'S31' and n == 2 or group == 'S36' and n == 3 else 10}
        if n == 4: p.pop('roomId')
        if n == 5: p['roomId'] = var('missing_room')
        return p
    if group == 'S32':
        p = {'roomId': room, 'hopeStartTime': var('start'), 'hopeEndTime': var('end')}
        if n == 2: p.update(scheduleAdvance=True, extension=True)
        if n == 3: p['hopeEndTime'] = var('before_start')
        if n == 4: p.pop('hopeStartTime')
        if n == 5: p.pop('hopeEndTime')
        if n == 6: p['hopeStartTime'] = 'invalid-datetime'
        if n == 7: p.pop('roomId')
        if n == 8: p['roomId'] = var('missing_room')
        return p
    if group == 'S33':
        p = {'roomId': room}
        if n == 4: p.pop('roomId')
        if n == 5: p['roomId'] = var('missing_room')
        return p
    if group == 'S34':
        p = {'departId': var('department'), 'startTime': var('log_start'), 'endTime': var('log_end')}
        if n == 3: p['endTime'] = var('log_before')
        if n == 4: p.pop('startTime')
        if n == 5: p.pop('endTime')
        return p
    p = {'roomId': room, 'userFieldType': 1 if n in (1, 3) else 2,
         'userFieldValue': var('a_id') if n == 1 else var('a_id') + '#' + var('b_id') if n == 3 else a + '#' + b if n == 4 else a}
    if group == 'S38' and n <= 5:p['appBackNotify']=var('message')
    if n == 2: p.update(appBackNotify=var('message'), operator='接口自动化')
    if n == 6: p['userFieldType'] = 3
    if n == 7: p.pop('userFieldValue')
    if n == 8: p['roomId'] = var('missing_room')
    return p


def build():
    rows, specs = [], {}
    def add(cid, title, path, payload, *, method='POST', minimum='4.39.7', online=False, kind='shared', extra=None):
        rules = {'$.code': '0', '$.msg': 'contains:SUCCESS'}
        rows.append(['会议室管理' if cid.startswith('S') else '用户管理' if cid.startswith('U') else '录制管理',
                     [cid, title, method, path, {'Content-Type': 'application/json'}, payload, {}, rules, {}, '是']])
        specs[cid] = dict(depends=[], endpoint=method + ' ' + path, min_version=minimum,
                          runtime_kind=kind, coverage_action=True, online=online,
                          source='api-4.40.1.html' if minimum == '4.40.1' else '四份本地接口文档相同定义',
                          basis='批准的69条补强方案；独立资源和业务结果反查', design='场景法/等价类/状态保持')
        if extra: specs[cid].update(extra)
    for group, (endpoint, titles) in GROUPS.items():
        path = '/api/v1/' + ('user/' if group == 'S31' else 'room/') + endpoint
        for n, title in enumerate(titles, 1):
            cid = f'{group}_{n:03d}'
            add(cid, endpoint + ' | ' + title, path, body(group, n), online=cid in ONLINE)
            if cid in REJOIN_CASES:
                specs[cid]['requires_rejoin'] = True
            if cid in SINGLE_JOIN_ORDER:
                specs[cid]['single_join_order'] = SINGLE_JOIN_ORDER.index(cid)
            invalid = (group=='S30' and n>=5 or group=='S31' and n==4 or group=='S32' and n>=3
                       or group=='S33' and n>=4 or group=='S34' and n>=3 or group in ('S35','S36') and n>=4
                       or group in ('S37','S38') and n>=6)
            if invalid:rows[-1][1][7]={'$.code':{'op':'rejected'}}
            if group=='S31' and n==5:rows[-1][1][7]={'$.data.records':[],'$.data.total':0}
    for n, title in enumerate(['默认Markdown', '显式Markdown', 'PDF格式', '非法type', 'groupId不存在', '有效group无聊天内容'], 1):
        add(f'R06_{n:03d}', '导出文字聊天文件 | ' + title + '（需定制客户端，默认不执行）',
            '/api/v1/room/record-summaries/${cov_chat_group}/chat/export',
            {} if n == 1 else {'type': 2 if n == 3 else 9 if n == 4 else 1},
            method='GET', minimum='4.40.1', kind='revision')
        rows[-1][1][7] = ({'$http.status':200,'$file.type':'pdf' if n==3 else 'markdown','$file.nonempty':True}
                         if n<=3 else {'$export.error_or_empty':True})
        rows[-1][1][9]='否'
        specs[f'R06_{n:03d}'].update(manual=True,
            disabled_reason='用户确认：缺少生成聊天测试文件的定制客户端，本轮不测试、不配置',
            precondition='仅在具备定制客户端并能生成归档聊天文件后人工启用')
    for n, title in [(76, '增量授权保留原名单'), (77, '默认增量保留原名单'), (78, '全量替换非空名单')]:
        p = {'roomId': var('room'), 'roomUserStr': var('a')+',3#'+var('b')+',2'}
        if n != 77: p['authType'] = '0' if n == 78 else '1'
        add(f'U10_{n:03d}', '给会议室授权用户 | ' + title, '/api/v1/room/authUser', p, minimum='4.40.1', kind='revision')
    for n, title, p in [(50, '排队中状态3', {'status': 3, 'pageNumber': 1, 'pageSize': 10}),
                         (51, '完成状态筛选及分页集合一致', {'status': 6, 'pageNumber': 1, 'pageSize': 1})]:
        add(f'R05_{n:03d}', '查询录制任务列表 | ' + title,
            '/api/v1/room/record-summaries/${cov_task_group}/record-tasks', p,
            method='GET', minimum='4.40.1', kind='revision')
    assert len(rows) == 69 and sum(s['runtime_kind'] == 'shared' for s in specs.values()) == 58
    return rows, specs


def deletion_specs():
    specs={cid:{'depends':['R04_040_01'] if cid=='R04_040_02' else [],
                'controlled_delete':True,'runtime_kind':'revision','runtime_from':'4.40.0',
                'basis':'独立可删除样本、文件存在性及同组前置依赖；不复用已耗尽group'}
           for cid in ('R04_039','R04_040','R04_040_01','R04_040_02')}
    specs['R04_040_04']={
        'depends':['R04_040_02'],'requires_record_delete':True,
        'runtime_kind':'revision','runtime_from':'4.40.0',
        'basis':'删除后反查必须跟随真实删除开关，并等待同一group删除成功；不重新选择样本'}
    return specs


def main():
    rows, specs = build()
    target = ROOT / 'data/ces440_manifest.json'
    m = json.loads(target.read_text(encoding='utf-8'));m['cases'].update(specs)
    m.setdefault('retired', {})['dept_440_066'] = '取消强制把根编码改为1，复用当前实际根编码'
    reader = ExcelReader(str(ROOT/'data/test_data_v2.xlsx'))
    try: existing = {c[CASE_ID]:(s,c) for s in reader.workbook.sheetnames for c in reader.get_sheet_data(s)}
    finally: reader.close()
    patches = []
    patches.append({'id':'dept_440_066','sheet':'组织管理','column':'J','value':'否'})
    for cid in ('R05_032','R05_035','U09_012','U09_014','U10_031','U10_035','U10_037','U10_038','U10_073'):
        m['cases'][cid].pop('pending', None)
        if cid!='U10_073':
            m['cases'][cid].update(rejection_state_check='record' if cid.startswith('R05_') else 'user',verify_after_on_failure=True)
    m['cases']['dept_440_069']['department_action'] = 'root_code_update'
    m['cases']['R04_012'].update(depends=[], record_type_config=1)
    for cid in ('R04_024','R04_025','R04_026'):
        m['cases'][cid]={'depends':[],'task_source':1,'runtime_kind':'revision','runtime_from':'4.40.0',
                        'basis':'4.40系列从配置会议室动态取得groupId；任务状态按小版本分支验证'}
    m['cases'].update(deletion_specs())
    for cid in ('U10_069','U10_070','U10_071','U10_072'):
        spec=m['cases'][cid];spec['prepare_update_departments']=True
        case=copy.deepcopy(existing[cid][1]);p=case[REQ_DATA]
        first=spec['setup'][0]['data']['users']
        for i,u in enumerate(first):u['departId']='${v440_update_org_a}' if i==0 else '${v440_update_org_b}'
        for action in spec['setup'][1:]:
            if action['path']=='/api/v1/user/batch' and 'roomId' in action['data']:
                old=action['data'];action['path']='/api/v1/room/authUser'
                action['data']={'roomId':old['roomId'],'authType':'1',
                    'roomUserStr':'#'.join(u['userName']+','+str(u['meetingRole']) for u in old['users'])}
        if cid in ('U10_069','U10_070'):
            for i,u in enumerate(p['users']):
                u['departId']='${v440_update_org_b}' if i==0 else '${v440_update_org_a}'
            if cid=='U10_070':
                u=p['users'][0];u['password']=hashlib.md5('U1070NewAdmin9'.encode()).hexdigest();u['passwordType']=1
            probes=[a for a in spec['after'] if a['path']=='/api/v1/user/list']
            for i,a in enumerate(probes):
                a['assert']['$.data.records']['rules']['$.departId']='${v440_update_org_b}' if i==0 else '${v440_update_org_a}'
        else:
            p['users'][0].pop('departId',None)
            prefix='v440_u10_'+('071_' if cid.endswith('071') else '072_')
            rules=spec['after'][0]['assert']['$.data.records']['rules']
            rules['$.departId']='${'+prefix+'depart}'
            rules['$.privateData']={'op':'equals','value':'${'+prefix+'private}'}
            if cid.endswith('071'):rules['$.publicData']={'op':'equals','value':'${'+prefix+'public}'}
        patches.append({'id':cid,'sheet':'用户管理','column':'F','value':p})
    for cid in ('U10_074','U10_075'):m['cases'][cid]['full_authorization_check']=True
    spec=m['cases']['U10_073'];username=spec['seed']['v440_u10_update73_existing']
    spec['snapshots']=[{'method':'POST','path':'/api/v1/user/list','data':{'searchKey':username,'searchType':'1'},'paginate':True,
        'extract':{'v440_u10_073_'+k:'$.data.records[0].'+field for k,field in
                   [('id','userId'),('password','password'),('display','displayName'),('depart','departId'),('private','privateData'),('public','publicData')]}}]
    rules=spec['after'][0]['assert']['$.data.records']={'op':'all','nonempty':True,'rules':{}}
    for k,field in [('id','userId'),('password','password'),('display','displayName'),('depart','departId'),('private','privateData'),('public','publicData')]:
        rules['rules']['$.'+field]={'op':'equals','value':'${v440_u10_073_'+k+'}'}
    spec['after'][1]['assert']['$.data.total']=0
    spec['after'][2]['assert']['$.data']={'op':'excludes','match':{'$.roomId':'${v440_room_id}'}}
    spec['auth_set_snapshots']=[{'name':'v440_u10_073_auth_before','room':'${v440_room_id}','users':[username]}]
    spec['auth_set_checks']=[{'label':'整批拒绝授权保持','snapshot':'${v440_u10_073_auth_before}','room':'${v440_room_id}','users':[username],'added':[],'removed':[]}]
    # Freeze only the already captured main responses, never setup calls or failures.
    import ast
    pending={'R05_032','R05_035','U09_012','U09_014','U10_031','U10_035','U10_037','U10_038','U10_073'}
    results=ROOT/'reports/regression-allure-results'
    for file in results.glob('*-result.json'):
        result=json.loads(file.read_text(encoding='utf-8'))
        try:cid=ast.literal_eval(next(x['value'] for x in result.get('parameters',[]) if x['name']=='test_case'))['case_data']['用例ID']
        except (ValueError,StopIteration,KeyError):continue
        if cid not in pending:continue
        for step in result.get('steps',[]):
            if step.get('name')!='主接口请求':continue
            def walk(s):
                for a in s.get('attachments',[]):
                    if a['name']=='response':yield a
                for c in s.get('steps',[]):yield from walk(c)
            for a in walk(step):
                text=(results/a['source']).read_text(encoding='utf-8')
                response=json.loads(text.split('body:',1)[1])
                assert str(response['code']) not in ('0','9999')
                frozen={'$.code':response['code'],'$.msg':response['msg'],'$.data':response['data']}
                m['cases'][cid]['assertions']=frozen
                m['cases'][cid]['revision_assertions']={'4.40.1':frozen}
                patches.append({'id':cid,'sheet':existing[cid][0],'column':'H','value':frozen})
    target.write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
    override_ids={'dept_440_001','dept_440_069','U10_069','U10_070','U10_071','U10_072','U10_073','U10_074','U10_075',
                  'R04_012','R04_024','R04_025','R04_026','R04_039','R04_040','R04_040_01','R04_040_02','R04_040_04'}|pending
    (ROOT/'data/api_revision_overrides.json').write_text(json.dumps({'cases':{cid:m['cases'][cid] for cid in override_ids},
        'patches':patches},ensure_ascii=False,indent=2),encoding='utf-8')
    out=ROOT/'.codex-temp/api-coverage-payload.json'
    out.write_text(json.dumps({'rows':rows,'patches':patches},ensure_ascii=False,indent=2),encoding='utf-8')
    print('69 business cases emitted:',out)


if __name__ == '__main__': main()
