"""Version-neutral fixtures and business checks for the approved API gaps."""
import copy
import io
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import allure
import pytest

from common.api_versions import normalize
from common.ces440 import resolve
from common.excel_reader import CASE_ID, REQ_DATA
from common.readlog import logs
from common.online_sequence import REJOIN_CASES, DEPARTURE_CHECKS, rejoin_enabled


def online_flag(data):
    value=data.get('flag')
    assert type(value) in (bool,int) and value in (False,True,0,1), '在线flag不是布尔值或0/1'
    return bool(value)


def participant_matches(row, name, uid):
    if isinstance(row,str):
        if row in (name,str(uid)):return True
        try:row=json.loads(row)
        except ValueError:return False
    return isinstance(row,dict) and (row.get('userName')==name or str(row.get('userId'))==str(uid))


class Coverage:
    def __init__(self, engine):
        self.e = engine
        self.cfg = engine.config
        self.version = normalize(getattr(engine, 'protocol_version', '4.40.1'))

    def attach(self, value, name):
        allure.attach(json.dumps(value, ensure_ascii=False, indent=2, default=str), name, allure.attachment_type.JSON)

    def call(self, path, payload, method='POST'):
        result = self.e.send(method, path, payload)
        assert self.e.last_http_status == 200, f'{path}: HTTP {self.e.last_http_status}'
        return result

    def ok(self, body):
        assert str(body.get('code')) == '0', f'接口未成功: {body}'
        assert isinstance(body.get('msg'), str) and 'success' in body['msg'].lower(), f'成功消息异常: {body}'
        return body.get('data')

    def reject(self, body, cid):
        self.attach({'case_id': cid, 'protocol_version': self.version, 'response': body}, '参数拒绝实际响应及版本')
        assert isinstance(body, dict) and isinstance(body.get('msg'), str)
        assert type(body.get('code')) in (str,int) and str(body['code']), '拒绝响应缺少合法业务code'
        assert str(body.get('code')) not in ('0', '9999', '500'), f'非法请求被接受或通用业务异常: {body}'
        assert body.get('msg') != 'non-JSON response', '路由错误不能算参数校验成功'
        baseline = Path('data/api_coverage_error_baselines.json')
        known = json.loads(baseline.read_text(encoding='utf-8')).get(self.version, {}).get(cid) if baseline.exists() else None
        if known:
            expected=resolve(known,self.e.values)
            assert body == expected, f'精确错误基线变化: expected {expected}, actual {body}'

    def pages(self, path, payload, size=100, method='POST'):
        rows = []
        for page in range(1, 101):
            result = self.call(path, {**payload, 'pageNumber': page, 'pageSize': size}, method)
            data = self.ok(result)
            assert isinstance(data, dict) and isinstance(data.get('records'), list), '分页结构错误'
            assert int(data['current']) == page and int(data['size']) == size, '响应页码/页大小错误'
            rows.extend(data['records'])
            if len(rows) >= int(data['total']):
                assert len(rows) == int(data['total']), '分页记录数与total不同'
                return rows
            assert data['records'], '未达到total即返回空页'
        raise AssertionError('分页超过100页，未证明完整性')

    def user(self, name):
        rows = self.pages('/api/v1/user/list', {'searchKey': name, 'searchType': '1'})
        rows = [r for r in rows if r.get('userName') == name]
        assert len(rows) == 1, '用户必须唯一且已存在: ' + name
        return rows[0]

    def room(self, rid):
        rows = self.pages('/api/v1/room/roomList', {'roomId': rid})
        rows = [r for r in rows if str(r.get('roomId')) == str(rid)]
        assert len(rows) == 1, '目标会议室不存在或不唯一'
        return rows[0]

    def auth(self, rid):
        rows = self.pages('/api/v1/user/roomUserList', {'roomId': rid})
        ids = [str(r['userId']) for r in rows]
        assert len(ids) == len(set(ids)), '会议授权列表存在重复用户'
        return {r['userName']: str(r['userId']) for r in rows}

    def rooms(self, username):
        data = self.ok(self.call('/api/v1/room/roomList/' + username, {}, 'GET'))
        assert isinstance(data, list)
        return {str(r['roomId']) for r in data}

    def authorize(self, rid, users):
        return self.ok(self.call('/api/v1/room/authUser', {'roomId': rid, 'authType': '1',
                            'roomUserStr': '#'.join(name + ',' + str(role) for name, role in users)}))

    def inherent_auth(self):
        """Discover inherited/global access on two untouched rooms, without name exclusions."""
        client=self.e.client
        if hasattr(client,'_coverage_inherent_auth'):return copy.deepcopy(client._coverage_inherent_auth)
        rooms=[]
        for _ in range(2):
            data=self.ok(self.call('/api/v1/room/addRoomInfo',{'roomName':'API-COVERAGE-BASE-'+uuid.uuid4().hex[:12],
                'verifyMode':'1','maxUserCount':10,'callBitrate':4,'videoNum':1,'meetingMinutes':False,
                'terminalReInvite':False,'autoRecord':0,'roomMode':'standard'}))
            rooms.append(int(data['roomId']))
        left,right=[self.auth(r) for r in rooms]
        assert left==right,'未授权会议的系统权限基线不一致'
        for name in left:
            response=self.call('/api/v1/room/roomList/'+name,{},'GET')
            if str(response.get('code'))=='1012':
                self.attach({'userName':name,'normal_user_query':response,
                    'source':'两个未分配业务授权的新会议均返回该系统身份；不硬编码排除账号'},'系统身份与普通用户查询的差异')
            else:
                data=self.ok(response)
                assert {str(r) for r in rooms} <= {str(r['roomId']) for r in data},'系统基线跨会议权限不一致'
        self.attach({'untouched_rooms':rooms,'inherent_auth':left},'系统继承权限基线（非硬编码账号过滤）')
        client._coverage_inherent_auth=left
        return copy.deepcopy(left)

    def fixture(self, cid, online=False):
        token = uuid.uuid4().hex[:12]
        now = datetime.now(timezone(timedelta(hours=8)))
        self.e.values.update(cov_missing_room=2147483646, cov_missing_user='missing' + token,
                             cov_start=(now + timedelta(days=1)).strftime('%Y-%m-%d 09:00:00'),
                             cov_end=(now + timedelta(days=1)).strftime('%Y-%m-%d 10:00:00'),
                             cov_before_start=(now + timedelta(days=1)).strftime('%Y-%m-%d 08:00:00'),
                             cov_log_start=(now - timedelta(hours=2)).strftime('%Y-%m-%d %H:%M:%S'),
                             cov_log_end=(now + timedelta(minutes=1)).strftime('%Y-%m-%d %H:%M:%S'),
                             cov_log_before=(now - timedelta(hours=3)).strftime('%Y-%m-%d %H:%M:%S'),
                             cov_message='API_COVERAGE_' + token)
        if online:
            from common.online_fixture import validate
            p=validate(self,require_reference=True,allow_configured_room=True,prepare_reference=True)
            users=p['users'];names=[p['user_a'],p['user_b']]
            self.e.values.update(cov_room=p['room_id'], cov_other=p['reference_room_id'], cov_a=names[0], cov_b=names[1],
                                 cov_a_id=users[0]['userId'], cov_b_id=users[1]['userId'], cov_department=p['room_depart_id'])
            assert self.e.values['cov_department'] is not None,'目标会议未返回所属部门，不能构造参会历史查询'
            return
        if not hasattr(self.e.client,'_coverage_missing_room'):
            for candidate in range(2147483646,2147483636,-1):
                if not self.pages('/api/v1/room/roomList',{'roomId':candidate}):
                    self.e.client._coverage_missing_room=candidate;break
            else:raise AssertionError('未找到经查询确认不存在的测试会议ID')
        self.e.values['cov_missing_room']=self.e.client._coverage_missing_room
        roots = [r for r in self.pages('/api/v1/department/list', {}) if r.get('parentDepartId') == 0]
        assert len(roots) == 1, '需要唯一根组织ID，通用前置不修改根编码'
        department = self.ok(self.call('/api/v1/department/add', {'departName': 'COV_' + token, 'parentDepartId': roots[0]['departId']}))
        did = department['departId']
        users, rooms = [], []
        for tag in ('a', 'b'):
            name = 'cov' + tag + token
            self.ok(self.call('/api/v1/user/add', {'userName': name, 'password': 'CovTestPass9!', 'passwordType': 0,
                                                  'departId': str(did), 'nickName': '覆盖用户' + tag}))
            users.append(self.user(name))
            created = self.ok(self.call('/api/v1/room/addRoomInfo', {
                'roomName': 'API-COVERAGE-' + cid + '-' + tag + '-' + token,
                'verifyMode': '1', 'maxUserCount': 10, 'callBitrate': 4, 'videoNum': 1,
                'meetingMinutes': False, 'terminalReInvite': False, 'autoRecord': 0,
                'roomMode': 'standard', 'departId': did}))
            rooms.append(int(created['roomId']))
        self.e.values.update(cov_department=did, cov_room=rooms[0], cov_other=rooms[1],
                             cov_a=users[0]['userName'], cov_b=users[1]['userName'],
                             cov_a_id=users[0]['userId'], cov_b_id=users[1]['userId'])
        self.attach({k:v for k,v in self.e.values.items() if k.startswith('cov_')}, '独立前置与动态参数来源')

    def snapshot(self):
        v = self.e.values
        return {'room': self.room(v['cov_room']), 'other': self.room(v['cov_other']),
                'auth': self.auth(v['cov_room']), 'other_auth': self.auth(v['cov_other']),
                'a': self.user(v['cov_a']), 'b': self.user(v['cov_b'])}

    def unchanged(self, before):
        after = self.snapshot()
        # Online counts/timestamps are not persistent configuration fields.
        def clean(value):
            if isinstance(value, dict):
                return {k:clean(v) for k,v in value.items() if k not in ('curUserCount','startTime','endTime','currentServiceId')}
            return value
        self.attach({'before': before, 'after': after}, '失败请求前后副作用反查')
        assert clean(after) == clean(before), '拒绝请求改变了会议、用户或授权'

    def rejection_snapshot(self, payload, mode):
        if mode=='record':
            groups=set();tasks=set();files=set()
            rooms={self.cfg.getint('record','room_id',0),self.cfg.getint('ces440','single_user_record_room_id',0)}-{0}
            assert rooms,'前置失败：没有可用于存在性反查的录制样本会议室'
            for rid in rooms:
                found={}
                for kind in (1,3):
                    for row in self.pages('/api/v1/room/record-summaries/room',{'roomId':rid,'type':kind},method='GET'):
                        found[row['groupId']]=row
                for group in found:
                    groups.add(group)
                    for row in self.pages('/api/v1/room/record-summaries/'+group+'/record-tasks',{},method='GET'):
                        if row.get('recordId'):tasks.add(str(row['recordId']))
                    for row in self.pages('/api/v1/room/record-summaries/'+group+'/records',{},method='GET'):
                        if row.get('fileId'):files.add(str(row['fileId']))
            assert groups,'前置失败：录制样本没有可反查的group'
            return {'groups':sorted(groups),'tasks':sorted(tasks),'files':sorted(files)}
        names=[]
        if payload.get('userName'):names.append(payload['userName'])
        users=payload.get('users',[])
        if isinstance(users,dict):users=[users]
        if isinstance(users,list):names.extend(u['userName'] for u in users if isinstance(u,dict) and u.get('userName'))
        accounts={}
        for name in names:
            accounts[name]=self.pages('/api/v1/user/list',{'searchKey':name,'searchType':'1'})
        room=payload.get('roomId') or self.e.values.get('v440_room_id')
        return {'accounts':accounts,'authorization':self.auth(room) if room else None,
                'scope':'仅反查请求中的用户及本轮已知会议；未声明全库事务验证'}

    def verify_rejection_snapshot(self, before, after, mode):
        self.attach({'before':before,'after':after},'错误请求后的用户、权限或录制数据反查')
        if mode=='record':
            for key in ('groups','tasks','files'):
                assert set(before[key])<=set(after[key]), '错误删除请求后原有'+key+'丢失'
        else:assert before==after,'参数拒绝后用户数据或会议权限改变'

    def waiting_online(self, names, offline=()):
        v = self.e.values
        deadline = time.monotonic() + self.cfg.getint('api_coverage', 'online_ready_timeout', 120)
        logs.info('在线前置：会议%s需在线账号[%s]，需离会账号[%s]；最多等待%s秒',
                  v['cov_room'],', '.join(names),', '.join(offline),self.cfg.getint('api_coverage','online_ready_timeout',120))
        while True:
            states = [online_flag(self.ok(self.call('/api/v1/room/userInRoom', {'roomId': v['cov_room'], 'userName': name}))) for name in names]
            gone = [not online_flag(self.ok(self.call('/api/v1/room/userInRoom', {'roomId':v['cov_room'],'userName':name}))) for name in offline]
            if all(states) and all(gone): return
            assert time.monotonic() < deadline, '在线前置阻塞：未取得要求的在线状态；单次入会流程无需人工离会或重新入会'
            time.sleep(2)

    def single_join_state(self):
        v=self.e.values
        key=(str(self.cfg.get('api','base_url','')),self.version,v['cov_room'],v['cov_a'],v['cov_b'])
        client=self.e.client
        if not hasattr(client,'_coverage_single_join'):client._coverage_single_join={}
        if key not in client._coverage_single_join:
            self.waiting_online([v['cov_a'],v['cov_b']])
            rows=self.pages('/api/v1/room/participant',{'roomId':v['cov_room']})
            count=self.ok(self.call('/api/v1/room/userNum',{'roomId':v['cov_room']}))['curUserCount']
            assert type(count) is int and count==len(rows)==2,'单次入会前置要求会议中恰好只有A/B'
            assert all(any(participant_matches(row,v['cov_'+tag],v['cov_'+tag+'_id']) for row in rows)
                       for tag in ('a','b')),'初始在线列表缺少A/B'
            client._coverage_single_join[key]={'phase':'joined','before_count':count}
        return client._coverage_single_join[key]

    def begin_departure(self, state):
        assert state['phase']=='joined','离会阶段已执行或失败，不重发请出操作'
        v=self.e.values
        rows=self.ok(self.call('/api/v1/room/roomLog',{'departId':v['cov_department'],
            'startTime':v['cov_log_start'],'endTime':v['cov_log_end']}))
        assert isinstance(rows,list)
        state['log_before']={json.dumps(row,sort_keys=True) for row in rows}
        # Mark the attempt before sending: an ambiguous response must never cause a retry.
        state['phase']='leaving'

    def finish_departure(self, state, before):
        v=self.e.values
        self.verify_departure([v['cov_a']],[v['cov_b']])
        assert self.auth(v['cov_room'])==before['auth'] and self.auth(v['cov_other'])==before['other_auth'],'请出误改授权'
        assert self.user(v['cov_a'])['userId']==before['a']['userId'],'请出误改用户账号'
        state['phase']='departed'
        self.attach({'roomId':v['cov_room'],'removed':v['cov_a'],'retained':v['cov_b'],
                     'before_count':state['before_count'],'phase':state['phase']},'单次入会自动离会证据')

    def ensure_departure(self, state):
        if state['phase']=='departed':return
        assert state['phase']=='joined','自动请出尚未确认成功，后续场景不能继续或盲目重发'
        v=self.e.values;before=self.snapshot()
        self.begin_departure(state)
        self.ok(self.call('/api/v1/room/kickOut',{'roomId':v['cov_room'],
            'userFieldType':1,'userFieldValue':str(v['cov_a_id'])}))
        self.finish_departure(state,before)

    def wait_departed_count(self, expected):
        v=self.e.values;deadline=time.monotonic()+self.cfg.getint('api_coverage','online_ready_timeout',120)
        evidence=[]
        while True:
            rows=self.pages('/api/v1/room/participant',{'roomId':v['cov_room']})
            count=self.ok(self.call('/api/v1/room/userNum',{'roomId':v['cov_room']}))['curUserCount']
            assert type(count) is int,'人数不是整数'
            evidence.append({'curUserCount':count,'participantCount':len(rows)})
            if count==len(rows)==expected:
                assert len(rows)==1 and participant_matches(rows[0],v['cov_b'],v['cov_b_id']),'留下的在线用户不是B'
                self.attach(evidence,'离会后人数与名单同步过程');return rows,count
            if time.monotonic()>=deadline:
                self.attach(evidence,'离会后人数与名单未同步')
                raise AssertionError('离会后人数与在线列表在等待时间内仍未一致')
            time.sleep(2)

    def run(self, case, spec):
        cid = case[CASE_ID]
        if cid.startswith('R06_'):
            return self.chat(case)
        if cid.startswith('R05_05'):
            return self.tasks(case)
        once=spec.get('online',False) and not rejoin_enabled(self.cfg)
        if once and cid in REJOIN_CASES:
            pytest.skip('需要新的真实入会会话；默认单次入会流程不重复请出、不等待人工重新入会')
        self.fixture(cid, spec.get('online', False))
        if cid.startswith('U10_07'):
            return self.auth_types(case)
        group, num = cid.split('_'); n = int(num); v = self.e.values
        rid, other, a, b = v['cov_room'], v['cov_other'], v['cov_a'], v['cov_b']
        path, payload = case['接口路径'], resolve(case[REQ_DATA], v)
        if 'userFieldValue' in payload:
            payload['userFieldValue']=str(payload['userFieldValue'])
        if spec.get('online'):
            logs.info('当前在线场景 %s：%s；A=%s，B=%s，roomId=%s',
                      cid,case.get('用例标题',cid),a,b,rid)
            if once:
                state=self.single_join_state()
                if cid in DEPARTURE_CHECKS:
                    self.ensure_departure(state)
                    self.verify_departure([a],[b])
                else:
                    assert state['phase']=='joined','在线只读场景必须先于自动请出执行，不要求人工重新入会'
                    self.waiting_online([a,b])
            else:
                if group in ('S37','S38') and n==5:self.waiting_online([b],offline=[a])
                else:self.waiting_online([a,b])
        if group == 'S30':
            if n in (3, 4):
                self.authorize(rid, [(a,3)]); self.authorize(other, [(a,2)])
            before = self.snapshot()
            result = self.call(path, payload)
            if n >= 5:
                self.reject(result, cid); self.unchanged(before); return
            self.ok(result)
            if n == 4: self.ok(self.call(path, payload))
            expected = set(before['auth']) | {a}
            if n == 3: expected.discard(a)
            assert set(self.auth(rid)) == expected
            assert (str(rid) in self.rooms(a)) == (n != 3)
            if n in (2,3): assert str(other) in self.rooms(a)
            assert self.user(a)['userId'] == before['a']['userId']
        elif group == 'S31':
            baseline=self.auth(rid)
            if n in (1,2): self.authorize(rid, [(a,3),(b,2)])
            before = self.snapshot()
            result = self.call(path, payload)
            if n == 5 and str(result.get('code'))=='0':
                data=self.ok(result);assert data['records']==[] and data['total']==0
                self.unchanged(before);return
            if n >= 4:
                self.reject(result,cid); self.unchanged(before); return
            self.ok(result)
            rows = self.pages(path, {'roomId':rid}, 1 if n == 2 else 100)
            expected = {**baseline,a:str(v['cov_a_id']), b:str(v['cov_b_id'])} if n in (1,2) else baseline
            actual_ids=[str(r['userId']) for r in rows]
            self.attach({'system_baseline':baseline,'expected_complete_list':expected,
                         'actual_ids':actual_ids},'业务授权与完整系统基线')
            assert len(actual_ids)==len(set(actual_ids)),f'授权名单分页出现重复：roomId={rid}, userIds={actual_ids}'
            assert {r['userName']:str(r['userId']) for r in rows} == expected, f'授权名单分页遗漏或错误用户：roomId={rid}, expected={expected}, actual={actual_ids}'
            assert len(rows) == len(expected)
        elif group in ('S32','S33'):
            fixed = self.ok(self.call('/api/v1/room/fixed', {'roomId':rid}))
            fixed_row = self.room(rid)
            if group == 'S32' and n == 2 or group == 'S33' and n == 2:
                self.ok(self.call('/api/v1/room/routine', {'roomId':rid,'cycleFlag':'2','weeks':'1',
                    'weekStartTime':v['cov_start'],'weekEndTime':v['cov_end']}))
            elif group == 'S33' and n in (1,3):
                self.ok(self.call('/api/v1/room/reservation', {'roomId':rid,'hopeStartTime':v['cov_start'],'hopeEndTime':v['cov_end']}))
            before = self.snapshot()
            result = self.call(path,payload)
            valid = n <= (2 if group == 'S32' else 3)
            if not valid:
                self.reject(result,cid); self.unchanged(before); return
            data = self.ok(result); after = self.room(rid)
            assert after['roomId'] == before['room']['roomId'] and after['roomName'] == before['room']['roomName']
            if group == 'S33':
                assert str(after['roomType']) == str(fixed_row['roomType']), '没有实际转换为固定会议'
                if n == 3:
                    self.ok(self.call(path,payload)); assert self.room(rid)['roomType'] == after['roomType']
            else:
                assert str(after['roomType']) != str(fixed_row['roomType']), '会议类型仍是固定会议'
                def timestamp(value):
                    parsed=datetime.fromisoformat(value)
                    if parsed.tzinfo is None:parsed=parsed.replace(tzinfo=timezone(timedelta(hours=8)))
                    return parsed.timestamp()
                for key in ('hopeStartTime','hopeEndTime'): assert timestamp(after[key]) == timestamp(payload[key]),key+'时间不一致'
                for key in ('scheduleAdvance','extension'):
                    returned = after.get(key, data.get(key) if isinstance(data,dict) else None)
                    if returned is not None: assert returned == payload.get(key,False), f'{key}未生效'
                    else: allure.attach(key+'查询接口未返回，不能证明开关状态','配置验证限制',allure.attachment_type.TEXT)
            assert self.auth(rid) == before['auth'] and self.auth(other) == before['other_auth']
        elif group == 'S34':
            result = self.call(path,payload)
            if n >= 3: self.reject(result,cid); return
            rows = self.ok(result); assert isinstance(rows,list)
            if n == 1: assert rows == []
            else:
                deadline=time.monotonic()+30
                while True:
                    matching=[r for r in rows if str(r.get('roomId'))==str(rid) and r.get('userName')==a
                              and r.get('enterTime') and r.get('leaveTime')]
                    if once:
                        matching=[r for r in matching if json.dumps(r,sort_keys=True) not in state['log_before']]
                    if matching:break
                    assert time.monotonic()<deadline,'没有本轮自动请出产生的完整入会离会记录'
                    time.sleep(1);rows=self.ok(self.call(path,payload))
                    assert isinstance(rows,list)
                self.attach(matching,'本轮实际入会离会记录')
        elif group in ('S35','S36'):
            if group == 'S35' and n == 3:
                if once:before_count=state['before_count']
                else:
                    before_count=self.ok(self.call(path,{'roomId':rid}))['curUserCount']
                    self.ok(self.call('/api/v1/room/kickOut',{'roomId':rid,'userFieldType':2,'userFieldValue':a}))
                    self.verify_departure([a],[b])
            result=self.call(path,payload)
            if n >= 4: self.reject(result,cid); return
            data=self.ok(result)
            rows=self.pages('/api/v1/room/participant',{'roomId':rid},1 if group=='S36' and n==3 else 100)
            count=self.ok(self.call('/api/v1/room/userNum',{'roomId':rid}))['curUserCount']
            if once and group=='S35' and n==3:rows,count=self.wait_departed_count(before_count-1)
            assert type(count) is int and count == len(rows), '人数与在线列表不一致'
            if n == 1: assert count == 0
            elif group=='S35' and n==3:
                assert count == before_count-1
                if once:assert len(rows)==1 and participant_matches(rows[0],b,v['cov_b_id']),'离会后名单不是留下的B'
            else:
                assert count == 2
                assert all(any(participant_matches(row,name,v['cov_'+tag+'_id']) for row in rows)
                           for tag,name in [('a',a),('b',b)]), '列表缺少精确匹配的已知在线用户'
            if group=='S36': assert len(rows)==len({json.dumps(r,sort_keys=True) for r in rows}), '在线列表分页重复'
        elif group in ('S37','S38'):
            before=self.snapshot()
            if once and cid=='S37_001':self.begin_departure(state)
            result=self.call(path,payload)
            if n>=6:
                self.reject(result,cid);self.unchanged(before);return
            self.ok(result)
            if group=='S37' and n<=4:
                if once:self.finish_departure(state,before)
                else:self.verify_departure([a,b] if n in (3,4) else [a], [] if n in (3,4) else [b])
            assert self.auth(rid)==before['auth'] and self.auth(other)==before['other_auth'], '请出/通知误改授权'
            assert self.user(a)['userId']==before['a']['userId']
            if group=='S38' or n==2:
                self.attach({'state':'待人工验收','message':v['cov_message'],'operator':'接口自动化',
                             'limitation':'接口成功不等于消息送达；不虚构content/message字段'},'客户端显示及提示验收')

    def verify_departure(self, removed, retained):
        rid=self.e.values['cov_room'];deadline=time.monotonic()+30
        while True:
            states={n:online_flag(self.ok(self.call('/api/v1/room/userInRoom',{'roomId':rid,'userName':n}))) for n in removed+retained}
            if all(not states[n] for n in removed) and all(states[n] for n in retained):
                self.attach(states,'请出后的真实在线状态');return
            assert time.monotonic()<deadline, '请出未生效或误影响其他在线用户'
            time.sleep(1)

    def auth_types(self, case):
        v=self.e.values;rid,other=v['cov_room'],v['cov_other'];a,b=v['cov_a'],v['cov_b']
        # A/B are independent users; retain an additional known account as the old authorization.
        old='covold'+uuid.uuid4().hex[:12]
        self.ok(self.call('/api/v1/user/add',{'userName':old,'password':'CovOldPass9!','departId':str(v['cov_department'])}))
        old_user=self.user(old)
        self.authorize(rid,[(old,2)]);self.authorize(other,[(old,2),(a,3)])
        before=self.auth(rid);reference=self.auth(other)
        self.ok(self.call(case['接口路径'],resolve(case[REQ_DATA],v)))
        expected=set(self.inherent_auth())|{a,b} if case[CASE_ID]=='U10_078' else set(before)|{a,b}
        after=self.auth(rid)
        assert set(after)==expected and self.auth(other)==reference
        assert self.user(old)['userId']==old_user['userId']
        assert str(rid) in self.rooms(a) and str(rid) in self.rooms(b)
        assert (str(rid) in self.rooms(old)) == (old in expected)
        self.attach({'before':before,'after':after,'reference':reference},'完整授权集合前后差异')

    def summaries(self, room_id=None):
        rid=int(room_id if room_id is not None else self.cfg.get('record','room_id','0'))
        assert rid>0,'[record] room_id未配置'
        rows=[]
        for kind in (1,2,3,4):
            rows.extend(self.pages('/api/v1/room/record-summaries/room',{'roomId':rid,'type':kind},method='GET'))
        return list({r['groupId']:r for r in rows}.values())

    def tasks(self, case):
        samples=self.summaries(); chosen=None
        for group in samples:
            path='/api/v1/room/record-summaries/'+group['groupId']+'/record-tasks'
            rows=self.pages(path,{},method='GET')
            if any(r.get('status')==6 for r in rows): chosen=(group,path,rows);break
        assert chosen, '前置失败：配置会议室没有已完成录制任务样本'
        group,path,baseline=chosen;self.e.values['cov_task_group']=group['groupId']
        request=resolve(case[REQ_DATA],self.e.values)
        result=self.call(path,request,'GET');self.ok(result)
        if case[CASE_ID]=='R05_050':
            assert all(r.get('status')==3 for r in result['data']['records'])
            if not result['data']['records']:allure.attach('仅验证查询成功，未取得真实排队中任务','瞬态样本覆盖限制',allure.attachment_type.TEXT)
        else:
            actual=self.pages(path,{'status':6},size=1,method='GET')
            latest=self.pages(path,{},method='GET')
            ids=lambda rows:{r['recordId'] for r in rows if r.get('status')==6}
            assert ids(latest)==ids(baseline),'分页期间基线变化，不能计为一致性通过'
            assert len(actual)==len({r['recordId'] for r in actual})
            assert {r['recordId'] for r in actual}==ids(baseline)
            self.attach({'baseline':sorted(ids(baseline)),'paged':sorted(r['recordId'] for r in actual)},'任务分页一致性证据')

    def export(self, group, params):
        import requests
        path='/api/v1/room/record-summaries/'+group+'/chat/export'
        req=requests.Request('GET',self.e.client._normalize_url(path),params=params,
                             headers=self.e.client._normalize_headers({},default_content_type=False))
        prepared=self.e.client.session.prepare_request(req)
        self.attach({'method':'GET','url':prepared.url,'query':params},'聊天导出请求')
        with self.e.client.session.send(prepared,timeout=(3,30),verify=False,stream=True) as response:
            chunks=[];size=0
            for chunk in response.iter_content(65536):
                chunks.append(chunk);size+=len(chunk)
                assert size<=10*1024*1024,'聊天导出超过10MiB检查上限'
            content=b''.join(chunks)
            meta={'http':response.status_code,'content_type':response.headers.get('Content-Type',''),
                  'disposition':response.headers.get('Content-Disposition',''),'length':len(content)}
            self.attach(meta,'聊天导出响应元数据')
            return meta,content

    def chat(self, case):
        n=int(case[CASE_ID].split('_')[1]);marker=self.cfg.get('api_coverage','chat_expected_text','').strip()
        if n==6 and not self.cfg.get('api_coverage','chat_empty_room_id','').strip():
            pytest.skip('ENVIRONMENT: 未配置独立无聊天样本会议室')
        configured_room=self.cfg.get('api_coverage','chat_sample_room_id','').strip()
        if configured_room:
            assert configured_room.isdigit() and int(configured_room)>0,'chat_sample_room_id必须为正整数'
        groups=self.summaries(int(configured_room)) if configured_room else self.summaries()
        if n==5:
            self.e.values['cov_invalid_group']='missing-'+uuid.uuid4().hex
            meta,content=self.export(self.e.values['cov_invalid_group'],{'type':1})
            assert meta['http']<500 and meta['http'] in (200,400,404)
            if meta['http']==200:
                try:result=json.loads(content)
                except ValueError:raise AssertionError('未知group返回了成功文件，不能当作正常拒绝')
                self.reject(result,case[CASE_ID])
            return
        assert groups,'前置失败：没有聊天导出可用的会议摘要'
        assert marker or n in (4,6),'前置失败：请配置[api_coverage] chat_expected_text作为会议唯一聊天标记'
        selected=[]
        discovery=[]
        if n==4:selected=[groups[0]]
        else:
            for group in groups:
                meta,content=self.export(group['groupId'],{'type':1})
                text=content.decode('utf-8-sig',errors='replace')
                match=meta['http']==200 and marker and marker in text
                item={'group':group,'response':meta,'contains_expected_text':bool(match)}
                try:item['json_response']=json.loads(content)
                except ValueError:pass
                discovery.append(item)
                if match:selected.append(group)
        self.attach({'expected_text':marker,'match_count':len(selected),'candidates':discovery},'聊天标记与归档文件定位证据')
        if n!=6:
            reasons=sorted({item['json_response'].get('code','')+'/'+item['json_response'].get('msg','')
                for item in discovery if isinstance(item.get('json_response'),dict)})
            assert len(selected)==1, f'前置关联失败：{len(groups)}个归档group中匹配{len(selected)}个；接口响应：{reasons}'
        if n==6:
            empty_room=self.cfg.get('api_coverage','chat_empty_room_id','').strip()
            if not empty_room:pytest.skip('ENVIRONMENT: 未配置独立无聊天样本会议室')
            rows=self.pages('/api/v1/room/record-summaries/room',{'roomId':int(empty_room)},method='GET')
            assert rows,'无聊天样本会议没有摘要'
            group=rows[0]
        else: group=selected[0]
        self.e.values['cov_chat_group']=group['groupId'];params=resolve(case[REQ_DATA],self.e.values)
        meta,content=self.export(group['groupId'],params)
        self.attach(group,'动态groupId及配置来源')
        if n==4:
            assert meta['http']<500
            try:result=json.loads(content)
            except ValueError:raise AssertionError('非法type返回了文件，文档与实现差异待修复')
            self.reject(result,case[CASE_ID]);return
        if n==6:
            assert meta['http']<500
            text=content.decode('utf-8',errors='replace')
            assert not marker or marker not in text,'无聊天样本混入其他会议标记'
            self.attach({'response_prefix':text[:1000],'group':group},'无聊天响应，需冻结空内容语义')
            if not content.strip():
                assert meta['http'] in (200,204),'空响应HTTP状态异常'
                return
            try:empty_response=json.loads(content)
            except ValueError:raise AssertionError('非空导出尚无空聊天结构基线，不能仅凭关键词判为通过')
            message=empty_response.get('msg','')
            assert '聊天' in message and any(word in message for word in ('空','没有','无')), '响应未明确说明聊天为空'
            self.reject(empty_response,case[CASE_ID])
            return
        assert meta['http']==200 and content,'没有成功导出文件'
        assert 'text/html' not in meta['content_type'].lower() and 'json' not in meta['content_type'].lower() and not content.lstrip().lower().startswith((b'<!doctype',b'<html',b'{"code"')),'登录/错误响应不能当作文件'
        if n==3:
            assert content.startswith(b'%PDF-'),'不是PDF文件'
            from pypdf import PdfReader
            pdf=PdfReader(io.BytesIO(content));assert len(pdf.pages)>0
            text='\n'.join(p.extract_text() or '' for p in pdf.pages)
            if text.strip():assert marker in text,'PDF内容不含本会议聊天标记'
            else:allure.attach('PDF可解析但文字不可提取，内容待人工验收','PDF内容验证限制',allure.attachment_type.TEXT)
        else:
            text=content.decode('utf-8-sig');assert marker in text
            allure.attach(text,'Markdown聊天内容',allure.attachment_type.TEXT)
