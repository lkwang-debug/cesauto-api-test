import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from common.api_versions import normalize, rank
from common.case_version import catalog, select_version_cases
from common.execution_gates import guard_delete, filter_gates
from common.protocol_versions import profile, verify_response
from testcases.test_case_version import workbook_cases
from tools.build_api_coverage_cases import build


@pytest.mark.parametrize('raw,expected', [('4.40','4.40.0'),('4.40.0.6','4.40.0'),('4.40.1.3','4.40.1'),('4.39.7及之前','4.39.7')])
def test_patch_versions_never_collapse(raw,expected):
    assert normalize(raw)==expected


@pytest.mark.parametrize('raw',['4.40.2','4.40.9','4.40.X','4.39.9'])
def test_unaudited_revision_is_rejected(raw):
    with pytest.raises(ValueError):normalize(raw)


def test_69_workbook_cases_match_generator_and_58_are_common():
    rows,specs=build()
    assert len(rows)==69 and sum(s['runtime_kind']=='shared' for s in specs.values())==58
    actual={i['case_data']['用例ID']:i for i in workbook_cases()}
    metadata=catalog()['cases']
    for _,row in rows:
        cid=row[0]
        assert cid in actual
        assert metadata[cid]['min_version']==specs[cid]['min_version']
        assert metadata[cid]['runtime_depends']==[]
    common=[actual[c] for c,s in specs.items() if s['runtime_kind']=='shared']
    for version in ('4.39.7','4.39.8','4.40','4.40.0','4.40.1'):
        selected,_=select_version_cases(common,version)
        assert len(selected)==58
    revision=[actual[c] for c,s in specs.items() if s['runtime_kind']=='revision']
    for version in ('4.39.7','4.39.8','4.40','4.40.0'):
        assert select_version_cases(revision,version)[0]==[]
    assert len(select_version_cases(revision,'4.40.1')[0])==11


