#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json
import re

import allure
import jsonpath
import requests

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

    def _normalize_headers(self, headers):
        if headers is None:
            headers = {}
        elif isinstance(headers, str):
            headers = json.loads(headers) if headers.strip() else {}

        headers = dict(headers)
        headers["Authorization"] = create_auth()
        headers["Accept-Language"] = "zh-CN,zh;q=0.9"
        headers["Content-Language"] = "zh-CN"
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
        headers = self._normalize_headers(headers)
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
            if isinstance(rule_value, str) and rule_value.startswith("$."):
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
