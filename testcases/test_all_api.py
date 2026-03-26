#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 上午10:09
# @Author  : hzk
# @File    : test_all_api.py.py
# @Software: PyCharm

import pytest
import allure
import json

from common.readlog import logs


class TestAllAPI:
    @allure.feature("CES接口自动化测试")
    def test_dynamic_cases(self, request_util, assert_util, test_case):
        """动态执行所有Excel中配置的测试用例"""
        sheet_name = test_case['sheet_name']
        case_data = test_case['case_data']

        # 设置Allure特性标签
        allure.dynamic.feature(sheet_name)
        allure.dynamic.story(case_data['用例标题'])
        allure.dynamic.title(f"{sheet_name}-{case_data['用例标题']}")

        # 替换变量
        request_data = request_util.replace_data(case_data['请求数据'])
        headers = case_data.get('请求头', {})

        # 处理headers为空的情况
        if headers == {} or headers == "" or headers is None:
            headers = {}

        # 调试信息：打印请求数据详情
        logs.info(f"=== 调试信息: {case_data['用例ID']} ===")
        logs.info(f"原始请求数据: {case_data['请求数据']}")
        logs.info(f"替换后请求数据: {request_data}")
        logs.info(f"请求数据类型: {type(request_data)}")

        # 根据请求方法调用对应的请求函数
        method = case_data['请求方法'].upper()

        with allure.step(f"执行请求: {method} {case_data['接口路径']}"):
            if method == 'GET':
                response = request_util.get(
                    url=case_data['接口路径'],
                    headers=headers,
                    indata=request_data
                )
            elif method == 'GET2':
                response = request_util.get2(
                    url=case_data['接口路径'],
                    headers=headers,
                    indata=request_data
                )
            elif method == 'POST':
                response = request_util.post(
                    url=case_data['接口路径'],
                    headers=headers,
                    indata=request_data
                )
            elif method == 'POST2':
                response = request_util.post2(
                    url=case_data['接口路径'],
                    headers=headers,
                    indata=request_data
                )
            elif method == 'PUT':
                response = request_util.put(
                    url=case_data['接口路径'],
                    headers=headers,
                    indata=request_data
                )
            elif method == 'DELETE':
                response = request_util.delete(
                    url=case_data['接口路径'],
                    headers=headers,
                    indata=request_data
                )
            elif method == 'PATCH':
                response = request_util.patch(
                    url=case_data['接口路径'],
                    headers=headers,
                    indata=request_data
                )
            elif method == 'OPTIONS':
                response = request_util.options(
                    url=case_data['接口路径'],
                    headers=headers,
                    indata=request_data
                )
            else:
                raise ValueError(f"不支持的请求方法: {method}")

        # 提取数据
        if case_data.get('提取规则'):
            request_util.save_extract_data(case_data['提取规则'], response.json())

        # 响应断言 - 简化格式
        if case_data.get('响应断言'):
            response_assertions = case_data['响应断言']
            if isinstance(response_assertions, dict):
                replaced_assertions = {}
                for key, value in response_assertions.items():
                    # 对断言值进行变量替换
                    if isinstance(value, str):
                        replaced_value = request_util.replace_data(value)

                        # === 添加类型转换处理 ===
                        if replaced_value.startswith("int:"):
                            try:
                                replaced_value = int(replaced_value[4:])  # 去掉 "int:" 前缀并转换为int
                            except ValueError:
                                pass  # 转换失败，保持原样
                        elif replaced_value.startswith("float:"):
                            try:
                                replaced_value = float(replaced_value[6:])  # 去掉 "float:" 前缀并转换为float
                            except ValueError:
                                pass
                        elif replaced_value.startswith("bool:"):
                            try:
                                bool_str = replaced_value[5:].lower()
                                replaced_value = bool_str == "true"  # 转换为bool
                            except ValueError:
                                pass
                        # === 类型转换处理结束 ===

                        replaced_assertions[key] = replaced_value
                    else:
                        replaced_assertions[key] = value
                response_assertions = replaced_assertions

            # 调试信息：打印断言数据详情
            logs.info(f"原始响应断言: {case_data['响应断言']}")
            logs.info(f"替换后响应断言: {response_assertions}")

            # 直接执行断言，不进行重试
            assert_util.assert_response_simple(response.json(), response_assertions)

        # 数据库断言 - 简化格式
        if case_data.get('数据库断言'):
            # 替换SQL中的变量
            db_rules = case_data['数据库断言'].copy()
            if 'sql' in db_rules:
                db_rules['sql'] = request_util.replace_data(db_rules['sql'])
            assert_util.assert_database_simple(db_rules)


