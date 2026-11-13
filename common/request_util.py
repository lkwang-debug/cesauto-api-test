#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json
import os
import re

import allure
import jsonpath
import requests

from common import cleanup
from common.auth import create_auth
from common.config_util import config_util
from common.random_util import random_util
from common.readlog import logs


class RequestUtil:
    def __init__(self):
        self.session = requests.Session()
        self.base_url = config_util.get("api", "base_url")
        self.timeout = config_util.getint("api", "timeout", 30)
        self.extract_dict = {}
        self.case_cache = {}
        self._init_control_variables()
        self._init_client_event_variables()
        self._init_record_variables()

    def _init_record_variables(self):
        recording_config = config_util.items('record')
        if 'room_id' not in recording_config:
            return
        value = str(recording_config['room_id']).strip()
        if not value.isdigit() or int(value) <= 0:
            raise ValueError('[record] room_id必须为正整数，且会议室应有录制样本')
        self.extract_dict['record_room_id'] = int(value)

    def _init_control_variables(self):
        control_config = config_util.items("control")
        if not control_config:
            return

        for key, value in control_config.items():
            self.extract_dict[key] = value
            self.extract_dict[f"control_{key}"] = value

        alias_map = {
            "room_id": "control_room_id",
            "authorized_user_1": "shouquan_user_1",
            "authorized_user_2": "shouquan_user_2",
            "authorized_user_3": "shouquan_user_3",
            "authorized_user_4": "shouquan_user_4",
            "authorized_user_11": "shouquan_user_11",
            "authorized_user_12": "shouquan_user_12",
        }
        for config_key, alias in alias_map.items():
            value = control_config.get(config_key)
            if value is not None:
                self.extract_dict[alias] = value

        callback_host = control_config.get("callback_host")
        callback_port = control_config.get("callback_port")
        room_id = control_config.get("room_id")
        if callback_host and callback_port and room_id:
            self.extract_dict["control_callback_url"] = (
                f"http://{callback_host}:{callback_port}/callbackApi/meetingControl/{room_id}"
            )

        logs.info(f"loaded control variables: {sorted(control_config.keys())}")

    def _init_client_event_variables(self):
        client_event_config = config_util.items("client_event")
        if not client_event_config:
            return

        for key, value in client_event_config.items():
            self.extract_dict[f"client_event_{key}"] = value

        public_host = client_event_config.get("public_host") or client_event_config.get("host")
        port = client_event_config.get("port")
        if public_host and port:
            self.extract_dict["client_event_url"] = f"http://{public_host}:{port}/client/events"
            self.extract_dict["client_event_public_url"] = self.extract_dict["client_event_url"]

        logs.info(f"loaded client event variables: {sorted(client_event_config.keys())}")

    def _normalize_headers(self, headers, default_content_type=True):
        if headers is None:
            headers = {}
        elif isinstance(headers, str):
            headers = json.loads(headers) if headers.strip() else {}

        headers = dict(headers)
        headers["Authorization"] = create_auth()
        headers["Accept-Language"] = "zh-CN,zh;q=0.9"
        headers["Content-Language"] = "zh-CN"
        if default_content_type:
            headers.setdefault("Content-Type", "application/json")
        return headers

    def _normalize_url(self, url):
        return url if url.startswith("http") else f"{self.base_url}{url}"

    def _fix_request_data(self, data):
        if data is None:
            return {}
        if isinstance(data, str):
            data_lower = data.lower().strip()
            if data_lower in ["", "null", "none"]:
                return {}
            try:
                return json.loads(data)
            except Exception:
                return data
        if data == "":
            return {}
        return data

    def _get_random_value(self, key):
        predefined_types = [
            "name_chinese_10", "name_chinese_32", "name_letters_10", "name_letters_32", "name_digits_10",
            "name_mixed_10", "name_full_10", "name_mixed_128", "name_mixed_129",
            "english_string", "num_special_string",
            "chinese_string", "digits", "string", "chinese_fullwidth_num_special_string",
            "email", "mobile", "password", "number", "timestamp", "username", "departname",
        ]

        if key in self.case_cache:
            return self.case_cache[key]

        if key in predefined_types:
            value = random_util.get_predefined_type(key)
        elif key.startswith("random"):
            random_type = key.replace("random", "", 1).strip("_ ")
            value = random_util.get_predefined_type(random_type) if random_type else random_util.random_name()
        else:
            return None

        self.case_cache[key] = value
        logs.info(f"generated random value: {key} -> {value}")
        return value

    def _attach_request(self, method, url, headers, payload):
        payload_text = json.dumps(payload, indent=2, ensure_ascii=False) if not isinstance(payload, str) else payload
        allure.attach(
            f"method: {method}\nurl: {url}\n\nheaders:\n{json.dumps(headers, indent=2, ensure_ascii=False)}\n\npayload:\n{payload_text}",
            f"{method}_request",
            allure.attachment_type.TEXT,
        )

    def _log_response(self, response):
        logs.info(f"response status: {response.status_code}")
        try:
            response_json = response.json()
            body = json.dumps(response_json, indent=2, ensure_ascii=False)
        except Exception:
            body = response.text
        logs.info(f"response body: {body}")
        allure.attach(
            f"status: {response.status_code}\n\nbody:\n{body}",
            "response",
            allure.attachment_type.TEXT,
        )

    def _request(self, method, url, headers=None, indata=None, use_params=False, use_form=False, path_param=False):
        headers = self._normalize_headers(headers, default_content_type=not use_params)
        url = self._normalize_url(url)
        url = self.replace_data(url)
        actual_indata = self.replace_data(indata) if indata is not None else None
        actual_indata = self._fix_request_data(actual_indata)

        if path_param:
            url = f"{url}/{actual_indata}" if actual_indata not in [None, {}, ""] else url
            payload_for_log = None
        else:
            payload_for_log = actual_indata

        self._attach_request(method, url, headers, payload_for_log)

        request_kwargs = {"headers": headers, "verify": False}
        if use_params:
            request_kwargs["params"] = actual_indata
        elif use_form:
            request_kwargs["data"] = actual_indata
        elif method in {"DELETE", "PATCH", "OPTIONS"}:
            request_kwargs["data"] = json.dumps(actual_indata) if actual_indata not in [None, {}] else None
        else:
            request_kwargs["json"] = actual_indata

        request_kwargs["timeout"] = self.timeout
        response = self.session.request(method=method, url=url, **request_kwargs)
        cleanup.record(method, url, actual_indata, response)
        self._log_response(response)
        return response

    def _prepare_multipart_data(self, indata):
        if not isinstance(indata, dict):
            raise ValueError("multipart request data must be a dict with optional data/files keys")

        form_data = indata.get("data", {}) or {}
        if not isinstance(form_data, dict):
            raise ValueError("multipart request data.data must be a dict")

        prepared_data = {}
        for key, value in form_data.items():
            if isinstance(value, (dict, list)):
                prepared_data[key] = json.dumps(value, ensure_ascii=False)
            elif value is None:
                prepared_data[key] = ""
            else:
                prepared_data[key] = str(value)

        file_specs = indata.get("files", {}) or {}
        if not isinstance(file_specs, dict):
            raise ValueError("multipart request data.files must be a dict")

        opened_files = []
        prepared_files = {}
        for field_name, file_spec in file_specs.items():
            if not file_spec:
                continue
            if isinstance(file_spec, str):
                file_path = file_spec
                content_type = "application/octet-stream"
            elif isinstance(file_spec, dict):
                file_path = file_spec.get("path")
                content_type = file_spec.get("content_type", "application/octet-stream")
            else:
                raise ValueError(f"unsupported multipart file spec for field: {field_name}")

            if not file_path or not os.path.exists(file_path):
                raise FileNotFoundError(f"multipart file not found: {file_path}")

            file_obj = open(file_path, "rb")
            opened_files.append(file_obj)
            prepared_files[field_name] = (os.path.basename(file_path), file_obj, content_type)

        return prepared_data, prepared_files, opened_files

    def post_multipart(self, url, headers=None, indata=None):
        headers = self._normalize_headers(headers)
        headers.pop("Content-Type", None)
        headers.pop("content-type", None)

        url = self._normalize_url(url)
        url = self.replace_data(url)
        actual_indata = self.replace_data(indata) if indata is not None else {}
        actual_indata = self._fix_request_data(actual_indata)

        form_data, files, opened_files = self._prepare_multipart_data(actual_indata)
        payload_for_log = {
            "data": form_data,
            "files": {field: file_info[0] for field, file_info in files.items()},
        }
        self._attach_request("POST_MULTIPART", url, headers, payload_for_log)

        try:
            response = self.session.post(
                url=url,
                headers=headers,
                data=form_data,
                files=files,
                timeout=self.timeout,
                verify=False,
            )
        finally:
            for file_obj in opened_files:
                file_obj.close()

        cleanup.record("POST", url, actual_indata, response)
        self._log_response(response)
        return response

    def get(self, url, headers=None, indata=None):
        return self._request("GET", url, headers=headers, indata=indata, use_params=True)

    def get2(self, url, headers=None, indata=None):
        return self._request("GET", url, headers=headers, indata=indata, path_param=True)

    def post(self, url, headers=None, indata=None):
        return self._request("POST", url, headers=headers, indata=indata)

    def post2(self, url, headers=None, indata=None):
        headers = headers or {}
        if isinstance(headers, dict):
            headers = dict(headers)
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        return self._request("POST", url, headers=headers, indata=indata, use_form=True)

    def put(self, url, headers=None, indata=None):
        return self._request("PUT", url, headers=headers, indata=indata)

    def delete(self, url, headers=None, indata=None):
        return self._request("DELETE", url, headers=headers, indata=indata)

    def patch(self, url, headers=None, indata=None):
        return self._request("PATCH", url, headers=headers, indata=indata)

    def options(self, url, headers=None, indata=None):
        return self._request("OPTIONS", url, headers=headers, indata=indata)

    def save_extract_data(self, extract_rules, response_data):
        if not extract_rules:
            return

        logs.info("start extracting response values")
        for key, rule_value in extract_rules.items():
            if isinstance(rule_value, dict):
                extracted_value = self._extract_by_rule_dict(rule_value, response_data)
            elif isinstance(rule_value, str) and rule_value.startswith("$."):
                value = self.extract_by_jsonpath(response_data, rule_value)
                if value in [None, False]:
                    logs.warning(f"extract failed: {key}, path: {rule_value}")
                    continue
                extracted_value = value[0] if isinstance(value, list) and len(value) == 1 else value
            elif isinstance(rule_value, str) and rule_value.startswith("${") and rule_value.endswith("}"):
                extracted_value = self.replace_data(rule_value)
                if not extracted_value or extracted_value == rule_value:
                    logs.warning(f"extract failed: {key}, variable not resolved: {rule_value}")
                    continue
            else:
                extracted_value = rule_value
            if extracted_value in [None, False, "", []]:
                logs.warning(f"extract got empty value: {key}")
                continue

            self.extract_dict[key] = extracted_value
            logs.info(f"extract success: {key} = {self.extract_dict[key]}")
            allure.attach(f"{key} = {self.extract_dict[key]}", "extract", allure.attachment_type.TEXT)

    def _extract_by_rule_dict(self, rule_value, response_data):
        rule_type = rule_value.get("type")
        if rule_type == "first_user_by_terminal_type":
            users = self.extract_by_jsonpath(response_data, rule_value.get("users_path", "$.data.userInfo[*]"))
            if not users:
                return None
            expected_terminal_type = str(rule_value.get("terminalType"))
            exclude_ids = {str(self.replace_data(item)) for item in rule_value.get("excludeUserIds", [])}
            for user in users:
                if not isinstance(user, dict):
                    continue
                if str(user.get("terminalType")) != expected_terminal_type:
                    continue
                if str(user.get("userId")) in exclude_ids:
                    continue
                return user.get(rule_value.get("field", "userId"))
            return None

        if rule_type == "first_user_not_in":
            users = self.extract_by_jsonpath(response_data, rule_value.get("users_path", "$.data.userInfo[*]"))
            if not users:
                return None
            exclude_ids = {str(self.replace_data(item)) for item in rule_value.get("excludeUserIds", [])}
            for user in users:
                if isinstance(user, dict) and str(user.get("userId")) not in exclude_ids:
                    return user.get(rule_value.get("field", "userId"))
            return None

        if rule_type == "first_user_where":
            users = self.extract_by_jsonpath(response_data, rule_value.get("users_path", "$.data.userInfo[*]"))
            if not users:
                return None
            match = rule_value.get("match", {})
            exclude_ids = {str(self.replace_data(item)) for item in rule_value.get("excludeUserIds", [])}
            for user in users:
                if not isinstance(user, dict):
                    continue
                if str(user.get("userId")) in exclude_ids:
                    continue
                if all(str(user.get(field)) == str(expected) for field, expected in match.items()):
                    return user.get(rule_value.get("field", "userId"))
            return None

        if rule_type == "first_item_where":
            items = self.extract_by_jsonpath(response_data, rule_value.get("items_path", "$.data.records[*]"))
            if not items:
                return None
            match = rule_value.get("match", {})
            gt = rule_value.get("gt", {})
            field = rule_value.get("field")
            for item in items:
                if not isinstance(item, dict):
                    continue
                if not self._match_extract_rule(item, match):
                    continue
                if not self._match_gt_rule(item, gt):
                    continue
                return item if not field else item.get(field)
            return None

        logs.warning(f"unsupported extract rule dict: {rule_value}")
        return None

    def _match_extract_rule(self, item, match):
        for field, expected in match.items():
            actual = item.get(field)
            if isinstance(expected, list):
                if actual not in expected and str(actual) not in {str(value) for value in expected}:
                    return False
            elif str(actual) != str(expected):
                return False
        return True

    def _match_gt_rule(self, item, gt):
        for field, expected in gt.items():
            try:
                if float(item.get(field)) <= float(expected):
                    return False
            except (TypeError, ValueError):
                return False
        return True

    def extract_by_jsonpath(self, data, json_path):
        try:
            return jsonpath.jsonpath(data, json_path)
        except Exception as exc:
            logs.error(f"jsonpath extract failed: {json_path}, error: {exc}")
            return None

    def replace_data(self, data):
        def replace_match(match):
            key = match.group(1)
            random_value = self._get_random_value(key)
            if random_value is not None:
                return random_value

            replaced_value = self.extract_dict.get(key)
            if replaced_value is not None:
                logs.info(f"replace variable: {key} -> {replaced_value}")
                return str(replaced_value)

            logs.warning(f"variable not found: {key}, available: {list(self.extract_dict.keys())}")
            return match.group(0)

        def process_value(value):
            if isinstance(value, str):
                pattern = r"\$\{([^}]+)\}"
                new_value = value
                while True:
                    old_value = new_value
                    new_value = re.sub(pattern, replace_match, new_value)
                    if new_value == old_value:
                        break
                return new_value
            if isinstance(value, dict):
                return {k: process_value(v) for k, v in value.items()}
            if isinstance(value, list):
                return [process_value(item) for item in value]
            return value

        result = process_value(data)
        logs.info(f"replace data: origin={data}, result={result}")
        return result

    def clear_extract_dict(self):
        self.extract_dict.clear()
        logs.info("cleared extract variables")

    def clear_case_cache(self):
        self.case_cache.clear()
