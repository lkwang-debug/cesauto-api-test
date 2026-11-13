#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Single entry point for CES API tests.

  python run_tests.py                  # 全部用例：组织管理/会议室/录制/用户/水印/会控
  python run_tests.py --suite control  # 仅会控接口（带会控专属预检）
  python run_tests.py --control        # 同上，简写

All shared logic lives in common/runner_util.py.
"""

import argparse
import json
import os
import sys
from pathlib import Path

import pytest

from common import runner_util
from common.case_version import execution_version, select_version_cases, selection_summary, order_runtime_cases
from common.config_util import config_util, deployment_evidence_path
from common.excel_reader import ExcelReader, CASE_ID
from common.api_versions import is_440, normalize
from common.execution_gates import filter_gates

CONTROL_SHEET = "会控接口"

SUITES = {
    'api-online': {'sheet':'会议室管理','results_dir':'reports/api-online-allure-results',
        'report_dir':'reports/api-online-allure-report','preflight':'light','desc':'A/B提前入会一次，默认执行12条在线场景；自动请出A，B留会'},
    'api-coverage': {'sheet':None,'results_dir':'reports/api-coverage-allure-results',
        'report_dir':'reports/api-coverage-allure-report','preflight':'light','desc':'9个历史接口独立场景，支持四档协议'},
    'ces440-changes': {'sheet':None,'results_dir':'reports/ces440-changes-allure-results',
        'report_dir':'reports/ces440-changes-allure-report','preflight':'light','desc':'历史接口及4.40/4.40.1变更独立验证'},
    "md5-departments": {
        "sheet": None,
        "case_prefixes": ['R05_047', 'R05_048', 'R05_049'] + ['dept_440_' + f'{n:03d}' for n in
                          (1, 2, 3, 6, 7, 8, 9, 10, 14, 19, 15, 20, 21, 26, 36, 37, 71, 72, 73, 74, 75, 76, 77, 70, 78, 79)],
        "ordered": True,
        "results_dir": os.path.join("reports", "md5-departments-allure-results"),
        "report_dir": os.path.join("reports", "md5-departments-allure-report"),
        "preflight": "light",
        "desc": "4.40录制MD5、创建部门返回ID、根及非根部门更新（含恢复）",
    },
    "record-list": {
        "sheet": "录制管理",
        "case_prefixes": ['R05_002', 'R05_003', 'R05_004', 'R05_005', 'R05_008', 'R05_011',
                          'R05_013', 'R05_014', 'R05_041', 'R05_042', 'R05_043', 'R05_044', 'R05_045', 'R05_046',
                          'R05_047', 'R05_048', 'R05_049'],
        "results_dir": os.path.join("reports", "record-list-allure-results"),
        "report_dir": os.path.join("reports", "record-list-allure-report"),
        "preflight": "light",
        "desc": "4.40录制列表新字段、配置样本及媒体地址只读验证（不创建或删除录制）",
    },
    "s29": {
        "sheet": None,
        "case_prefixes": ["S29_"],
        "results_dir": os.path.join("reports", "ces440-s29-allure-results"),
        "report_dir": os.path.join("reports", "ces440-s29-allure-report"),
        "preflight": "light",
        "desc": "authUserBatch S29 core cases and dependencies",
    },
    "ces440": {
        "sheet": None,
        "results_dir": os.path.join("reports", "ces440-allure-results"),
        "report_dir": os.path.join("reports", "ces440-allure-report"),
        "preflight": "light",
        "desc": "CES 4.40.0 isolated cases, dependencies and control checks",
    },
    "all": {
        "sheet": None,  # None = 不设 CES_TEST_SHEET，conftest 读取全部 sheet
        "results_dir": "allure-results",
        "report_dir": os.path.join("reports", "all-allure-report"),
        "preflight": "light",
        "desc": "组织管理/会议室/录制/用户/水印/会控 全部用例",
    },
    "regression": {
        "sheet": None,
        "exclude_sheets": [CONTROL_SHEET],  # 全部 sheet 但排除会控
        "results_dir": os.path.join("reports", "regression-allure-results"),
        "report_dir": os.path.join("reports", "regression-allure-report"),
        "preflight": "light",
        "desc": "组织管理/会议室/录制/用户/水印（不含会控）",
    },
    "control": {
        "sheet": CONTROL_SHEET,
        "results_dir": os.path.join("reports", "control-allure-results"),
        "report_dir": os.path.join("reports", "control-allure-report"),
        "preflight": "full",
        "desc": "仅会控接口用例",
    },
}


def _run_preflight(level):
    reachable, message = runner_util.check_api_connectivity()
    print(message)
    if not reachable:
        print("abort test run: API is unreachable.")
        return False

    if level == "full":
        ready, message = runner_util.check_control_room_ready()
        print(message)
        if not ready:
            print("abort test run: control preflight failed; see HTTP/response details above.")
            return False

        users_ready, message = runner_util.check_control_users_ready()
        print(message)
        if not users_ready:
            print("abort test run: required control users are not online.")
            return False

        h323_ready, message = runner_util.check_h323_ready()
        print(message)
        if not h323_ready:
            print("abort test run: H323 environment is not ready.")
            return False

    return True


def version_plan(suite, raw_version):
    """Resolve the exact compatible suite before any network calls or cleanup."""
    cfg = SUITES[suite]
    reader = ExcelReader('data/test_data_v2.xlsx')
    try:
        data = reader.get_test_cases(sheet_name=cfg['sheet'])
    finally:
        reader.close()
    excluded_sheets = set(cfg.get('exclude_sheets', []))
    available = [{'sheet_name': sheet, 'case_data': case} for sheet, cases in data.items()
                 if sheet not in excluded_sheets for case in cases]
    compatible, excluded = select_version_cases(available, raw_version)
    if suite in ('api-coverage','ces440-changes','api-online'):
        from common.ces440 import manifest
        specs=manifest()['cases']
        if suite=='api-online':
            ids={cid for cid,spec in specs.items() if spec.get('online')}
        elif suite=='api-coverage':
            ids={cid for cid,spec in specs.items() if spec.get('runtime_kind')=='shared'}
        else:
            ids={cid for cid,spec in specs.items() if spec.get('coverage_action')}
            ids.update(f'U10_{n:03d}' for n in range(69,76))
            ids.update(f'R05_{n:03d}' for n in (2,3,4,5,8,11,13,14,32,35,41,42,43,46,47,48,49))
            ids.update(f'dept_440_{n:03d}' for n in (1,2,3,6,7,8,9,10,14,19,69,70,71,72,73,74,75,76,77,78))
            ids.update(cid for cid in specs if cid.startswith('S29_'))
            ids.update(('U09_012','U09_014','U10_031','U10_035','U10_037','U10_038','R04_012','R04_024','R04_025','R04_026','R04_039','R04_040','R04_040_01','R04_040_02','R04_040_04','MC09_007'))
        by_id={i['case_data'][CASE_ID]:i for i in compatible}
        wanted=set()
        def include(cid):
            if cid in wanted or cid not in by_id:return
            wanted.add(cid)
            for dep in by_id[cid]['version_info'].get('runtime_depends', specs.get(cid,{}).get('depends',[])):include(dep)
        for cid in ids:include(cid)
        compatible=[i for i in compatible if i['case_data'][CASE_ID] in wanted]
    compatible, gated = filter_gates(compatible,config_util)
    excluded.extend(gated)
    if suite in ('ces440', 's29', 'record-list', 'md5-departments'):
        from common.ces440 import manifest, ordered_cases, selected_specs
        if not is_440(raw_version):
            raise ValueError('ces440/s29/record-list套件仅适用于4.40；低版本请使用all/regression/control套件')
        specs = manifest()['cases']
        if cfg.get('case_prefixes'):
            specs = selected_specs(specs, cfg['case_prefixes'], cfg['case_prefixes'] if cfg.get('ordered') else None)
        available={item['case_data'][CASE_ID]: item for item in compatible}
        specs={cid:s for cid,s in specs.items() if cid in available}
        compatible = ordered_cases(available, specs)
    else:
        compatible = order_runtime_cases(compatible)
    return compatible, excluded


def run(suite="all", open_report=True, skip_preflight=False, report_port=None,
        collect_only=False, test_version=None, recording_mode='all', desktop_inspect=False, desktop_prepare_only=False):
    runner_util.configure_output()
    if test_version is not None:
        os.environ['CES_TEST_VERSION'] = test_version
    else:
        os.environ.pop('CES_TEST_VERSION', None)
    if suite == 'desktop-recording':
        from common.desktop_recording.suite import run_suite
        return run_suite(config_util, str(test_version or config_util.get('test', 'execute_version', '4.40')),
                         mode=recording_mode, collect_only=collect_only, inspect=desktop_inspect,
                         open_report=open_report, port=report_port, prepare_only=desktop_prepare_only)
    try:
        raw_version, family = execution_version(config_util)
        if suite in ('ces440', 's29', 'record-list', 'md5-departments') and not is_440(family):
            raise ValueError('ces440/s29/record-list套件仅适用于4.40；低版本请使用all/regression/control套件')
        chosen, excluded = version_plan(suite, raw_version)
    except (ValueError, KeyError) as exc:
        print(f'版本配置/用例标识错误，执行已停止: {exc}')
        return 2
    summary = selection_summary(chosen, excluded)
    print(f"执行版本: {raw_version}（{family}）；选中{summary['selected']}条；"
          f"排除高版本{summary['excluded_by_version']}条；开关关闭{summary['excluded_by_gate']}条；"
          f"退役/不适用{summary['excluded_retired_or_inapplicable']}条；单流适配{summary['adapted_single_stream']}条")
    if collect_only:
        for item in chosen:
            case = item['case_data']
            protocol = item['version_info'].get('protocol_profile')
            print(f"[{raw_version} / 功能{item['version_info']['min_version']}] "
                  f"{item['sheet_name']}::{case[CASE_ID]}::{case['用例标题']}" +
                  (f' [协议:{protocol}]' if protocol else ''))
        print('仅预览版本筛选结果：未调用接口、未执行测试、未改写Allure。')
        return 0
    if not chosen:
        print('没有符合执行版本和是否运行标识的用例，执行已停止。')
        return 2
    if suite in ("ces440", "s29", "record-list", "md5-departments"):
        os.environ["CES440_SUITE"] = "1"
    else:
        os.environ.pop("CES440_SUITE", None)
    cfg = SUITES[suite]
    verified = {}
    if suite in ('api-coverage','ces440-changes','api-online'):
        proof=deployment_evidence_path(config_util)
        if not proof.exists():
            print('缺少只读部署版本证据，接口实测已停止。');return 2
        verified=json.loads(proof.read_text(encoding='utf-8'))
        if normalize(verified['server_version']) != family or verified['api_base_url'].rstrip('/') != config_util.get('api','base_url','').rstrip('/'):
            print('部署版本/地址与执行版本不一致，接口实测已停止；请使用已核实小版本。');return 2
    os.environ['CES_CASE_IDS'] = json.dumps([i['case_data'][CASE_ID] for i in chosen])
    case_prefixes = cfg.get("case_prefixes")
    if case_prefixes:
        os.environ["CES440_CASE_PREFIXES"] = ",".join(case_prefixes)
    else:
        os.environ.pop("CES440_CASE_PREFIXES", None)
    if cfg.get('ordered'):
        os.environ['CES440_CASE_ORDER'] = ','.join(case_prefixes)
    else:
        os.environ.pop('CES440_CASE_ORDER', None)
    print(f"== suite: {suite} ({cfg['desc']}) ==")

    environment_block = None
    if not skip_preflight and not _run_preflight(cfg["preflight"]):
        if suite != 'record-list':
            return 2
        environment_block = '环境阻塞：API连接预检失败，录制列表用例未发出接口请求'
        print(environment_block + '；生成独立Allure阻塞记录。')

    runner_util.cleanup_path(cfg["results_dir"])
    runner_util.cleanup_path(cfg["report_dir"])

    if cfg["sheet"]:
        os.environ["CES_TEST_SHEET"] = cfg["sheet"]
    else:
        os.environ.pop("CES_TEST_SHEET", None)

    exclude_sheets = cfg.get("exclude_sheets")
    if exclude_sheets:
        os.environ["CES_EXCLUDE_SHEET"] = ",".join(exclude_sheets)
    else:
        os.environ.pop("CES_EXCLUDE_SHEET", None)

    previous_block = os.environ.get('CES_RECORD_LIST_BLOCKED')
    try:
        if environment_block:
            os.environ['CES_RECORD_LIST_BLOCKED'] = environment_block
        else:
            os.environ.pop('CES_RECORD_LIST_BLOCKED', None)
        exit_code = pytest.main([
            "-v",
            "testcases/test_all_api.py",
            f"--alluredir={cfg['results_dir']}",
            "--clean-alluredir",
        ])
    finally:
        if previous_block is None:
            os.environ.pop('CES_RECORD_LIST_BLOCKED', None)
        else:
            os.environ['CES_RECORD_LIST_BLOCKED'] = previous_block

    results_path = Path(cfg['results_dir'])
    if results_path.exists():
        (results_path / 'environment.properties').write_text(
            f'ExecutionVersion={raw_version}\nVersionFamily={family}\nSuite={suite}\n' +
            (f"VerifiedServerVersion={verified['server_version']}\n" if verified else '') +
            f"DisabledByGate={summary['excluded_by_gate']}\n" +
            ('IPv6=not deployed; cases R05_044/R05_045 disabled\n'
             'TransientStates=3/4 may have no samples; no tasks created\n'
             f'EnvironmentBlocked={bool(environment_block)}\n' if suite == 'record-list' else ''), encoding='utf-8')
        (results_path / 'case-selection.json').write_text(json.dumps({
            'execution_version': raw_version, 'version_family': family, 'suite': suite,
            'verified_deployment':verified,
            'inapplicable_cases':{f'R06_{n:03d}':'缺少定制客户端，用户要求本轮不测试、不配置' for n in range(1,7)} if suite=='ces440-changes' else {},
            'summary': summary, 'selected_case_ids': [item['case_data'][CASE_ID] for item in chosen],
            'protocol_profiles': {item['case_data'][CASE_ID]: item['version_info']['protocol_profile']
                                  for item in chosen if item['version_info'].get('protocol_profile')},
            'excluded': excluded,
            **({'environment_block': environment_block,
                'disabled_cases': {'R05_044': '未部署IPv6，不适用', 'R05_045': '未部署IPv6，不适用'},
                'read_only': True} if suite == 'record-list' else {}),
        }, ensure_ascii=False, indent=2), encoding='utf-8')

    if runner_util.generate_allure_report(cfg["results_dir"], cfg["report_dir"]):
        print(f"Allure report generated: {cfg['report_dir']}")
        if open_report:
            port = runner_util.open_allure_report(cfg["report_dir"], report_port)
            if port:
                print(f"Allure report opening at: http://127.0.0.1:{port}/")

    return exit_code or (2 if environment_block else 0)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run CES API tests (all suites or control only).")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--suite", choices=["all", "regression", "control", "ces440", "s29", "record-list", "md5-departments", "desktop-recording", "api-coverage", "ces440-changes", "api-online"], default="all",
        help="which suite to run: all (default) / regression (不含会控) / control",
    )
    group.add_argument(
        "--control", action="store_const", const="control", dest="suite",
        help="shortcut for --suite control",
    )
    group.add_argument(
        "--regression", action="store_const", const="regression", dest="suite",
        help="shortcut for --suite regression (全部，不含会控)",
    )
    parser.add_argument("--no-open-report", action="store_true", help="do not open the Allure report.")
    parser.add_argument("--skip-preflight", action="store_true", help="skip preflight checks.")
    parser.add_argument("--port", type=int, default=None, help="Allure report port when opening.")
    parser.add_argument('--collect-only', action='store_true', help='仅预览按版本筛选的执行清单，不调用接口、不生成报告')
    parser.add_argument('--test-version', default=None, help='本次覆盖config.ini中的[test] execute_version')
    parser.add_argument('--recording-mode', choices=['all', 'full', 'user-merge', 'user-split'], default='all',
                        help='desktop-recording的录制模式')
    parser.add_argument('--desktop-inspect', action='store_true', help='仅诊断客户端控件，不入会、不写接口')
    parser.add_argument('--desktop-prepare-only', action='store_true', help='只执行六步API前置并保留会议室，不启动客户端')
    args = parser.parse_args(argv)
    if args.suite != 'desktop-recording' and (args.desktop_inspect or args.desktop_prepare_only or args.recording_mode != 'all'):
        parser.error('桌面参数只能与--suite desktop-recording一起使用')
    if args.desktop_inspect and args.desktop_prepare_only:
        parser.error('--desktop-inspect与--desktop-prepare-only不能同时使用')
    return args


def main(argv=None):
    args = parse_args(argv)
    return run(
        suite=args.suite,
        open_report=not args.no_open_report,
        skip_preflight=args.skip_preflight,
        report_port=args.port,
        collect_only=args.collect_only,
        test_version=args.test_version,
        recording_mode=args.recording_mode,
        desktop_inspect=args.desktop_inspect,
        desktop_prepare_only=args.desktop_prepare_only,
    )


if __name__ == "__main__":
    sys.exit(main())
