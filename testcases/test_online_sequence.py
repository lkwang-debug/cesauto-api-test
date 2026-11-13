"""Exercise the real online runtime against a small stateful API double."""
from types import SimpleNamespace

import pytest

from common.api_coverage import Coverage
from common.online_sequence import SINGLE_JOIN_ORDER
from tools.build_api_coverage_cases import build


def setup_sequence(monkeypatch):
    cfg=SimpleNamespace(getboolean=lambda section,key,default=False:key=='online_enabled',
                        get=lambda *args:'http://sequence.test',getint=lambda *args:1)
    values={'cov_room':11,'cov_other':12,'cov_a':'A','cov_b':'B','cov_a_id':101,'cov_b_id':102,
            'cov_department':9,'cov_log_start':'2026-11-12 00:00:00','cov_log_end':'2026-11-12 23:59:59',
            'cov_message':'unique marker'}
    client=SimpleNamespace()
    engine=SimpleNamespace(config=cfg,client=client,values=values,protocol_version='4.40.1')
    c=Coverage(engine)
    online={'A':True,'B':True};calls=[];departures=[];attached=[]
    c.fixture=lambda *args:None
    c.attach=lambda data,name:attached.append((name,data))
    c.auth=lambda room:{'A':'101','B':'102'}
    c.user=lambda name:{'userId':101 if name=='A' else 102}
    c.snapshot=lambda:{'auth':c.auth(11),'other_auth':c.auth(12),'a':c.user('A')}
    old={'roomId':11,'userName':'A','enterTime':'old enter','leaveTime':'old leave'}
    new={'roomId':11,'userName':'A','enterTime':'this enter','leaveTime':'this leave'}

    def call(path,payload,method='POST'):
        calls.append((path,payload.copy()))
        if path.endswith('/userInRoom'):data={'flag':online[payload['userName']]}
        elif path.endswith('/participant'):
            rows=[{'userName':name,'userId':101 if name=='A' else 102} for name,flag in online.items() if flag]
            size=payload['pageSize'];page=payload['pageNumber']
            data={'records':rows[(page-1)*size:page*size],'total':len(rows),'size':size,'current':page}
        elif path.endswith('/userNum'):data={'curUserCount':sum(online.values())}
        elif path.endswith('/roomLog'):data=[old]+([new] if departures else [])
        elif path.endswith('/kickOut'):
            assert payload['userFieldValue'] in ('101','A')
            if online['A']:
                departures.append('A');online['A']=False
            data=None
        elif path.endswith('/sendMsg'):data=None
        else:raise AssertionError('unexpected API: '+path)
        return {'code':'0','msg':'SUCCESS','data':data}

    c.call=call
    monkeypatch.setattr('common.api_coverage.time.sleep',lambda _:pytest.fail('No manual state changes or sleeps are needed'))
    rows,specs=build()
    cases={r[0]:{'用例ID':r[0],'接口路径':r[3],'请求数据':r[5]} for _,r in rows}
    return c,cases,specs,online,calls,departures,attached


def test_twelve_cases_finish_with_one_initial_join_and_one_real_departure(monkeypatch):
    c,cases,specs,online,calls,departures,attached=setup_sequence(monkeypatch)
    for cid in SINGLE_JOIN_ORDER:
        c.run(cases[cid],specs[cid])
    assert departures==['A'] and online=={'A':False,'B':True}
    # The second request deliberately exercises the already-offline kickOut case.
    assert len([p for path,p in calls if path.endswith('/kickOut')])==2
    assert len([p for path,p in calls if path.endswith('/sendMsg')])==5
    evidence=next(data for name,data in attached if name=='本轮实际入会离会记录')
    assert len(evidence)==1 and evidence[0]['leaveTime']=='this leave'


def test_departure_check_run_alone_creates_its_own_history_without_manual_exit(monkeypatch):
    c,cases,specs,online,calls,departures,_=setup_sequence(monkeypatch)
    for cid in ('S34_002','S35_003','S38_005'):
        c.run(cases[cid],specs[cid])
    assert departures==['A'] and online['B']
    assert len([p for path,p in calls if path.endswith('/kickOut')])==1


def test_ambiguous_kickout_is_not_retried_by_following_cases(monkeypatch):
    c,cases,specs,_,_,_,_=setup_sequence(monkeypatch)
    original=c.call;attempts=[]
    def call(path,payload,method='POST'):
        if path.endswith('/kickOut'):
            attempts.append(payload);raise TimeoutError('response lost')
        return original(path,payload,method)
    c.call=call
    with pytest.raises(TimeoutError):c.run(cases['S37_001'],specs['S37_001'])
    with pytest.raises(AssertionError,match='不能继续'):
        c.run(cases['S35_003'],specs['S35_003'])
    assert len(attempts)==1


def test_repeated_kickout_variants_do_not_wait_or_send_in_default_mode(monkeypatch):
    c,cases,specs,_,calls,_,_=setup_sequence(monkeypatch)
    for cid in ('S37_002','S37_003','S37_004'):
        with pytest.raises(pytest.skip.Exception):c.run(cases[cid],specs[cid])
    assert calls==[]


def test_earlier_history_cannot_satisfy_this_run(monkeypatch):
    c,cases,specs,_,_,_,_=setup_sequence(monkeypatch)
    original=c.call
    def stale(path,payload,method='POST'):
        result=original(path,payload,method)
        if path.endswith('/roomLog'):result['data']=result['data'][:1]
        return result
    c.call=stale
    from itertools import count
    ticks=count(0,31)
    c.run(cases['S37_001'],specs['S37_001'])
    monkeypatch.setattr('common.api_coverage.time.monotonic',lambda:next(ticks))
    with pytest.raises(AssertionError,match='没有本轮'):
        c.run(cases['S34_002'],specs['S34_002'])


def test_departure_count_waits_for_delayed_count_without_kicking_again(monkeypatch):
    c,cases,specs,online,_,departures,_=setup_sequence(monkeypatch)
    c.run(cases['S37_001'],specs['S37_001'])
    original=c.call;counts=iter([2,2,2,1]);delays=[]
    def delayed(path,payload,method='POST'):
        result=original(path,payload,method)
        if path.endswith('/userNum'):result['data']['curUserCount']=next(counts)
        return result
    c.call=delayed
    monkeypatch.setattr('common.api_coverage.time.sleep',lambda seconds:delays.append(seconds))
    c.run(cases['S35_003'],specs['S35_003'])
    assert delays==[2] and departures==['A'] and online['B']


def test_online_history_uses_meeting_department_and_beijing_time(monkeypatch):
    from datetime import datetime,timedelta,timezone
    c,_,_,_,_,_,_=setup_sequence(monkeypatch)
    monkeypatch.setattr('common.online_fixture.validate',lambda *args,**kwargs:{
        'room_id':11,'reference_room_id':12,'user_a':'A','user_b':'B','room_depart_id':1,
        'users':[{'userId':101,'departId':2},{'userId':102,'departId':2}]})
    Coverage.fixture(c,'S34_002',online=True)
    assert c.e.values['cov_department']==1
    now=datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
    end=datetime.strptime(c.e.values['cov_log_end'],'%Y-%m-%d %H:%M:%S')
    assert 0<(end-now).total_seconds()<65


def test_all_positive_messages_have_unique_documented_content():
    from tools.build_api_coverage_cases import body
    for n in range(1,6):
        assert body('S38',n)['appBackNotify']=='${cov_message}'
