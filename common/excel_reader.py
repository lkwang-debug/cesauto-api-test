#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json

import openpyxl


CASE_ID = "\u7528\u4f8bID"
CASE_TITLE = "\u7528\u4f8b\u6807\u9898"
REQ_HEADERS = "\u8bf7\u6c42\u5934"
REQ_DATA = "\u8bf7\u6c42\u6570\u636e"
EXTRACT_RULES = "\u63d0\u53d6\u89c4\u5219"
RESP_ASSERT = "\u54cd\u5e94\u65ad\u8a00"
DB_ASSERT = "\u6570\u636e\u5e93\u65ad\u8a00"
RUN_FLAG = "\u662f\u5426\u8fd0\u884c"
RUN_ENABLED = "\u662f"


class ExcelDataError(ValueError):
    pass


class ExcelReader:
    JSON_FIELDS = [REQ_HEADERS, REQ_DATA, EXTRACT_RULES, RESP_ASSERT, DB_ASSERT]
    RUN_FLAG_VALUES = [RUN_ENABLED, "Y", "YES", "TRUE", "1"]

    def __init__(self, file_path):
        self.file_path = file_path
        self.workbook = openpyxl.load_workbook(file_path)

    @staticmethod
    def _parse_json_field(sheet_name, row_no, case_id, field_name, field_value):
        if field_value is None:
            return {}

        if isinstance(field_value, str):
            cleaned_value = field_value.strip()
            if cleaned_value == "":
                return {}
            try:
                return json.loads(cleaned_value)
            except json.JSONDecodeError as exc:
                raise ExcelDataError(
                    f"Sheet[{sheet_name}] row[{row_no}] case[{case_id}] "
                    f"field[{field_name}] invalid JSON: {exc.msg}. value={field_value}"
                ) from exc

        return field_value

    def get_sheet_data(self, sheet_name):
        sheet = self.workbook[sheet_name]
        headers = [cell.value for cell in sheet[1]]
        data = []

        for row_no, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            if not row or not row[0] or not str(row[0]).strip():
                continue

            row_data = dict(zip(headers, row))
            case_id = str(row_data.get(CASE_ID, f"row_{row_no}")).strip()

            for field in self.JSON_FIELDS:
                if field in row_data:
                    row_data[field] = self._parse_json_field(
                        sheet_name=sheet_name,
                        row_no=row_no,
                        case_id=case_id,
                        field_name=field,
                        field_value=row_data[field],
                    )

            data.append(row_data)

        return data

    def get_test_cases(self, sheet_name=None, run_flag=RUN_ENABLED):
        sheets = [sheet_name] if sheet_name else self.workbook.sheetnames
        all_cases = {}

        for sheet in sheets:
            filtered = []
            for case in self.get_sheet_data(sheet):
                run_flag_value = case.get(RUN_FLAG, run_flag)
                if run_flag_value and str(run_flag_value).strip().upper() in self.RUN_FLAG_VALUES:
                    filtered.append(case)
            all_cases[sheet] = filtered

        return all_cases

    def close(self):
        self.workbook.close()
