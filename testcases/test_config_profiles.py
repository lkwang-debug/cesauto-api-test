import json
from types import SimpleNamespace

import pytest

from common.config_util import ConfigUtil, deployment_evidence_path, online_state_path
from common.online_fixture import parameters,validate,bind_control


def config(tmp_path,active='one'):
    base=tmp_path/'config.ini'
    values = {
        'one': ('http://one.test:28080', 'first', 'percent%value', '4.40.1'),
        'two': ('http://two.test:28080', 'second', 'second-secret', '4.39.8'),
    }
    url, key, secret, version = values[active]
    base.write_text(f'[api]\nbase_url = {url}\ntimeout = 30\n[auth]\nkey = {key}\nsecret = {secret}\n[test]\nexecute_version = {version}\n[api_coverage]\nonline_enabled = true\n',encoding='utf-8')
    return ConfigUtil(str(base))


def test_switching_environment_only_edits_single_config_file(tmp_path):
    first=config(tmp_path)
    assert first.get('api','base_url')=='http://one.test:28080'
    assert first.getint('api','timeout')==30
    assert first.get('auth','secret')=='percent%value'
    assert first.get('test','execute_version')=='4.40.1'
    second=config(tmp_path,'two')
    assert second.get('auth','key')=='second'
    assert second.get('api','base_url')=='http://two.test:28080'
    assert second.getint('api','timeout')==30
    assert second.get('test','execute_version')=='4.39.8'
    assert deployment_evidence_path(first)!=deployment_evidence_path(second)
    assert online_state_path(first)!=online_state_path(second)
    assert sorted(p.name for p in tmp_path.iterdir()) == ['config.ini']


def test_external_environment_files_cannot_override_single_config(tmp_path):
    c = config(tmp_path)
    c.config.add_section('environment')
    c.config.set('environment', 'active', 'other')
    with open(c.config_file, 'w', encoding='utf-8') as stream:
        c.config.write(stream)
    folder = tmp_path / 'environments'
    folder.mkdir()
    (folder / 'other.ini').write_text('[api]\nbase_url=http://wrong.test\n', encoding='utf-8')
    loaded = ConfigUtil(c.config_file)
    assert loaded.get('api', 'base_url') == 'http://one.test:28080'
    assert loaded.get('auth', 'secret') == 'percent%value'


def test_flat_configs_and_explicit_evidence_path_still_work(tmp_path):
    p=tmp_path/'flat.ini';p.write_text('[api]\nbase_url=http://flat.test:1\n[api_coverage]\nserver_version_evidence=custom.json\n',encoding='utf-8')
    c=ConfigUtil(str(p))
    assert c.get('api','base_url')=='http://flat.test:1'
    assert str(deployment_evidence_path(c))=='custom.json'


def saved_fixture(c):
    return {'api_base_url':c.get('api','base_url'), 'protocol_version':'4.40.1',
            'rooms':[{'roomId':11},{'roomId':12}],
            'users':[{'userName':'alice','userId':101},{'userName':'bob','userId':102}]}


def test_online_context_loads_prepared_ids_without_manual_fields(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path);c=config(tmp_path)
    state=online_state_path(c);state.parent.mkdir(parents=True)
    state.write_text(json.dumps(saved_fixture(c)),encoding='utf-8')
    p=parameters(c)
    assert p['room_id']==11 and p['reference_room_id']==12
    assert p['user_a']=='alice' and p['user_b']=='bob'
    c.config.set('api_coverage','online_room_id','21')
    assert parameters(c)['reference_room_id'] is None, '显式换会议后不能沿用旧对照会议'


def test_state_cannot_cross_environment_or_api_address(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path);c=config(tmp_path)
    state=online_state_path(c);state.parent.mkdir(parents=True)
    item=saved_fixture(c);item['api_base_url']='http://wrong.test:28080'
    state.write_text(json.dumps(item),encoding='utf-8')
    with pytest.raises(AssertionError,match='其他环境'):parameters(c)
    state.unlink()
    with pytest.raises(AssertionError,match='先运行'):parameters(c)


def fake_coverage(c):
    e=SimpleNamespace(config=c,values={})
    coverage=SimpleNamespace(cfg=c,room=lambda rid:{'roomId':rid,'roomName':'API-COVERAGE-'+str(rid)},
        user=lambda n:{'userName':n,'userId':101 if n=='alice' else 102,'adminRole':'2'},
        auth=lambda rid:{'alice':'101','bob':'102'},attach=lambda *a:None)
    return e,coverage


def test_control_parameters_use_online_b_and_real_user_id_without_verified_flag(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path);c=config(tmp_path)
    state=online_state_path(c);state.parent.mkdir(parents=True);state.write_text(json.dumps(saved_fixture(c)),encoding='utf-8')
    e,coverage=fake_coverage(c)
    monkeypatch.setattr('common.api_coverage.Coverage',lambda _:coverage)
    bind_control(e)
    assert e.values['v440_control_user_id']==102
    assert e.values['v440_control_user_name']=='bob'
    assert e.values['v440_control_other_user_name']=='alice'
    assert e.values['v440_control_room_id']==11 and e.values['v440_control_other_room_id']==12
    assert 'v440_control_fixture_verified' not in e.values
    coverage.user=lambda n:{'userName':n,'userId':102,'adminRole':'3'}
    with pytest.raises(AssertionError,match='普通账号'):bind_control(e)