# import pytest
# import allure
# import json
#
# from common.readlog import logs
#
#
# class TestAllAPI:
#     @allure.feature("CES接口自动化测试")
#     def test_dynamic_cases(self, request_util, assert_util, test_case):
#         """动态执行所有Excel中配置的测试用例"""
#         sheet_name = test_case['sheet_name']
#         case_data = test_case['case_data']
#
#         # 设置Allure特性标签
#         allure.dynamic.feature(sheet_name)
#         allure.dynamic.story(case_data['用例标题'])
#         allure.dynamic.title(f"{sheet_name}-{case_data['用例标题']}")
#
#         # 替换变量
#         request_data = request_util.replace_data(case_data['请求数据'])
#         headers = case_data.get('请求头', {})
#
#         # 处理headers为空的情况
#         if headers == {} or headers == "" or headers is None:
#             headers = {}
#
#         # 调试信息：打印请求数据详情
#         logs.info(f"=== 调试信息: {case_data['用例ID']} ===")
#         logs.info(f"原始请求数据: {case_data['请求数据']}")
#         logs.info(f"替换后请求数据: {request_data}")
#         logs.info(f"请求数据类型: {type(request_data)}")
#         # 根据请求方法调用对应的请求函数
#         method = case_data['请求方法'].upper()
#
#         with allure.step(f"执行请求: {method} {case_data['接口路径']}"):
#             if method == 'GET':
#                 response = request_util.get(
#                     url=case_data['接口路径'],
#                     headers=headers,
#                     indata=request_data
#                 )
#             elif method == 'GET2':
#                 response = request_util.get2(
#                     url=case_data['接口路径'],
#                     headers=headers,
#                     indata=request_data
#                 )
#             elif method == 'POST':
#                 response = request_util.post(
#                     url=case_data['接口路径'],
#                     headers=headers,
#                     indata=request_data
#                 )
#             elif method == 'POST2':
#                 response = request_util.post2(
#                     url=case_data['接口路径'],
#                     headers=headers,
#                     indata=request_data
#                 )
#             elif method == 'PUT':
#                 response = request_util.put(
#                     url=case_data['接口路径'],
#                     headers=headers,
#                     indata=request_data
#                 )
#             elif method == 'DELETE':
#                 response = request_util.delete(
#                     url=case_data['接口路径'],
#                     headers=headers,
#                     indata=request_data
#                 )
#             elif method == 'PATCH':
#                 response = request_util.patch(
#                     url=case_data['接口路径'],
#                     headers=headers,
#                     indata=request_data
#                 )
#             elif method == 'OPTIONS':
#                 response = request_util.options(
#                     url=case_data['接口路径'],
#                     headers=headers,
#                     indata=request_data
#                 )
#             else:
#                 raise ValueError(f"不支持的请求方法: {method}")
#
#         # 提取数据
#         if case_data.get('提取规则'):
#             request_util.save_extract_data(case_data['提取规则'], response.json())
#
#         # 响应断言 - 简化格式
#         if case_data.get('响应断言'):
#             assert_util.assert_response_simple(response.json(), case_data['响应断言'])
#
#         # 数据库断言 - 简化格式
#         if case_data.get('数据库断言'):
#             # 替换SQL中的变量
#             db_rules = case_data['数据库断言'].copy()
#             if 'sql' in db_rules:
#                 db_rules['sql'] = request_util.replace_data(db_rules['sql'])
#             assert_util.assert_database_simple(db_rules)