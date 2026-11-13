#!/usr/bin/env python
# -*- coding: utf-8 -*-

import allure
import json

from common.callback_server import clear_callbacks, wait_callback
from common.client_event_server import clear_client_events, wait_client_event
from common.excel_reader import CASE_ID, CASE_TITLE, DB_ASSERT, EXTRACT_RULES, REQ_DATA, REQ_HEADERS, RESP_ASSERT
from common.readlog import logs


REQ_METHOD = "\u8bf7\u6c42\u65b9\u6cd5"
API_PATH = "\u63a5\u53e3\u8def\u5f84"


class LocalJsonResponse:
    def __init__(self, data, status_code=200):
        self._data = data
        self.status_code = status_code
        self.text = str(data)

    def json(self):
        return self._data


class TestAllAPI:
    def test_dynamic_cases(self, request_util, assert_util, test_case):
        sheet_name = test_case["sheet_name"]
        case_data = test_case["case_data"]

        allure.dynamic.feature(sheet_name)
        allure.dynamic.story(case_data[CASE_TITLE])
        allure.dynamic.title(f"{sheet_name}-{case_data[CASE_TITLE]}")

        version_info = test_case.get('version_info')
        if version_info:
            allure.dynamic.parameter('执行版本', version_info['execution_version'])
            allure.dynamic.parameter('功能最低版本', version_info['min_version'])
            if version_info.get('adaptation'):
                allure.attach('按4.39.8协议将旧用户用例的privateData.streams单流转换为stream，'
                              '对应响应路径同步转换；原Excel数据保持4.40格式。',
                              '版本参数适配', allure.attachment_type.TEXT)
            if version_info.get('protocol_profile'):
                from common.protocol_versions import PROFILES
                selected_protocol = version_info['protocol_profile']
                allure.dynamic.parameter('接口协议', selected_protocol)
                allure.attach(json.dumps({'execution_version': version_info['version_family'],
                    'protocol_profile': selected_protocol, **PROFILES[selected_protocol],
                    'response_paths_adapted': version_info.get('response_paths_adapted', False)}, ensure_ascii=False, indent=2),
                    '按执行版本选择接口协议', allure.attachment_type.JSON)
            if version_info.get('case_variant'):
                allure.dynamic.parameter('用例断言分支', version_info['version_family'])
                allure.attach('按执行版本使用原有请求/断言分支；当前Excel保留最新版本用例。',
                              '同接口版本断言选择', allure.attachment_type.TEXT)

        if test_case.get("ces440_runtime") is not None:
            test_case["ces440_runtime"].run(case_data)
            return

        if str(case_data[CASE_ID]).startswith('U11_'):
            from common.password_scenarios import run_password_case
            run_password_case(case_data, request_util, assert_util)
            return

        request_data = request_util.replace_data(case_data[REQ_DATA])
        if version_info and version_info['version_family'] in ('4.40.0','4.40.1'):
            from common.ces440 import Runtime
            from common.config_util import config_util
            from common.execution_gates import guard_delete, prepare_delete
            cid=str(case_data[CASE_ID])
            if cid in ('R04_039','R04_040','R04_040_01','R04_040_02') and config_util.getboolean('api_coverage','record_delete_enabled',False):
                e=Runtime(request_util,config_util);owned=prepare_delete(e)
                request_util.extract_dict.update(record_summary_delete_with_files_group_id=owned['with_files'][0],
                    record_summary_group_id_batch=owned['with_files'][0])
                request_data=request_util.replace_data(case_data[REQ_DATA])
            assert '${' not in json.dumps(request_data,ensure_ascii=False), '前置参数未解析，禁止发送模板变量'
            if str(case_data[REQ_METHOD]).upper()=='DELETE':
                guard_delete(Runtime(request_util,config_util),'DELETE',case_data[API_PATH],request_data)
        if '${record_room_id}' in str(case_data[REQ_DATA]):
            allure.attach(json.dumps({'来源': 'config.ini [record] room_id',
                                      '变量': '${record_room_id}', 'roomId': request_data['roomId']},
                                     ensure_ascii=False, indent=2), '录制会议室参数来源', allure.attachment_type.JSON)
        headers = case_data.get(REQ_HEADERS, {}) or {}

        logs.info(f"=== case: {case_data[CASE_ID]} ===")
        logs.info(f"request data origin: {case_data[REQ_DATA]}")
        logs.info(f"request data replaced: {request_data}")

        method = str(case_data[REQ_METHOD]).upper()
        url = case_data[API_PATH]

        if str(case_data[CASE_ID]).startswith('MC'):
            from common.control_scenarios import prepare_control
            prepare_control(case_data[CASE_ID], request_data, url, request_util, assert_util)

        with allure.step(f"request: {method} {url}"):
            if method == "GET":
                response = request_util.get(url=url, headers=headers, indata=request_data)
            elif method == "GET2":
                response = request_util.get2(url=url, headers=headers, indata=request_data)
            elif method == "POST":
                response = request_util.post(url=url, headers=headers, indata=request_data)
            elif method == "POST2":
                response = request_util.post2(url=url, headers=headers, indata=request_data)
            elif method == "POST_MULTIPART":
                response = request_util.post_multipart(url=url, headers=headers, indata=request_data)
            elif method == "PUT":
                response = request_util.put(url=url, headers=headers, indata=request_data)
            elif method == "DELETE":
                response = request_util.delete(url=url, headers=headers, indata=request_data)
            elif method == "PATCH":
                response = request_util.patch(url=url, headers=headers, indata=request_data)
            elif method == "OPTIONS":
                response = request_util.options(url=url, headers=headers, indata=request_data)
            elif method == "CALLBACK_CLEAR":
                response = LocalJsonResponse(clear_callbacks(request_data))
            elif method == "CALLBACK_WAIT":
                response = LocalJsonResponse(wait_callback(request_data))
            elif method == "CLIENT_EVENT_CLEAR":
                response = LocalJsonResponse(clear_client_events(request_data))
            elif method == "CLIENT_EVENT_WAIT":
                response = LocalJsonResponse(wait_client_event(request_data))
            else:
                raise ValueError(f"unsupported request method: {method}")

        try:
            response_json = response.json()
        except Exception:
            logs.warning(f"response is not JSON (status {response.status_code}), wrapping as text response")
            response_json = {"code": str(response.status_code), "msg": "non-JSON response", "data": response.text}
        if version_info and version_info.get('protocol_profile'):
            from common.protocol_versions import verify_response
            verify_response(response_json, version_info['protocol_profile'])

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
