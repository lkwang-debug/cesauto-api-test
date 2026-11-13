"""One source of online fixture parameters for API coverage and MC09."""
import json
import uuid

from common.config_util import online_state_path


def parameters(config):
    settings=config.items('api_coverage')
    state_file=online_state_path(config)
    saved={}
    if state_file.exists():
        saved=json.loads(state_file.read_text(encoding='utf-8'))
        assert saved.get('api_base_url','').rstrip('/')==config.get('api','base_url','').rstrip('/'), '在线前置记录属于其他环境，请重新准备'
    rooms=saved.get('rooms',[]);users=saved.get('users',[])
    room=str(settings.get('online_room_id','')).strip() or str(rooms[0]['roomId'] if rooms else '')
    a=str(settings.get('online_user_a','')).strip() or (users[0]['userName'] if users else '')
    b=str(settings.get('online_user_b','')).strip() or (users[1]['userName'] if len(users)>1 else '')
    assert room.isdigit() and int(room)>0 and a and b and a!=b, '请先运行prepare_api_coverage_online.py；或填写会议号和A/B登录账号'
    consistent=(rooms and len(users)>1 and str(rooms[0]['roomId'])==room and users[0]['userName']==a and users[1]['userName']==b)
    reference=rooms[1]['roomId'] if consistent and len(rooms)>1 else None
    return {'room_id':int(room),'user_a':a,'user_b':b,'reference_room_id':reference,
            'source':str(state_file) if consistent else 'config.ini [api_coverage]'}


def validate(coverage, *, require_reference=False, allow_configured_room=False, prepare_reference=False):
    config=coverage.cfg
    assert config.getboolean('api_coverage','online_enabled',False), '在线操作未启用：online_enabled=false'
    p=parameters(config);room=coverage.room(p['room_id'])
    explicit=str(config.items('api_coverage').get('online_room_id','')).strip()==str(p['room_id'])
    configured=allow_configured_room and explicit
    assert configured or room.get('roomName','').startswith('API-COVERAGE-'), '只允许操作API-COVERAGE-专用会议'
    users=[coverage.user(p[k]) for k in ('user_a','user_b')]
    assert all(u['userName'] in coverage.auth(p['room_id']) for u in users), 'A/B缺少目标会议授权'
    if p['reference_room_id'] is None and require_reference and prepare_reference:
        # Use the explicitly selected live meeting as-is. Only the independent
        # reference room is created; target permissions and account data are untouched.
        for user in users:
            from common.api_coverage import online_flag
            assert online_flag(coverage.ok(coverage.call('/api/v1/room/userInRoom',{
                'roomId':p['room_id'],'userName':user['userName']}))), '请先将A/B加入配置的同一会议'
        created=coverage.ok(coverage.call('/api/v1/room/addRoomInfo',{
            'roomName':'API-COVERAGE-REFERENCE-'+uuid.uuid4().hex[:12], 'verifyMode':'1',
            'maxUserCount':10,'callBitrate':4,'videoNum':1,'meetingMinutes':False,
            'terminalReInvite':False,'autoRecord':0,'roomMode':'standard'}))
        reference=int(created['roomId'])
        coverage.authorize(reference,[(p['user_a'],3),(p['user_b'],2)])
        assert all(u['userName'] in coverage.auth(reference) for u in users),'对照会议授权未生效'
        state=online_state_path(config);state.parent.mkdir(parents=True,exist_ok=True)
        state.write_text(json.dumps({'api_base_url':config.get('api','base_url','').rstrip('/'),
            'protocol_version':coverage.version,
            'users':[{k:u[k] for k in ('userName','userId','departId')} for u in users],
            'rooms':[{'roomId':p['room_id'],'roomName':room['roomName']},
                     {'roomId':reference,'roomName':created['roomName']}]},ensure_ascii=False,indent=2),encoding='utf-8')
        p['reference_room_id']=reference
        p['source']+='；对照会议由接口自动准备'
    if p['reference_room_id'] is not None:
        assert p['reference_room_id']!=p['room_id'], '对照会议不能等于目标会议'
        other=coverage.room(p['reference_room_id'])
        assert other.get('roomName','').startswith('API-COVERAGE-'), '对照会议必须是专用测试会议'
        assert all(u['userName'] in coverage.auth(p['reference_room_id']) for u in users), 'A/B缺少对照会议权限'
    elif require_reference:
        raise AssertionError('此场景需要对照会议；请先运行prepare_api_coverage_online.py自动创建')
    p['users']=users
    p['room_depart_id']=room.get('departId')
    coverage.attach({k:v for k,v in p.items() if k!='users'}, '统一在线前置参数来源')
    return p


def bind_control(engine):
    """B is the ordinary attendee under removal; A is the retained administrator."""
    from common.api_coverage import Coverage
    p=validate(Coverage(engine),require_reference=True)
    target=p['users'][1]
    assert str(target.get('adminRole','2'))=='2', '请出对象B必须是普通账号，不能有系统管理权限'
    assert str(engine.config.get('control','room_id',''))!=str(p['room_id']), '不能对共享会控会议执行MC09破坏性场景'
    engine.values.update(v440_control_room_id=p['room_id'],v440_control_other_room_id=p['reference_room_id'],
        v440_control_user_name=p['user_b'],v440_control_user_id=target['userId'],
        v440_control_other_user_name=p['user_a'])
    return p
