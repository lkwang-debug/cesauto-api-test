#!/usr/bin/env python
# -*- coding: utf-8 -*-

import argparse
import os
import shutil
import socket
import subprocess
import sys
from urllib.parse import urlparse

import pytest

from common.config_util import config_util


def cleanup_reports():
    for path in ("reports", "allure-results"):
        if os.path.exists(path):
            shutil.rmtree(path)


def check_api_connectivity(timeout=3):
    base_url = config_util.get("api", "base_url", "")
    parsed = urlparse(base_url)

    if not parsed.scheme or not parsed.hostname or not parsed.port:
        return False, f"invalid api.base_url: {base_url}"

    try:
        with socket.create_connection((parsed.hostname, parsed.port), timeout=timeout):
            return True, f"API reachable: {parsed.hostname}:{parsed.port}"
    except OSError as exc:
        return False, (
            f"cannot connect to API endpoint {parsed.hostname}:{parsed.port} "
            f"from current environment: {exc}"
        )


def find_allure_command():
    for candidate in ("allure", "allure.bat", "allure.cmd", "allure.exe"):
        resolved = shutil.which(candidate)
        if resolved:
            suffix = os.path.splitext(resolved)[1].lower()
            if suffix in {".bat", ".cmd"}:
                return [os.environ.get("COMSPEC", "cmd.exe"), "/c", resolved]
            return [resolved]
    return None


def generate_allure_report():
    if not os.path.exists("allure-results"):
        return
    allure_command = find_allure_command()
    if not allure_command:
        print("warning: allure command not found, skip report generation.")
        return
    try:
        subprocess.run(allure_command + ["generate", "allure-results", "-o", "reports", "--clean"], check=False)
    except FileNotFoundError:
        print("warning: allure command is not executable, skip report generation.")


def open_allure_report():
    if not os.path.exists("reports"):
        return
    allure_command = find_allure_command()
    if not allure_command:
        print("warning: allure command not found, skip opening report.")
        return
    try:
        popen_kwargs = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE
        subprocess.Popen(allure_command + ["open", "reports"], **popen_kwargs)
    except FileNotFoundError:
        print("warning: allure command is not executable, skip opening report.")


def run_tests(open_report=True, skip_preflight=False):
    """Run API tests and optionally open the Allure report."""
    os.environ["PYTHONUTF8"] = "1"
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    cleanup_reports()

    if not skip_preflight:
        reachable, message = check_api_connectivity()
        print(message)
        if not reachable:
            print("abort test run: API is unreachable, so continuing would only produce cascading failures.")
            return 2

    exit_code = pytest.main([
        "-v",
        "testcases/test_all_api.py",
        "--alluredir=allure-results",
        "--clean-alluredir",
    ])

    generate_allure_report()

    if open_report:
        open_allure_report()

    return exit_code


def parse_args():
    parser = argparse.ArgumentParser(description="Run CES API tests.")
    parser.add_argument(
        "--no-open-report",
        action="store_true",
        help="Do not open the Allure report after generation.",
    )
    parser.add_argument(
        "--skip-preflight",
        action="store_true",
        help="Skip the API connectivity preflight check.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_args()
    sys.exit(run_tests(open_report=not arguments.no_open_report, skip_preflight=arguments.skip_preflight))
