#!/usr/bin/env python
# -*- coding: utf-8 -*-

import allure

from common.excel_reader import CASE_ID, CASE_TITLE, DB_ASSERT, EXTRACT_RULES, REQ_DATA, REQ_HEADERS, RESP_ASSERT
from common.readlog import logs


REQ_METHOD = "\u8bf7\u6c42\u65b9\u6cd5"
API_PATH = "\u63a5\u53e3\u8def\u5f84"


class TestAllAPI:
    @allure.feature("CES API Test")
    def test_dynamic_cases(self, request_util, assert_util, test_case):
        sheet_name = test_case["sheet_name"]
        case_data = test_case["case_data"]

        allure.dynamic.feature(sheet_name)
        allure.dynamic.story(case_data[CASE_TITLE])
        allure.dynamic.title(f"{sheet_name}-{case_data[CASE_TITLE]}")

        request_data = request_util.replace_data(case_data[REQ_DATA])
        headers = case_data.get(REQ_HEADERS, {}) or {}

        logs.info(f"=== case: {case_data[CASE_ID]} ===")
        logs.info(f"request data origin: {case_data[REQ_DATA]}")
        logs.info(f"request data replaced: {request_data}")

        method = str(case_data[REQ_METHOD]).upper()
        url = case_data[API_PATH]

        with allure.step(f"request: {method} {url}"):
            if method == "GET":
                response = request_util.get(url=url, headers=headers, indata=request_data)
            elif method == "GET2":
                response = request_util.get2(url=url, headers=headers, indata=request_data)
            elif method == "POST":
                response = request_util.post(url=url, headers=headers, indata=request_data)
            elif method == "POST2":
                response = request_util.post2(url=url, headers=headers, indata=request_data)
            elif method == "PUT":
                response = request_util.put(url=url, headers=headers, indata=request_data)
            elif method == "DELETE":
                response = request_util.delete(url=url, headers=headers, indata=request_data)
            elif method == "PATCH":
                response = request_util.patch(url=url, headers=headers, indata=request_data)
            elif method == "OPTIONS":
                response = request_util.options(url=url, headers=headers, indata=request_data)
            else:
                raise ValueError(f"unsupported request method: {method}")

        try:
            response_json = response.json()
        except Exception:
            logs.warning(f"response is not JSON (status {response.status_code}), wrapping as text response")
            response_json = {"code": str(response.status_code), "msg": "non-JSON response", "data": response.text}

        if case_data.get(EXTRACT_RULES):
            request_util.save_extract_data(case_data[EXTRACT_RULES], response_json)

        if case_data.get(RESP_ASSERT):
            response_assertions = case_data[RESP_ASSERT]
            if isinstance(response_assertions, dict):
                replaced_assertions = {}
                for key, value in response_assertions.items():
                    if isinstance(value, str):
                        replaced_value = request_util.replace_data(value)
                        if replaced_value.startswith("int:"):
                            try:
                                replaced_value = int(replaced_value[4:])
                            except ValueError:
                                pass
                        elif replaced_value.startswith("float:"):
                            try:
                                replaced_value = float(replaced_value[6:])
                            except ValueError:
                                pass
                        elif replaced_value.startswith("bool:"):
                            replaced_value = replaced_value[5:].lower() == "true"
                        replaced_assertions[key] = replaced_value
                    else:
                        replaced_assertions[key] = value
                response_assertions = replaced_assertions

            logs.info(f"response assertions: {response_assertions}")
            assert_util.assert_response_simple(response_json, response_assertions)

        if case_data.get(DB_ASSERT):
            db_rules = case_data[DB_ASSERT].copy()
            if "sql" in db_rules:
                db_rules["sql"] = request_util.replace_data(db_rules["sql"])
            assert_util.assert_database_simple(db_rules)
