#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 上午10:09
# @Author  : hzk
# @File    : conftest.py.py
# @Software: PyCharm

import pytest
import allure
from common.request_util import RequestUtil
from common.assert_util import AssertUtil
from common.excel_reader import ExcelReader


def pytest_generate_tests(metafunc):
    """动态生成测试用例"""
    if "test_case" in metafunc.fixturenames:
        # 获取所有测试用例
        excel_reader = ExcelReader('data/test_data.xlsx')
        all_cases = excel_reader.get_test_cases(run_flag='是')
        excel_reader.close()

        # 为每个模块生成测试用例
        test_cases = []
        for sheet_name, cases in all_cases.items():
            for case in cases:
                test_cases.append({
                    'sheet_name': sheet_name,
                    'case_data': case
                })

        # 参数化测试用例
        metafunc.parametrize("test_case", test_cases, indirect=True)


@pytest.fixture(scope="session")
def request_util():
    return RequestUtil()


@pytest.fixture(scope="session")
def assert_util():
    return AssertUtil()  # 去掉参数


@pytest.fixture
def test_case(request):
    """测试用例数据"""
    return request.param


