import json
import re
import jsonpath
import allure
from common.db_util import DBUtil
from common.readlog import logs


class AssertUtil:
    def __init__(self):
        self.db_util = DBUtil()  # 去掉参数

    def assert_condition(self, actual_value, expect_value, assert_type="equals", field_name=""):
        """根据断言类型进行断言"""
        assert_type = assert_type.lower()
        field_info = f"字段[{field_name}] " if field_name else ""

        # 处理 contains: 前缀
        if assert_type == "contains" and isinstance(expect_value, str) and expect_value.startswith("contains:"):
            expect_value = expect_value[9:]  # 去掉 "contains:" 前缀

        try:
            if assert_type == "equals":
                assert actual_value == expect_value, f"{field_info}断言失败: 期望 {expect_value}, 实际 {actual_value}"
                logs.info(f"{field_info}相等断言成功: 期望 {expect_value}, 实际 {actual_value}")

            elif assert_type == "not_equals":
                assert actual_value != expect_value, f"{field_info}断言失败: 期望不等于 {expect_value}, 实际 {actual_value}"
                logs.info(f"{field_info}不相等断言成功: 期望不等于 {expect_value}, 实际 {actual_value}")

            elif assert_type == "contains":
                assert str(expect_value) in str(
                    actual_value), f"{field_info}断言失败: 期望包含 {expect_value}, 实际 {actual_value}"
                logs.info(f"{field_info}包含断言成功: 期望包含 {expect_value}, 实际 {actual_value}")

            elif assert_type == "not_contains":
                assert str(expect_value) not in str(
                    actual_value), f"{field_info}断言失败: 期望不包含 {expect_value}, 实际 {actual_value}"
                logs.info(f"{field_info}不包含断言成功: 期望不包含 {expect_value}, 实际 {actual_value}")

            elif assert_type == "length_equals":
                actual_length = len(str(actual_value)) if not isinstance(actual_value, (list, dict)) else len(
                    actual_value)
                assert actual_length == int(
                    expect_value), f"{field_info}长度断言失败: 期望长度 {expect_value}, 实际长度 {actual_length}"
                logs.info(f"{field_info}长度断言成功: 期望长度 {expect_value}, 实际长度 {actual_length}")

            elif assert_type == "regex_match":
                assert re.match(expect_value,
                                str(actual_value)), f"{field_info}正则断言失败: 期望模式 {expect_value}, 实际值 {actual_value}"
                logs.info(f"{field_info}正则断言成功: 期望模式 {expect_value}, 实际值 {actual_value}")

            elif assert_type == "not_null":
                assert actual_value is not None, f"{field_info}非空断言失败: 期望非空, 实际为 None"
                logs.info(f"{field_info}非空断言成功")

            elif assert_type == "is_null":
                assert actual_value is None, f"{field_info}为空断言失败: 期望为空, 实际为 {actual_value}"
                logs.info(f"{field_info}为空断言成功")

            else:
                raise ValueError(f"不支持的断言类型: {assert_type}")

        except AssertionError as e:
            logs.error(f"断言失败: {str(e)}")
            allure.attach(f"断言失败\n{str(e)}", "断言失败", allure.attachment_type.TEXT)
            raise

    def assert_response_simple(self, response_data, assert_rules):
        """简化响应断言 - 支持简单的字段路径断言"""
        if not assert_rules:
            logs.info("无响应断言规则，跳过断言")
            return

        logs.info(f"开始执行响应断言，共 {len(assert_rules)} 条断言规则")

        for field_path, expect_value in assert_rules.items():
            # 自动推断断言类型
            assert_type = self._infer_assert_type(expect_value)

            # 提取实际值
            if field_path.startswith("$."):
                # 使用JSONPath
                actual_value = self.extract_value_by_jsonpath(response_data, field_path)
            else:
                # 使用点分隔路径
                actual_value = self.extract_value_by_dot_path(response_data, field_path)

            # 处理特殊断言值
            if expect_value == "not_null":
                assert actual_value is not None, f"字段[{field_path}] 断言失败: 期望非空, 实际为 None"
                logs.info(f"字段[{field_path}] 非空断言成功")
                continue
            elif isinstance(expect_value, str) and expect_value.startswith(">"):
                # 大于断言
                try:
                    min_value = int(expect_value[1:])
                    assert int(
                        actual_value) > min_value, f"字段[{field_path}] 断言失败: 期望大于 {min_value}, 实际 {actual_value}"
                    logs.info(f"字段[{field_path}] 大于断言成功: 实际值 {actual_value} > {min_value}")
                    continue
                except (ValueError, TypeError):
                    pass

            # 进行断言
            self.assert_condition(actual_value, expect_value, assert_type, field_path)

        logs.info("所有响应断言执行完成")

    def _infer_assert_type(self, expect_value):
        """根据期望值推断断言类型"""
        if expect_value is None:
            return "is_null"
        elif expect_value == "not_null":
            return "not_null"
        elif isinstance(expect_value, str) and expect_value.startswith("regex:"):
            return "regex_match"
        elif isinstance(expect_value, str) and expect_value.startswith("contains:"):
            return "contains"
        elif isinstance(expect_value, str) and ("{" in expect_value and "}" in expect_value):
            return "contains"
        elif isinstance(expect_value, str) and expect_value.startswith(">"):
            return "greater_than"
        else:
            return "equals"

    def extract_value_by_dot_path(self, data, dot_path):
        """使用点分隔路径提取值"""
        try:
            keys = dot_path.split('.')
            current = data
            for key in keys:
                if isinstance(current, dict) and key in current:
                    current = current[key]
                else:
                    logs.warning(f"路径 '{dot_path}' 在键 '{key}' 处未找到数据")
                    return None
            return current
        except Exception as e:
            logs.error(f"点路径提取失败: {dot_path}, 错误: {str(e)}")
            return None

    def extract_value_by_jsonpath(self, data, json_path):
        """使用JSONPath提取值"""
        try:
            result = jsonpath.jsonpath(data, json_path)
            if result:
                return result[0] if len(result) == 1 else result
            else:
                logs.warning(f"JSONPath '{json_path}' 未找到匹配的数据")
                return None
        except Exception as e:
            logs.error(f"JSONPath提取失败: {json_path}, 错误: {str(e)}")
            return None

    def assert_database_simple(self, db_assert_rules):
        """简化数据库断言"""
        if not db_assert_rules:
            logs.info("无数据库断言规则，跳过数据库断言")
            return

        if not self.db_util:
            raise Exception("数据库配置未初始化")

        logs.info(f"开始执行数据库断言，共 {len(db_assert_rules)} 条断言规则")

        sql = db_assert_rules.get('sql')
        expect_value = db_assert_rules.get('expect')
        assert_type = db_assert_rules.get('assert_type', 'equals')

        if sql and expect_value is not None:
            logs.info(f"执行数据库断言 - SQL: {sql}")

            # 执行SQL查询
            actual_value = self.db_util.query_one(sql)
            if actual_value:
                actual_value = actual_value[0] if len(actual_value) == 1 else actual_value

            # 进行断言
            self.assert_condition(actual_value, expect_value, assert_type, "数据库查询结果")

        logs.info("数据库断言执行完成")












