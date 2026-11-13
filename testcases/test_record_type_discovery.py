from types import SimpleNamespace

import pytest

from testcases.test_ces440_runtime import engine


def runtime():
    e=engine();e.protocol_version='4.40.1';e.client.extract_dict={}
    settings={('record','room_id'):'10000',('ces440','single_user_record_room_id'):'10002',
              ('control','authorized_user_1'):'1000000011'}
    e.config=SimpleNamespace(get=lambda section,key,default='':settings.get((section,key),default))
    e.specs={'R04_012':{'record_type_config':1}}
    return e


def sample(room=10001):
    return {'roomId':room,'type':1,'groupId':'real-group','durationSeconds':20,'creatorUserId':1000000011}


@pytest.mark.parametrize('source',['runtime','shared'])
def test_existing_extracted_room_is_used_before_unrelated_configured_rooms(source):
    e=runtime();calls=[]
    target=e.values if source=='runtime' else e.client.extract_dict
    target['record_summary_room_id_type1']=10001
    def pages(method,path,payload):
        calls.append((path,payload.copy()))
        assert payload['roomId']==10001
        return {'data':{'records':[sample()]}}
    e.pages=pages;e.select_record_type_sample(1)
    assert len(calls)==1 and e.values['record_summary_room_id_type1']==10001
    assert e.client.extract_dict['record_summary_room_id_type1']==10001


def test_standalone_case_discovers_room_from_configured_user_then_verifies_type():
    e=runtime();calls=[]
    e.values['record_summary_room_id_type1']=10009
    def pages(method,path,payload):
        calls.append((path,payload.copy()))
        if path.endswith('/room'):
            return {'data':{'records':[sample()] if payload['roomId']==10001 else []}}
        assert path=='/api/v1/room/record-summaries'
        assert payload=={'userId':1000000011,'onlyCreated':True}
        return {'data':{'records':[dict(sample(99),type=3),sample()]}}
    e.pages=pages;e.select_record_type_sample(1)
    assert [p.get('roomId') for _,p in calls]==[10009,10000,10002,None,10001]
    assert e.values['record_summary_room_id_type1']==10001


def test_absence_is_reported_only_after_config_and_user_lookup():
    e=runtime();calls=[]
    e.pages=lambda method,path,payload:(calls.append((path,payload.copy())) or {'data':{'records':[]}})
    with pytest.raises(pytest.skip.Exception,match='录制用户摘要'):
        e.select_record_type_sample(1)
    assert len(calls)==3 and calls[-1][1]['userId']==1000000011
    assert 'record_summary_room_id_type1' not in e.client.extract_dict


def test_user_discovery_cannot_take_another_users_summary():
    e=runtime()
    e.pages=lambda method,path,payload:{'data':{'records':[] if path.endswith('/room')
        else [dict(sample(),creatorUserId=12345)]}}
    with pytest.raises(AssertionError,match='其他用户'):
        e.select_record_type_sample(1)


def test_invalid_extracted_template_never_reaches_http():
    e=runtime();e.values['record_summary_room_id_type1']='${unresolved}'
    e.pages=lambda *args:pytest.fail('Unresolved ID must not be sent')
    with pytest.raises(AssertionError,match='未解析变量'):
        e.select_record_type_sample(1)
