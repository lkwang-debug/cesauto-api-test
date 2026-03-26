#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 上午10:08
# @Author  : hzk
# @File    : run_tests.py.py
# @Software: PyCharm
import subprocess

import pytest
import os
import shutil


def run_tests():
    """运行测试"""
    # 清理之前的报告
    if os.path.exists('reports'):
        shutil.rmtree('reports')
    if os.path.exists('allure-results'):
        shutil.rmtree('allure-results')

    # 运行测试
    pytest.main([
        '-v',
        'testcases/test_all_api.py',
        '--alluredir=allure-results',
        '--clean-alluredir'
    ])

    # 生成Allure报告
    os.system('allure generate allure-results -o reports --clean')


    # 打开报告
    os.system('allure open reports')

if __name__ == '__main__':
    run_tests()