@pytest.mark.parametrize('version',['4.39.7','4.39.8'])
def test_original_old_cases_are_byte_equivalent_after_revision_changes(version):
    hashes=json.loads(Path('data/legacy_case_fingerprints.json').read_text(encoding='utf-8'))[version]
    selected,_=select_version_cases(workbook_cases(enabled=True),version)
    actual={i['case_data']['用例ID']:i['case_data'] for i in selected}
    assert hashes.keys() <= actual.keys()
    for cid,digest in hashes.items():
        payload=json.dumps(actual[cid],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
        assert hashlib.sha256(payload).hexdigest()==digest,cid


def test_protocols_and_task_parameters_are_distinct():
    assert profile('GET','/api/v1/room/record-summaries/g/records',{},'4.40')=='records_4400'
    assert profile('GET','/api/v1/room/record-summaries/g/records',{},'4.40.1')=='records_440'
    item=next(i for i in workbook_cases() if i['case_data']['用例ID']=='R04_026')
    old,_=select_version_cases([item],'4.40');new,_=select_version_cases([item],'4.40.1')
    assert old[0]['case_data']['请求数据']['status']==2
    assert new[0]['case_data']['请求数据']['status']==4
    with pytest.raises(AssertionError):verify_response({'code':'0','data':{'records':[{'recordId':'r','status':2}]}},'tasks_4401')
    verify_response({'code':'0','data':{'records':[{'recordId':'r','status':4}]}},'tasks_4401')


def test_root_update_wire_path_is_revision_specific():
    item=next(i for i in workbook_cases() if i['case_data']['用例ID']=='dept_440_069')
    old,_=select_version_cases([item],'4.40');new,_=select_version_cases([item],'4.40.1')
    assert old[0]['case_data']['接口路径'].endswith('/third/root')
    assert new[0]['case_data']['接口路径'].endswith('/third')
    data=new[0]['case_data']['请求数据']
    assert set(data['body'])=={'departName'} and 'code' in data['query']
    assert new[0]['version_info']['protocol_profile']=='department_update_440'


def test_inherited_permissions_are_discovered_without_hardcoded_account_names():
    from common.api_coverage import Coverage
    e=SimpleNamespace(config=None,protocol_version='4.40.1',client=SimpleNamespace(),values={})
    c=Coverage(e);created=[];c.attach=lambda *args:None
    def call(path,payload,method='POST'):
        if path.endswith('/addRoomInfo'):
            created.append(len(created)+10)
            return {'code':'0','msg':'SUCCESS','data':{'roomId':created[-1]}}
        return {'code':'1012','msg':'用户不存在','data':None}
    c.call=call;c.auth=lambda rid:{'arbitrary-global-admin':'99'}
    assert c.inherent_auth()=={'arbitrary-global-admin':'99'}
    assert c.inherent_auth()=={'arbitrary-global-admin':'99'} and len(created)==2
    e.client=SimpleNamespace();c.auth=lambda rid:{str(rid):str(rid)}
    with pytest.raises(AssertionError,match='不一致'):c.inherent_auth()


def chat_runner():
    from common.api_coverage import Coverage
    config=SimpleNamespace(get=lambda section,key,default='': 'UNIQUE_CHAT_MARKER' if key=='chat_expected_text' else default)
    e=SimpleNamespace(config=config,protocol_version='4.40.1',values={})
    c=Coverage(e);c.attach=lambda *a:None;c.summaries=lambda:[{'roomId':1,'groupId':'sample-group'}]
    return c


def test_chat_export_checks_marker_and_rejects_html_even_with_a_marker():
    c=chat_runner()
    c.export=lambda group,params:({'http':200,'content_type':'text/markdown'},b'# chat\nUNIQUE_CHAT_MARKER')
    c.chat({'用例ID':'R06_001','请求数据':{}})
    c.export=lambda group,params:({'http':200,'content_type':'text/html'},b'<html>UNIQUE_CHAT_MARKER</html>')
    with pytest.raises(AssertionError,match='错误响应'):c.chat({'用例ID':'R06_001','请求数据':{}})
    c.summaries=lambda:[{'groupId':'a'},{'groupId':'b'}]
    c.export=lambda group,params:({'http':200,'content_type':'text/markdown'},b'UNIQUE_CHAT_MARKER')
    with pytest.raises(AssertionError,match='匹配2个'):c.chat({'用例ID':'R06_001','请求数据':{}})


def test_pdf_export_must_be_a_parseable_document():
    import io
    from pypdf import PdfWriter
    writer=PdfWriter();writer.add_blank_page(width=200,height=200)
    output=io.BytesIO();writer.write(output)
    c=chat_runner()
    c.export=lambda group,params:({'http':200,'content_type':'application/pdf'},output.getvalue()) if params.get('type')==2 else ({'http':200,'content_type':'text/markdown'},b'UNIQUE_CHAT_MARKER')
    c.chat({'用例ID':'R06_003','请求数据':{'type':2}})
    c.export=lambda group,params:({'http':200,'content_type':'application/pdf'},b'UNIQUE_CHAT_MARKER')
    with pytest.raises(AssertionError,match='不是PDF'):c.chat({'用例ID':'R06_003','请求数据':{'type':2}})


@pytest.mark.parametrize('version,status',[('4.40.0',1),('4.40.0',2),('4.40.1',3),('4.40.1',4)])
def test_desktop_poll_waits_for_correct_revision_transient_states(version,status):
    from common.desktop_recording.api import recordings_ready
    from testcases.test_record_list_contract import record
    group={'tasks':[{'recordId':'r','status':status}],'files':[record()]}
    assert recordings_ready([group],'full',1,version) is False


@pytest.mark.parametrize('version,status',[('4.40.0',3),('4.40.1',2)])
def test_desktop_poll_rejects_states_from_other_revision(version,status):
    from common.desktop_recording.api import recordings_ready
    from testcases.test_record_list_contract import record
    group={'tasks':[{'recordId':'r','status':status}],'files':[record()]}
    with pytest.raises(AssertionError):recordings_ready([group],'full',1,version)


def test_440_alias_selection_and_dependencies_are_identical():
    from run_tests import version_plan
    left=version_plan('all','4.40')[0];right=version_plan('all','4.40.0')[0]
    assert left==right or [(i['case_data'],i['version_info']['protocol_profile']) for i in left]==[(i['case_data'],i['version_info']['protocol_profile']) for i in right]
    for version in ('4.39.7','4.39.8','4.40.0','4.40.1'):
        rows=version_plan('all',version)[0]
        available={i['case_data']['用例ID'] for i in rows}
        for item in rows:
            for dep in item['version_info'].get('runtime_depends',[]):
                assert dep in available
                assert rank(catalog()['cases'][dep]['min_version'])<=rank(version)


def test_applicability_upper_bound_is_enforced():
    item=next(i for i in workbook_cases() if i['case_data']['用例ID']=='S30_001')
    metadata=copy.deepcopy(catalog());metadata['cases']['S30_001']['max_version']='4.40.0'
    assert select_version_cases([item],'4.40',metadata)[0]
    selected,excluded=select_version_cases([item],'4.40.1',metadata)
    assert not selected and '适用上限' in excluded[0]['reason']


def test_real_delete_requires_enable_and_owned_ids(monkeypatch):
    e=SimpleNamespace(config=SimpleNamespace(getboolean=lambda *a:False))
    with pytest.raises(AssertionError,match='未启用'):
        guard_delete(e,'DELETE','/api/v1/room/record-summaries',{'groupIds':['acceptance-group']})
    monkeypatch.setattr('common.execution_gates.prepare_delete',lambda e:{'groups':{'disposable'},'records':{'owned-record'}})
    guard_delete(e,'DELETE','/api/v1/room/record-summaries',{'groupIds':['disposable']})
    with pytest.raises(AssertionError,match='禁止删除'):
        guard_delete(e,'DELETE','/api/v1/room/record-summaries',{'groupIds':['foreign']})


def test_disposable_groups_are_not_reused_and_file_delete_uses_probed_group(monkeypatch):
    from common.execution_gates import select_disposable_case
    owned={'with_files':['g1','g2','g3'],'groups':{'g1','g2','g3'}}
    monkeypatch.setattr('common.execution_gates.prepare_delete',lambda _:owned)
    e=SimpleNamespace(client=SimpleNamespace(extract_dict={}),values={})
    with pytest.raises(AssertionError,match='必须成功执行'):select_disposable_case(e,'R04_040_02')
    assert select_disposable_case(e,'R04_039')=='g1'
    assert select_disposable_case(e,'R04_040')=='g2'
    assert select_disposable_case(e,'R04_040_01')=='g3'
    assert select_disposable_case(e,'R04_040_02')=='g3'
    assert e.values['record_summary_delete_with_files_group_id']=='g3'
    with pytest.raises(AssertionError,match='耗尽'):select_disposable_case(e,'R04_039')


def test_failed_file_probe_never_reaches_delete_selection(monkeypatch):
    from testcases.test_ces440_runtime import engine
    e=engine();e.specs={'D':{'depends':['PROBE'],'controlled_delete':True}};e.results={'PROBE':'failed'}
    monkeypatch.setattr('common.execution_gates.select_disposable_case',lambda *a:pytest.fail('unsafe delete selection'))
    with pytest.raises(pytest.skip.Exception):
        e.run({'用例ID':'D','请求方法':'DELETE','接口路径':'/api/v1/room/record-summaries','请求数据':{'groupIds':['g']}})


def test_default_online_and_delete_gates_explain_exclusions():
    rows,_=select_version_cases(workbook_cases(enabled=True),'4.40.1')
    c=SimpleNamespace(getboolean=lambda *a:False)
    selected,excluded=filter_gates(rows,c)
    excluded_ids={i['case_id'] for i in excluded}
    assert {'S34_002','S35_002','S35_003','S37_001','S38_001'}<=excluded_ids
    assert 'S37_005' in excluded_ids and 'S38_005' in excluded_ids
    assert 'R04_040_02' in excluded_ids


def test_unverified_old_revision_does_not_inherit_new_error_message():
    from testcases.test_ces440_runtime import engine
    from common.excel_reader import CASE_ID, REQ_DATA, RESP_ASSERT
    e=engine();e.protocol_version='4.40.0'
    e.specs={'R':{'assertions':{'$.code':'9003','$.msg':'new message'},
                  'revision_assertions':{'4.40.1':{'$.code':'9003','$.msg':'new message'}}}}
    e.send=lambda *a,**k:{'code':'1027','msg':'old rejection','data':None}
    case={CASE_ID:'R','请求方法':'POST','接口路径':'/test',REQ_DATA:{},RESP_ASSERT:{}}
    e.run(case)
    assert e.results['R']=='passed'
    e.protocol_version='4.40.1'
    with pytest.raises(AssertionError):e.run(case)


def test_single_user_id_is_sent_as_documented_string():
    from common.api_coverage import Coverage
    values={'cov_room':1,'cov_other':2,'cov_a':'a','cov_b':'b','cov_a_id':12,'cov_b_id':13,'cov_message':'marker'}
    e=SimpleNamespace(config=None,protocol_version='4.40.1',values=values)
    c=Coverage(e);c.fixture=lambda *a:None;c.attach=lambda *a:None
    c.snapshot=lambda:{'auth':{},'other_auth':{},'a':{'userId':12}}
    c.auth=lambda _:{};c.user=lambda _: {'userId':12}
    seen=[]
    def call(path,payload,method='POST'):
        seen.append(payload);return {'code':'0','msg':'SUCCESS','data':[]}
    c.call=call
    c.run({'用例ID':'S38_001','接口路径':'/api/v1/room/sendMsg','请求数据':
            {'roomId':'${cov_room}','userFieldType':1,'userFieldValue':'${cov_a_id}'}},{})
    assert seen[0]['userFieldValue']=='12' and type(seen[0]['userFieldValue']) is str


def test_version_mismatch_stops_before_network_or_report_cleanup(monkeypatch):
    import run_tests
    monkeypatch.setattr(run_tests,'_run_preflight',lambda _:pytest.fail('network must not run'))
    monkeypatch.setattr(run_tests.runner_util,'cleanup_path',lambda _:pytest.fail('report must remain'))
    assert run_tests.run('api-coverage',test_version='4.40',open_report=False)==2


def test_online_checks_do_not_accept_truthy_false_or_substring_identities():
    from common.api_coverage import online_flag,participant_matches
    with pytest.raises(AssertionError):online_flag({'flag':'false'})
    assert online_flag({'flag':False}) is False
    assert not participant_matches('100012','a',10001)
    assert not participant_matches({'userName':'alice-other','userId':100012},'alice',10001)
    assert participant_matches({'userName':'alice','userId':10001},'alice',10001)
    assert participant_matches('{"userName":"alice","userId":10001}','alice',10001)


def test_chat_export_is_disabled_until_custom_client_exists():
    from run_tests import version_plan
    assert not any(i['case_data']['用例ID'].startswith('R06_') for i in version_plan('ces440-changes','4.40.1')[0])
    rows={i['case_data']['用例ID']:i['case_data'] for i in workbook_cases()}
    assert all(rows[f'R06_{n:03d}']['是否运行']=='否' for n in range(1,7))


def test_rejected_requests_cannot_hide_user_overwrites_or_lost_record_files():
    from common.api_coverage import Coverage
    c=Coverage(SimpleNamespace(config=None,protocol_version='4.40.1'));c.attach=lambda *a:None
    before={'accounts':{'a':{'password':'old'}},'authorization':{'a':'1'}}
    with pytest.raises(AssertionError,match='改变'):
        c.verify_rejection_snapshot(before,{**before,'accounts':{'a':{'password':'new'}}},'user')
    snapshot={'groups':['g'],'tasks':['r'],'files':['f']}
    with pytest.raises(AssertionError,match='丢失'):
        c.verify_rejection_snapshot(snapshot,{**snapshot,'files':[]},'record')
    c.verify_rejection_snapshot(snapshot,{'groups':['g','new-g'],'tasks':['r'],'files':['f','new-f']},'record')


def test_summary_type_uses_real_configured_sample_and_checks_room_identity():
    from testcases.test_ces440_runtime import engine
    e=engine();e.protocol_version='4.40.1'
    e.config=SimpleNamespace(get=lambda section,key,default='': '10000' if section=='record' else '10001')
    e.specs={'R':{'record_type_config':1}};seen=[]
    def pages(method,path,payload):
        seen.append(payload['roomId'])
        records=[] if payload['roomId']==10000 else [{'roomId':10001,'type':1,'groupId':'sample','durationSeconds':10}]
        return {'code':'0','msg':'SUCCESS','data':{'records':records}}
    e.pages=pages
    case={'用例ID':'R','请求方法':'GET','接口路径':'/api/v1/room/record-summaries/room','请求数据':{'roomId':'${unresolved}'},'响应断言':{}}
    e.run(case)
    assert seen==[10000,10001] and e.values['record_summary_room_id_type1']==10001
    e.pages=lambda *a: {'data':{'records':[{'roomId':999,'type':1,'groupId':'wrong','durationSeconds':10}]}}
    with pytest.raises(AssertionError):e.run(case)


def test_transient_files_may_lack_not_yet_generated_metadata():
    from common.record_list_contract import validate_records
    validate_records([{'status':3},{'status':4,'md5':None}])
    with pytest.raises(AssertionError):validate_records([{'status':6}])


def test_online_only_suite_defaults_to_12_once_join_cases_and_retains_optional_variants(monkeypatch):
    import run_tests
    from tools.build_api_coverage_cases import ONLINE
    from common.online_sequence import REJOIN_CASES, SINGLE_JOIN_ORDER
    original=run_tests.config_util.getboolean
    def enabled(section,key,default=False):
        if section=='api_coverage' and key=='online_enabled':return True
        if section=='api_coverage' and key=='online_rejoin_enabled':return False
        return original(section,key,default)
    monkeypatch.setattr(run_tests.config_util,'getboolean',enabled)
    for version in ('4.39.7','4.39.8','4.40.0','4.40.1'):
        selected,excluded=run_tests.version_plan('api-online',version)
        assert {i['case_data']['用例ID'] for i in selected}==ONLINE-REJOIN_CASES
        assert [i['case_data']['用例ID'] for i in selected]==list(SINGLE_JOIN_ORDER)
        assert REJOIN_CASES <= {i['case_id'] for i in excluded}
    monkeypatch.setattr(run_tests.config_util,'getboolean',lambda section,key,default=False:
                        True if section=='api_coverage' and key in ('online_enabled','online_rejoin_enabled') else original(section,key,default))
    selected,_=run_tests.version_plan('api-online','4.40.1')
    assert {i['case_data']['用例ID'] for i in selected}==ONLINE
    monkeypatch.setattr(run_tests.config_util,'getboolean',lambda *args:False)
    assert run_tests.version_plan('api-online','4.40.1')[0]==[]


def test_online_offline_precondition_waits_for_a_to_leave(monkeypatch):
    from common.api_coverage import Coverage
    calls=[];delays=[]
    e=SimpleNamespace(config=SimpleNamespace(getint=lambda *a:120),values={'cov_room':99},protocol_version='4.40.1')
    c=Coverage(e)
    a_states=iter([True,False])
    def call(path,payload,method='POST'):
        calls.append(payload)
        flag=next(a_states) if payload['userName']=='A' else True
        return {'code':'0','msg':'SUCCESS','data':{'flag':flag}}
    c.call=call
    monkeypatch.setattr('common.api_coverage.time.sleep',lambda seconds:delays.append(seconds))
    c.waiting_online(['B'],offline=['A'])
    assert delays==[2]
    assert [p['userName'] for p in calls]==['B','A','B','A']
