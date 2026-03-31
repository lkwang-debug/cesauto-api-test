#!/usr/bin/env python
# -*- coding: utf-8 -*-

import pytest

from common.assert_util import AssertUtil
from common.excel_reader import CASE_ID, CASE_TITLE, ExcelReader, RUN_ENABLED
from common.request_util import RequestUtil

EXCEL_PATH = "data/test_data_v2.xlsx"


def _build_case_display_id(sheet_name, case):
    case_id = str(case.get(CASE_ID, "unknown")).strip()
    case_title = str(case.get(CASE_TITLE, "")).strip()
    return f"{sheet_name}::{case_id}::{case_title}" if case_title else f"{sheet_name}::{case_id}"


def pytest_generate_tests(metafunc):
    if "test_case" not in metafunc.fixturenames:
        return

    excel_reader = ExcelReader(EXCEL_PATH)
    try:
        all_cases = excel_reader.get_test_cases(run_flag=RUN_ENABLED)
    finally:
        excel_reader.close()

    test_cases = []
    test_case_ids = []
    for sheet_name, cases in all_cases.items():
        for case in cases:
            test_cases.append({"sheet_name": sheet_name, "case_data": case})
            test_case_ids.append(_build_case_display_id(sheet_name, case))

    metafunc.parametrize("test_case", test_cases, ids=test_case_ids, indirect=True)


@pytest.fixture(scope="session")
def request_util():
    return RequestUtil()


@pytest.fixture(scope="session")
def assert_util():
    return AssertUtil()


@pytest.fixture(autouse=True)
def reset_case_runtime(request_util):
    request_util.clear_case_cache()
    yield
    request_util.clear_case_cache()


@pytest.fixture
def test_case(request):
    return request.param
