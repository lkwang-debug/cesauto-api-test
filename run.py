#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Backward-compatible shortcut for the control suite.

Equivalent to: python run_tests.py --suite control
All logic now lives in run_tests.py + common/runner_util.py. Kept so existing
habits / CI invoking `python run.py` keep working.
"""

import sys

from run_tests import main

# legacy run.py flag -> unified run_tests.py flag
_LEGACY = {"--no-open": "--no-open-report"}


if __name__ == "__main__":
    argv = ["--suite", "control"]
    for arg in sys.argv[1:]:
        argv.append(_LEGACY.get(arg, arg))
    sys.exit(main(argv))