def test_live_validation_rejects_missing_permission_or_shared_rooms(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path);c=config(tmp_path)
    state=online_state_path(c);state.parent.mkdir(parents=True);state.write_text(json.dumps(saved_fixture(c)),encoding='utf-8')
    _,coverage=fake_coverage(c)
    coverage.auth=lambda rid:{}
    with pytest.raises(AssertionError,match='缺少目标'):validate(coverage)
    coverage.auth=lambda rid:{'alice':'101','bob':'102'}
    coverage.room=lambda rid:{'roomId':rid,'roomName':'shared-room'}
    with pytest.raises(AssertionError,match='专用会议'):validate(coverage)


def test_explicit_online_room_gets_automatic_reference_without_touching_target(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path);c=config(tmp_path)
    for key,value in {'online_room_id':'11','online_user_a':'alice','online_user_b':'bob'}.items():
        c.config.set('api_coverage',key,value)
    _,coverage=fake_coverage(c);coverage.version='4.40.1'
    coverage.user=lambda n:{'userName':n,'userId':101 if n=='alice' else 102,'departId':9,'adminRole':'2'}
    coverage.room=lambda rid:{'roomId':rid,'roomName':'Existing test room' if rid==11 else 'API-COVERAGE-REFERENCE-new'}
    calls=[];authorizations=[]
    def call(path,payload):
        calls.append((path,payload))
        if path.endswith('/userInRoom'):return {'code':'0','data':{'flag':True}}
        assert path=='/api/v1/room/addRoomInfo'
        return {'code':'0','data':{'roomId':12,'roomName':payload['roomName']}}
    coverage.call=call;coverage.ok=lambda response:response['data']
    coverage.authorize=lambda rid,users:authorizations.append((rid,users))
    p=validate(coverage,require_reference=True,allow_configured_room=True,prepare_reference=True)
    assert p['room_id']==11 and p['reference_room_id']==12
    assert authorizations==[(12,[('alice',3),('bob',2)])]
    assert parameters(c)['reference_room_id']==12
    validate(coverage,require_reference=True,allow_configured_room=True,prepare_reference=True)
    assert sum(path.endswith('/addRoomInfo') for path,_ in calls)==1
    with pytest.raises(AssertionError,match='专用会议'):validate(coverage,require_reference=True)


def test_previous_effective_environment_values_are_preserved():
    from pathlib import Path
    from common.config_util import config_util
    p=Path('reports/config-simplification-20261112/before-effective.json')
    if not p.exists():pytest.skip('本机迁移前快照未携带')
    before=json.loads(p.read_text(encoding='utf-8'))
    for section in ('api','database','auth','test','control','record','desktop_recording','client_event'):
        for key,value in before[section].items():assert config_util.get(section,key)==value,(section,key)
    assert config_util.get('ces440','single_user_record_room_id')==before['ces440']['single_user_record_room_id']
    assert not any(k.startswith('control_') for k in config_util.items('ces440'))


def test_preparation_tool_saves_fixture_without_copying_ids_into_shared_config(tmp_path,monkeypatch):
    from tools import prepare_api_coverage_online as tool
    monkeypatch.chdir(tmp_path);c=config(tmp_path)
    proof=deployment_evidence_path(c);proof.parent.mkdir(parents=True)
    proof.write_text(json.dumps({'api_base_url':c.get('api','base_url'),'server_version':'4.40.1.3'}),encoding='utf-8')
    original=(tmp_path/'config.ini').read_bytes()
    monkeypatch.setattr(tool,'config_util',c)
    monkeypatch.setattr(tool,'RequestUtil',lambda:object())
    monkeypatch.setattr(tool,'Runtime',lambda *a:object())
    created=[];authorizations=[]
    def call(path,payload):
        assert path=='/api/v1/room/addRoomInfo'
        assert payload['roomName'].startswith('API-COVERAGE-')
        rid=100+len(created);created.append(rid)
        return {'code':'0','msg':'SUCCESS','data':{'roomId':rid,'roomName':payload['roomName']}}
    coverage=SimpleNamespace(user=lambda n:{'userName':n,'userId':1 if n=='alice' else 2,'departId':9},
        call=call,ok=lambda result:result['data'],authorize=lambda room,users:authorizations.append((room,users)),
        auth=lambda room:{'alice':'1','bob':'2'})
    monkeypatch.setattr(tool,'Coverage',lambda _:coverage)
    monkeypatch.setattr('sys.argv',['prepare','--user-a','alice','--user-b','bob','--test-version','4.40.1'])
    monkeypatch.setenv('CES_TEST_VERSION','4.40.1')
    tool.main()
    saved=json.loads(online_state_path(c).read_text(encoding='utf-8'))
    assert saved['rooms'][0]['roomId']==100 and saved['rooms'][1]['roomId']==101
    assert [u['userName'] for u in saved['users']]==['alice','bob']
    assert len(authorizations)==2 and all(users==[('alice',3),('bob',2)] for _,users in authorizations)
    assert (tmp_path/'config.ini').read_bytes()==original
    assert 'password' not in json.dumps(saved)
