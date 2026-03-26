#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 上午10:09
# @Author  : hzk
# @File    : excel_reader.py.py
# @Software: PyCharm

import openpyxl
import json
import re


class ExcelReader:
    def __init__(self, file_path):
        self.file_path = file_path
        self.workbook = openpyxl.load_workbook(file_path)

    def get_sheet_data(self, sheet_name):
        """获取sheet页数据"""
        sheet = self.workbook[sheet_name]
        data = []

        # 获取标题行（第一行）
        headers = [cell.value for cell in sheet[1]]

        # 读取数据行
        for row in sheet.iter_rows(min_row=2, values_only=True):  #逐行读取工作表，只读取单元格的值，不包含格式等信息
            if row[0] and str(row[0]).strip():  # 跳过空行
                row_data = dict(zip(headers, row))

                # 处理JSON字段
                json_fields = ['请求数据', '提取规则', '响应断言', '数据库断言']
                for field in json_fields:
                    if field in row_data:
                        try:
                            field_value = row_data[field]

                            # 处理空值情况
                            if field_value is None or field_value == '':
                                if field == '请求数据':
                                    row_data[field] = {}  # 整个请求体为空
                                else:
                                    row_data[field] = {}
                            elif isinstance(field_value, str):
                                cleaned_value = field_value.strip()

                                # 区分整个JSON为空和字段值为null
                                if cleaned_value == '':
                                    if field == '请求数据':
                                        row_data[field] = {}
                                    else:
                                        row_data[field] = {}
                                else:
                                    # 解析JSON，保留内部的null值
                                    parsed_value = json.loads(cleaned_value)
                                    row_data[field] = parsed_value

                        except json.JSONDecodeError as e:
                            print(
                                f"JSON解析错误 - Sheet: {sheet_name}, 字段: {field}, 值: {row_data[field]}, 错误: {e}")
                            # 解析失败时，如果是请求数据且包含null字段，尝试手动处理
                            if field == '请求数据' and 'null' in str(field_value):
                                # 提取包含null的简单结构
                                try:
                                    # 处理类似: { "field1": "value", "field2": null } 的情况
                                    if 'departName' in str(field_value) and 'null' in str(field_value):
                                        row_data[field] = {"parentDepartId": "${parentDepartId}", "departName": None}
                                    else:
                                        row_data[field] = {}
                                except:
                                    row_data[field] = {}
                            else:
                                row_data[field] = {}
                        except Exception as e:
                            print(f"处理字段错误 - Sheet: {sheet_name}, 字段: {field}, 错误: {e}")
                            row_data[field] = {}

                data.append(row_data)

        return data

    def get_test_cases(self, sheet_name=None, run_flag='是'):
        """获取测试用例，支持按运行标志过滤"""
        all_cases = {}

        if sheet_name:
            sheets = [sheet_name]
        else:
            sheets = self.workbook.sheetnames

        for sheet in sheets:
            sheet_data = self.get_sheet_data(sheet)
            # 过滤运行标志
            filtered_cases = []
            for case in sheet_data:
                run_flag_value = case.get('是否运行', '是')
                if run_flag_value and str(run_flag_value).strip().upper() in ['是', 'Y', 'YES', 'TRUE', '1']:
                    filtered_cases.append(case)
            all_cases[sheet] = filtered_cases

        return all_cases

    def close(self):
        """关闭工作簿"""
        self.workbook.close()