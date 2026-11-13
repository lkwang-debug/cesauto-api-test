#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import json

import pytest

from common.config_util import config_util
from common.assert_util import AssertUtil
from common.callback_server import CallbackServer
from common.client_event_server import ClientEventServer
from common.excel_reader import CASE_ID, CASE_TITLE, EXTRACT_RULES, ExcelReader, RUN_ENABLED
from common.request_util import RequestUtil

EXCEL_PATH = "data/test_data_v2.xlsx"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when != 'call':
        return
    case = item.funcargs.get('test_case', {}).get('case_data', {})
    client = item.funcargs.get('request_util')
    if client is not None and str(case.get(CASE_ID, '')).startswith('MC'):
        if not hasattr(client, 'control_case_results'):
            client.control_case_results = {}
        client.control_case_results[case[CASE_ID]] = report.outcome


def pytest_configure(config):
    if os.environ.get("CES440_SUITE") == "1":
        if getattr(config.option, "numprocesses", None):
            raise pytest.UsageError("ces440 requires serial execution; remove -n / PYTEST_XDIST_AUTO_NUM_WORKERS")
        if hasattr(config.option, "reruns"):
            config.option.reruns = 0


def _build_case_display_id(sheet_name, case):
    case_id = str(case.get(CASE_ID, "unknown")).strip()
    case_title = str(case.get(CASE_TITLE, "")).strip()
    return f"{sheet_name}::{case_id}::{case_title}" if case_title else f"{sheet_name}::{case_id}"


def pytest_generate_tests(metafunc):
    if "test_case" not in metafunc.fixturenames:
        return

    sheet_name = os.environ.get("CES_TEST_SHEET")
    exclude_sheets = {
        name.strip()
        for name in os.environ.get("CES_EXCLUDE_SHEET", "").split(",")
        if name.strip()
    }
    excel_reader = ExcelReader(EXCEL_PATH)
    try:
        all_cases = excel_reader.get_test_cases(sheet_name=sheet_name, run_flag=RUN_ENABLED)
    finally:
        excel_reader.close()

    if exclude_sheets:
        all_cases = {name: cases for name, cases in all_cases.items() if name not in exclude_sheets}

    test_cases = []
    test_case_ids = []
    for sheet_name, cases in all_cases.items():
        for case in cases:
            test_cases.append({"sheet_name": sheet_name, "case_data": case})
            test_case_ids.append(_build_case_display_id(sheet_name, case))

    from common.case_version import execution_version, select_version_cases, selection_summary, order_runtime_cases
    raw_version, family = execution_version(config_util)
    test_cases, excluded = select_version_cases(test_cases, raw_version)
    from common.execution_gates import filter_gates
    test_cases, gated = filter_gates(test_cases,config_util)
    excluded.extend(gated)
    if os.environ.get('CES_CASE_IDS'):
        selected_ids=set(json.loads(os.environ['CES_CASE_IDS']))
        test_cases=[c for c in test_cases if c['case_data'][CASE_ID] in selected_ids]
    summary = selection_summary(test_cases, excluded)
    print(f"执行版本: {raw_version}（{family}）；兼容用例: {summary['selected']}；"
          f"排除高版本用例: {summary['excluded_by_version']}；单流格式转换: {summary['adapted_single_stream']}")
    test_case_ids = [_build_case_display_id(c['sheet_name'], c['case_data']) for c in test_cases]

    if os.environ.get("CES440_SUITE") == "1":
        if family not in ('4.40.0','4.40.1'):
            raise pytest.UsageError('ces440/s29套件仅适用于4.40；低版本请使用all/regression/control套件')
        from common.ces440 import manifest, ordered_cases, selected_specs
        available = {c["case_data"][CASE_ID]: c for c in test_cases}
        specs = manifest()["cases"]
        prefixes = [value.strip() for value in os.environ.get("CES440_CASE_PREFIXES", "").split(",") if value.strip()]
        if prefixes:
            specs = selected_specs(specs, prefixes, os.environ.get('CES440_CASE_ORDER', '').split(','))
        specs={cid:s for cid,s in specs.items() if cid in available}
        test_cases = ordered_cases(available, specs)
        test_case_ids = [_build_case_display_id(c["sheet_name"], c["case_data"]) for c in test_cases]
    else:
        test_cases = order_runtime_cases(test_cases)
        test_case_ids = [_build_case_display_id(c['sheet_name'], c['case_data']) for c in test_cases]

    metafunc.parametrize("test_case", test_cases, ids=test_case_ids, indirect=True)


@pytest.fixture(scope="session")
def request_util():
    return RequestUtil()


@pytest.fixture(scope="session")
def assert_util():
    return AssertUtil()


@pytest.fixture(scope="session", autouse=True)
def callback_server():
    server = CallbackServer(port=config_util.getint("control", "callback_port", 10000))
    server.start()
    yield server
    server.stop()


@pytest.fixture(scope="session", autouse=True)
def client_event_server():
    if not config_util.getboolean("client_event", "enabled", True):
        yield None
        return

    server = ClientEventServer(
        host=config_util.get("client_event", "host", "0.0.0.0"),
        port=config_util.getint("client_event", "port", 10001),
    )
    server.start()
    yield server
    server.stop()


@pytest.fixture(autouse=True)
def reset_case_runtime(request_util):
    request_util.clear_case_cache()
    yield
    request_util.clear_case_cache()


@pytest.fixture(scope="session")
def ces440_runtime(request_util):
    from common.ces440 import Runtime
    runtime = Runtime(request_util, config_util)
    yield runtime
    runtime.restore_root()


@pytest.fixture
def test_case(request):
    import copy
    case = copy.deepcopy(request.param)
    if os.environ.get('CES_RECORD_LIST_BLOCKED'):
        import allure
        allure.dynamic.feature(case['sheet_name'])
        allure.dynamic.story(case['case_data'][CASE_TITLE])
        allure.dynamic.title(case['sheet_name'] + '-' + case['case_data'][CASE_TITLE])
        allure.dynamic.parameter('执行版本', '4.40')
        allure.dynamic.parameter('功能最低版本', '4.40')
        allure.attach(os.environ['CES_RECORD_LIST_BLOCKED'], '接口前置环境阻塞', allure.attachment_type.TEXT)
        pytest.skip(os.environ['CES_RECORD_LIST_BLOCKED'])
    cid = case["case_data"][CASE_ID]
    if os.environ.get("CES440_SUITE") == "1" or case.get('version_runtime'):
        runtime = request.getfixturevalue("ces440_runtime")
        if case.get('version_runtime'):
            spec = copy.deepcopy(runtime.specs[cid])
            spec['depends'] = case['version_info'].get('runtime_depends', spec.get('depends', []))
            # Reused producers also publish the original Excel outputs required
            # by later legacy cases in a full regression run.
            spec['extra_extract'] = {**spec.get('extra_extract', {}), **case['case_data'].get(EXTRACT_RULES, {})}
            runtime.specs[cid] = spec
        if case.get('version_info', {}).get('protocol_profile'):
            runtime.specs[cid] = {**runtime.specs[cid], 'protocol_profile': case['version_info']['protocol_profile']}
        for key, value in runtime.client.extract_dict.items():
            runtime.values.setdefault(key, value)
        case["ces440_runtime"] = runtime
    return case
