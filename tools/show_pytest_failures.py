#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把 pytest 输出里的 FAILED 行还原成可读的中文用例名。"""
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
text = Path(sys.argv[1]).read_bytes().decode("utf-8", "replace")
ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})")

for line in text.splitlines():
    if line.startswith("FAILED "):
        plain = ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), line)
        plain = plain.replace(
            "testcases/test_all_api.py::TestAllAPI::test_dynamic_cases[", "").rstrip("]")
        print(" -", plain)
    elif re.search(r"\d+ (passed|failed)", line):
        print("\n" + line.strip())
