import os

import pytest


def pytest_configure(config):
    if os.environ.get('CES_DESKTOP_RUN') == '1':
        if getattr(config.option, 'numprocesses', None):
            raise pytest.UsageError('desktop-recording必须串行运行，不能使用-n/xdist')
        if hasattr(config.option, 'reruns'):
            config.option.reruns = 0
