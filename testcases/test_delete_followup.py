"""Deletion follow-up must share the gate, order and outcome of its producer."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from common.case_version import catalog, order_runtime_cases, select_version_cases
from common.ces440 import manifest
from common.execution_gates import filter_gates
from testcases.test_case_version import workbook_cases
from testcases.test_ces440_runtime import engine
from tools.build_api_coverage_cases import deletion_specs

CHAIN=('R04_040_01','R04_040_02','R04_040_04')


def chain(version):
    items=[row for row in workbook_cases(enabled=True) if row['case_data']['用例ID'] in CHAIN]
    return select_version_cases(items,version)[0]


def test_postcheck_dependency_survives_both_generators():
    spec=deletion_specs()['R04_040_04']
    assert spec==manifest()['cases']['R04_040_04']
    overrides=json.loads(Path('data/api_revision_overrides.json').read_text(encoding='utf-8'))
    assert spec==overrides['cases']['R04_040_04']
    metadata=catalog()['cases']['R04_040_04']
    assert metadata['runtime_depends']==['R04_040_02']
    assert metadata['runtime_from']=='4.40.0' and metadata['min_version']=='4.39.8'
    assert spec['requires_record_delete'] and not spec.get('controlled_delete')


@pytest.mark.parametrize('version',['4.40','4.40.0','4.40.1'])
@pytest.mark.parametrize('enabled',[False,True])
def test_probe_delete_and_postcheck_share_switch(version,enabled):
    config=SimpleNamespace(getboolean=lambda section,key,default=False:enabled)
    selected,excluded=filter_gates(chain(version),config)
    if enabled:
        assert {i['case_data']['用例ID'] for i in selected}==set(CHAIN)
        assert not excluded
    else:
        assert not selected
        assert {i['case_id'] for i in excluded}==set(CHAIN)
        assert all('真实录制删除默认关闭' in i['reason'] for i in excluded)


def test_old_revision_keeps_its_original_selection_and_execution():
    items=chain('4.39.8')
    selected,excluded=filter_gates(items,SimpleNamespace(getboolean=lambda *args:False))
    assert {i['case_data']['用例ID'] for i in selected}==set(CHAIN) and not excluded
    assert not any(i.get('version_runtime') for i in order_runtime_cases(selected))


def test_enabled_chain_orders_probe_then_delete_then_postcheck():
    items=chain('4.40.1')
    items.sort(key=lambda item:-CHAIN.index(item['case_data']['用例ID']))
    ordered=order_runtime_cases(items)
    assert [item['case_data']['用例ID'] for item in ordered]==list(CHAIN)
    assert all(item.get('version_runtime') for item in ordered)


@pytest.mark.parametrize('prior',[None,'failed','skipped'])
def test_postcheck_never_sends_request_without_successful_delete(prior,monkeypatch):
    item=chain('4.40.1')[-1]
    e=engine();e.protocol_version='4.40.1'
    e.specs={'R04_040_04':copy.deepcopy(manifest()['cases']['R04_040_04'])}
    if prior is not None:e.results['R04_040_02']=prior
    e.send=lambda *args,**kwargs:pytest.fail('Postcheck must not query undeleted files')
    monkeypatch.setattr('common.execution_gates.select_disposable_case',lambda *args:pytest.fail('Postcheck must not pick another group'))
    with pytest.raises(pytest.skip.Exception,match='DEPENDENCY: R04_040_02'):
        e.run(item['case_data'])


@pytest.mark.parametrize('remaining_files',[[],[{'recordId':'still-present'}]])
def test_postcheck_uses_deleted_group_and_keeps_empty_list_assertion(remaining_files,monkeypatch):
    item=next(row for row in chain('4.40.1') if row['case_data']['用例ID']=='R04_040_04')
    e=engine();e.protocol_version='4.40.1'
    e.specs={'R04_040_04':copy.deepcopy(manifest()['cases']['R04_040_04'])}
    e.results['R04_040_02']='passed'
    e.values['record_summary_delete_with_files_group_id']='deleted-group'
    calls=[]
    def send(method,path,payload,**kwargs):
        calls.append((method,path,payload))
        return {'code':'0','msg':'SUCCESS','data':{'records':remaining_files}}
    e.send=send
    monkeypatch.setattr('common.execution_gates.select_disposable_case',lambda *args:pytest.fail('Postcheck must reuse deleted group'))
    if remaining_files:
        with pytest.raises(AssertionError):e.run(item['case_data'])
    else:
        e.run(item['case_data'])
        assert e.results['R04_040_04']=='passed'
    assert len(calls)==1 and calls[0][0]=='GET'
    assert calls[0][1]=='/api/v1/room/record-summaries/deleted-group/records'