# class AssertUtil:
#     def __init__(self):
#         self.db_util = DBUtil()  # 去掉参数
#
#     def assert_condition(self, actual_value, expect_value, assert_type="equals", field_name=""):
#         """根据断言类型进行断言"""
#         assert_type = assert_type.lower()
#         field_info = f"字段[{field_name}] " if field_name else ""
#
#         try:
#             if assert_type == "equals":
#                 assert actual_value == expect_value, f"{field_info}断言失败: 期望 {expect_value}, 实际 {actual_value}"
#                 logs.info(f"{field_info}相等断言成功: 期望 {expect_value}, 实际 {actual_value}")
#
#             elif assert_type == "not_equals":
#                 assert actual_value != expect_value, f"{field_info}断言失败: 期望不等于 {expect_value}, 实际 {actual_value}"
#                 logs.info(f"{field_info}不相等断言成功: 期望不等于 {expect_value}, 实际 {actual_value}")
#
#             elif assert_type == "contains":
#                 assert str(expect_value) in str(
#                     actual_value), f"{field_info}断言失败: 期望包含 {expect_value}, 实际 {actual_value}"
#                 logs.info(f"{field_info}包含断言成功: 期望包含 {expect_value}, 实际 {actual_value}")
#
#             elif assert_type == "not_contains":
#                 assert str(expect_value) not in str(
#                     actual_value), f"{field_info}断言失败: 期望不包含 {expect_value}, 实际 {actual_value}"
#                 logs.info(f"{field_info}不包含断言成功: 期望不包含 {expect_value}, 实际 {actual_value}")
#
#             elif assert_type == "length_equals":
#                 actual_length = len(str(actual_value)) if not isinstance(actual_value, (list, dict)) else len(
#                     actual_value)
#                 assert actual_length == int(
#                     expect_value), f"{field_info}长度断言失败: 期望长度 {expect_value}, 实际长度 {actual_length}"
#                 logs.info(f"{field_info}长度断言成功: 期望长度 {expect_value}, 实际长度 {actual_length}")
#
#             elif assert_type == "regex_match":
#                 assert re.match(expect_value,
#                                 str(actual_value)), f"{field_info}正则断言失败: 期望模式 {expect_value}, 实际值 {actual_value}"
#                 logs.info(f"{field_info}正则断言成功: 期望模式 {expect_value}, 实际值 {actual_value}")
#
#             elif assert_type == "not_null":
#                 assert actual_value is not None, f"{field_info}非空断言失败: 期望非空, 实际为 None"
#                 logs.info(f"{field_info}非空断言成功")
#
#             elif assert_type == "is_null":
#                 assert actual_value is None, f"{field_info}为空断言失败: 期望为空, 实际为 {actual_value}"
#                 logs.info(f"{field_info}为空断言成功")
#
#             else:
#                 raise ValueError(f"不支持的断言类型: {assert_type}")
#
#         except AssertionError as e:
#             logs.error(f"断言失败: {str(e)}")
#             allure.attach(f"断言失败\n{str(e)}", "断言失败", allure.attachment_type.TEXT)
#             raise
#
#     def assert_response_simple(self, response_data, assert_rules):
#         """简化响应断言 - 支持简单的字段路径断言"""
#         if not assert_rules:
#             logs.info("无响应断言规则，跳过断言")
#             return
#
#         logs.info(f"开始执行响应断言，共 {len(assert_rules)} 条断言规则")
#
#         for field_path, expect_value in assert_rules.items():
#             # 自动推断断言类型
#             assert_type = self._infer_assert_type(expect_value)
#
#             # 提取实际值
#             if field_path.startswith("$."):
#                 # 使用JSONPath
#                 actual_value = self.extract_value_by_jsonpath(response_data, field_path)
#             else:
#                 # 使用点分隔路径
#                 actual_value = self.extract_value_by_dot_path(response_data, field_path)
#
#             # 处理特殊断言值
#             if expect_value == "not_null":
#                 assert actual_value is not None, f"字段[{field_path}] 断言失败: 期望非空, 实际为 None"
#                 logs.info(f"字段[{field_path}] 非空断言成功")
#                 continue
#             elif isinstance(expect_value, str) and expect_value.startswith(">"):
#                 # 大于断言
#                 try:
#                     min_value = int(expect_value[1:])
#                     assert int(
#                         actual_value) > min_value, f"字段[{field_path}] 断言失败: 期望大于 {min_value}, 实际 {actual_value}"
#                     logs.info(f"字段[{field_path}] 大于断言成功: 实际值 {actual_value} > {min_value}")
#                     continue
#                 except (ValueError, TypeError):
#                     pass
#
#             # 进行断言
#             self.assert_condition(actual_value, expect_value, assert_type, field_path)
#
#         logs.info("所有响应断言执行完成")
#
#     def _infer_assert_type(self, expect_value):
#         """根据期望值推断断言类型"""
#         if expect_value is None:
#             return "is_null"
#         elif expect_value == "not_null":
#             return "not_null"
#         elif isinstance(expect_value, str) and expect_value.startswith("regex:"):
#             return "regex_match"
#         elif isinstance(expect_value, str) and ("{" in expect_value and "}" in expect_value):
#             return "contains"
#         elif isinstance(expect_value, str) and expect_value.startswith(">"):
#             return "greater_than"
#         else:
#             return "equals"
#
#     def extract_value_by_dot_path(self, data, dot_path):
#         """使用点分隔路径提取值"""
#         try:
#             keys = dot_path.split('.')
#             current = data
#             for key in keys:
#                 if isinstance(current, dict) and key in current:
#                     current = current[key]
#                 else:
#                     logs.warning(f"路径 '{dot_path}' 在键 '{key}' 处未找到数据")
#                     return None
#             return current
#         except Exception as e:
#             logs.error(f"点路径提取失败: {dot_path}, 错误: {str(e)}")
#             return None
#
#     def extract_value_by_jsonpath(self, data, json_path):
#         """使用JSONPath提取值"""
#         try:
#             result = jsonpath.jsonpath(data, json_path)
#             if result:
#                 return result[0] if len(result) == 1 else result
#             else:
#                 logs.warning(f"JSONPath '{json_path}' 未找到匹配的数据")
#                 return None
#         except Exception as e:
#             logs.error(f"JSONPath提取失败: {json_path}, 错误: {str(e)}")
#             return None
#
#     def assert_database_simple(self, db_assert_rules):
#         """简化数据库断言"""
#         if not db_assert_rules:
#             logs.info("无数据库断言规则，跳过数据库断言")
#             return
#
#         if not self.db_util:
#             raise Exception("数据库配置未初始化")
#
#         logs.info(f"开始执行数据库断言，共 {len(db_assert_rules)} 条断言规则")
#
#         sql = db_assert_rules.get('sql')
#         expect_value = db_assert_rules.get('expect')
#         assert_type = db_assert_rules.get('assert_type', 'equals')
#
#         if sql and expect_value is not None:
#             logs.info(f"执行数据库断言 - SQL: {sql}")
#
#             # 执行SQL查询
#             actual_value = self.db_util.query_one(sql)
#             if actual_value:
#                 actual_value = actual_value[0] if len(actual_value) == 1 else actual_value
#
#             # 进行断言
#             self.assert_condition(actual_value, expect_value, assert_type, "数据库查询结果")
#
#         logs.info("数据库断言执行完成")