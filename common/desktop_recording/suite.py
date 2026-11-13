"""Standalone suite dispatch; default API suites never import GUI dependencies."""
import json
import os
from datetime import datetime
from pathlib import Path
import uuid

import pytest

from common.case_version import version_family
from common import runner_util
from .config import MODES, Settings


def modes_for(value):
    if value == 'all':
        return list(MODES)
    if value not in MODES:
        raise ValueError('未知录制模式: ' + value)
    return [value]


def run_suite(config, version, mode='all', collect_only=False, inspect=False,
              open_report=True, port=None, prepare_only=False):
    selected = ['inspect'] if inspect else modes_for(mode)
    try:
        family = version_family(version) if not inspect else None
        if not inspect and not prepare_only and family not in ('4.40.0','4.40.1'):
            raise ValueError('desktop-recording需要4.40；请使用--test-version 4.40并确认被测环境版本')
    except ValueError as exc:
        print(str(exc))
        return 2
    if collect_only:
        for index, name in enumerate(selected, 1):
            print(f'DR_{index:03d}: {name}（单用户A，人工验收待完成）')
        print('仅预览桌面场景：未启动客户端、未调用接口、未创建报告。')
        return 0
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6]
    base = Path('reports') / ('desktop-recording-' + stamp)
    base.mkdir(parents=True, exist_ok=False)
    result_dir, report_dir = base / 'allure-results', base / 'allure-report'
    keys = ('CES_DESKTOP_RUN', 'CES_DESKTOP_MODES', 'CES_DESKTOP_OUTPUT', 'CES_DESKTOP_VERSION', 'CESAUTO_CONFIG_PATH', 'CES_DESKTOP_PREPARE_ONLY')
    previous = {key: os.environ.get(key) for key in keys}
    try:
        os.environ.update(CES_DESKTOP_RUN='1', CES_DESKTOP_MODES=json.dumps(selected),
                          CES_DESKTOP_OUTPUT=str(base.resolve()), CES_DESKTOP_VERSION=version,
                          CES_DESKTOP_PREPARE_ONLY='1' if prepare_only else '0')
        os.environ['CESAUTO_CONFIG_PATH'] = str(Path(config.config_file).resolve())
        # Explicit path prevents collection of any Excel or API regression cases.
        code = pytest.main(['-q', '-o', 'addopts=', '-o', 'log_cli=false', '--tb=short',
                            'desktop_tests/test_recording.py', f'--alluredir={result_dir}'])
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    result_dir.mkdir(exist_ok=True)
    (result_dir / 'environment.properties').write_text(
        f'ExecutionVersion={version}\nSuite=desktop-recording\n'
        f'ExecutionScope={"api-preparation-only" if prepare_only else "inspect" if inspect else "end-to-end"}\n'
        'ManualAcceptance=待验收\n', encoding='utf-8')
    print('桌面录制报告和人工验收清单目录：' + str(base.resolve()))
    if runner_util.generate_allure_report(str(result_dir), str(report_dir)) and open_report:
        runner_util.open_allure_report(str(report_dir), port)
    return int(code)
