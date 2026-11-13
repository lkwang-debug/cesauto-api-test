"""Only the explicit desktop-recording entry point enables these scenarios."""
import json
import os
from pathlib import Path

import allure
import pytest

from common.config_util import ConfigUtil
from common.desktop_recording.api import RecordingApi, DesktopApiClient
from common.desktop_recording.config import EnvironmentBlocked, Settings
from common.desktop_recording.scenario import RecordingScenarioRunner
from common.desktop_recording.windows import WindowsDesktop

pytestmark = pytest.mark.skipif(os.environ.get('CES_DESKTOP_RUN') != '1', reason='仅通过desktop-recording专用入口执行')
MODES = json.loads(os.environ.get('CES_DESKTOP_MODES', '["full","user-merge","user-split"]'))


@pytest.fixture(scope='session')
def desktop_components():
    config = ConfigUtil()
    settings = Settings.load(config)
    # Read the locator JSON lazily in the driver-ready stage after validating
    # enabled/files; disabled runs need neither pywinauto nor a client session.
    profile = settings.load_profile()
    driver = WindowsDesktop(settings, profile)
    api = RecordingApi(DesktopApiClient(config))
    output = Path(os.environ['CES_DESKTOP_OUTPUT'])
    return settings, driver, RecordingScenarioRunner(settings, api, driver, output)


@pytest.mark.parametrize('mode', MODES)
def test_recording(mode, desktop_components):
    settings, driver, runner = desktop_components
    allure.dynamic.feature('PC客户端录制')
    allure.dynamic.story(mode)
    allure.dynamic.title('单用户A录制：' + mode)
    allure.dynamic.parameter('执行版本', os.environ['CES_DESKTOP_VERSION'])
    allure.dynamic.parameter('人工验收', '待验收')
    preparation = os.environ.get('CES_DESKTOP_PREPARE_ONLY') == '1'
    if preparation:
        allure.dynamic.title('六步API前置配置（不入会、不录制）：' + mode)
    if mode == 'inspect':
        # Diagnostic mode does not create a room, change authorization or join.
        if not settings.client_exe.is_file():
            pytest.fail('ENVIRONMENT: 客户端路径不存在')
        try:
            info = driver.inspect()
            text = json.dumps(info, ensure_ascii=False, indent=2)
            Path(os.environ['CES_DESKTOP_OUTPUT'], 'client-controls.json').write_text(text, encoding='utf-8')
            allure.attach(text, '客户端控件树', allure.attachment_type.JSON)
        except EnvironmentBlocked as exc:
            pytest.fail('ENVIRONMENT: ' + str(exc))
    else:
        try:
            runner.run(mode, prepare_only=preparation)
        except EnvironmentBlocked as exc:
            pytest.fail('ENVIRONMENT: ' + str(exc))
