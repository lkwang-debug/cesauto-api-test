"""Explicit online/deletion gates independent of the protocol minimum."""
import json
from pathlib import Path

from common.api_versions import is_440
from common.online_sequence import REJOIN_CASES, rejoin_enabled


def destructive(method, path, data):
    return method == 'DELETE' and '/record-summaries' in path and isinstance(data,dict) and any(
        isinstance(data.get(k),list) and bool(data[k]) for k in ('groupIds','recordIds'))


def filter_gates(items, config):
    specs=json.loads(Path('data/ces440_manifest.json').read_text(encoding='utf-8'))['cases']
    kept=[];excluded=[]
    for item in items:
        c=item['case_data'];cid=c['用例ID'];s=specs.get(cid,{})
        reason=None
        if s.get('online') or cid.startswith('MC09_'):
            if not config.getboolean('api_coverage','online_enabled',False):reason='在线场景默认关闭，需要人工准备专用A/B'
        if not reason and cid in REJOIN_CASES and not rejoin_enabled(config):
            reason='重复请出默认关闭：需要重新入会；单次入会流程保留一次真实请出'
        if is_440(item['version_info']['version_family']) and (
                destructive(c['请求方法'],c['接口路径'] or '',c['请求数据'])
                or s.get('controlled_delete') or s.get('requires_record_delete')):
            if not config.getboolean('api_coverage','record_delete_enabled',False):reason='真实录制删除默认关闭，需要独立可删除会议室'
        if reason:excluded.append({'case_id':cid,'min_version':item['version_info']['min_version'],'reason':reason})
        else:kept.append(item)
    return kept,excluded


def prepare_delete(engine):
    from common.api_coverage import Coverage
    cfg=engine.config;c=Coverage(engine)
    assert cfg.getboolean('api_coverage','record_delete_enabled',False),'录制真实删除未启用'
    client=engine.client
    rid=cfg.getint('api_coverage','disposable_record_room_id',0)
    protected={cfg.getint('record','room_id',0),cfg.getint('ces440','single_user_record_room_id',0)}
    assert rid>0 and rid not in protected,'可删除会议室不能为空，不能使用全局/单用户录制验收样本'
    if not hasattr(client,'_disposable_allowlist'):
        groups=[]
        for kind in (1,3):
            groups+=c.pages('/api/v1/room/record-summaries/room',{'roomId':rid,'type':kind},method='GET')
        group_ids={g['groupId'] for g in groups};record_ids=set();with_files=[]
        for group in group_ids:
            records=c.pages('/api/v1/room/record-summaries/'+group+'/records',{},method='GET')
            tasks=c.pages('/api/v1/room/record-summaries/'+group+'/record-tasks',{},method='GET')
            record_ids.update(r['recordId'] for r in records+tasks)
            if records and all(row.get('status')==6 and row.get('fileId') for row in records):with_files.append(group)
        assert with_files,'独立可删除会议室没有非空录制文件样本'
        client._disposable_allowlist={'roomId':rid,'groups':group_ids,'records':record_ids,'with_files':with_files}
    return client._disposable_allowlist


def select_disposable_case(engine, cid):
    owned=prepare_delete(engine);client=engine.client
    used=getattr(client,'_disposable_consumed',set())
    if cid=='R04_040_02':
        group=getattr(client,'_disposable_probed_group',None)
        assert group in owned['with_files'] and group not in used,'删除文件前必须成功执行同组文件存在性检查'
    else:
        remaining=[g for g in owned['with_files'] if g not in used]
        assert remaining,'可删除样本已耗尽；需要独立会议室中更多已完成group，禁止复用已删除组'
        group=remaining[0]
        if cid=='R04_040_01':client._disposable_probed_group=group
    if cid!='R04_040_01':used.add(group)
    client._disposable_consumed=used
    key={'R04_039':'record_summary_group_id','R04_040':'record_summary_group_id_batch'}.get(cid,'record_summary_delete_with_files_group_id')
    engine.values[key]=group
    if hasattr(client,'extract_dict'):client.extract_dict[key]=group
    return group


def guard_delete(engine, method, path, data):
    if not destructive(method,path,data):return
    owned=prepare_delete(engine)
    for key,kind in [('groupIds','groups'),('recordIds','records')]:
        if data.get(key):assert set(data[key]).issubset(owned[kind]),'禁止删除独立可删除会议室以外的样本'
