#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json
import re

import allure
import jsonpath

from common.db_util import DBUtil
from common.readlog import logs


class AssertUtil:
    def __init__(self):
        self.db_util = DBUtil()

    def assert_condition(self, actual_value, expect_value, assert_type="equals", field_name=""):
        assert_type = assert_type.lower()
        field_info = f"field[{field_name}] " if field_name else ""

        if assert_type == "contains" and isinstance(expect_value, str) and expect_value.startswith("contains:"):
            expect_value = expect_value[len("contains:"):]
        if assert_type == "not_contains" and isinstance(expect_value, str) and expect_value.startswith("not_contains:"):
            expect_value = expect_value[len("not_contains:"):]
        if assert_type == "regex_match" and isinstance(expect_value, str) and expect_value.startswith("regex:"):
            expect_value = expect_value[len("regex:"):]
        if assert_type == "not_equals" and isinstance(expect_value, str) and expect_value.startswith("not_equals:"):
            raw = expect_value[len("not_equals:"):]
            try:
                expect_value = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                expect_value = raw

        # Handle None/null comparison
        if assert_type == "equals" and expect_value is None:
            assert actual_value is None, f"{field_info}expected null, actual {actual_value}"
            return
        if assert_type == "equals" and actual_value is None and expect_value is not None:
            assert False, f"{field_info}expected {expect_value}, actual None"
            return

        # Handle list comparison (eg $.data.records == [])
        if assert_type == "equals" and isinstance(actual_value, list) and isinstance(expect_value, list):
            assert actual_value == expect_value, f"{field_info}expected {expect_value}, actual {actual_value}"
            return

        # Auto-coerce string/numeric types for comparison
        if assert_type == "equals" and type(actual_value) != type(expect_value):
            if isinstance(actual_value, (int, float)) and isinstance(expect_value, str):
                try:
                    expect_value = type(actual_value)(expect_value)
                except (ValueError, TypeError):
                    pass
            elif isinstance(expect_value, (int, float)) and isinstance(actual_value, str):
                try:
                    actual_value = type(expect_value)(actual_value)
                except (ValueError, TypeError):
                    pass

        try:
            if assert_type == "equals":
                assert actual_value == expect_value, f"{field_info}expected {expect_value}, actual {actual_value}"
            elif assert_type == "not_equals":
                assert actual_value != expect_value, f"{field_info}did not expect {expect_value}"
            elif assert_type == "contains":
                assert str(expect_value) in str(actual_value), f"{field_info}{actual_value} does not contain {expect_value}"
            elif assert_type == "not_contains":
                assert str(expect_value) not in str(actual_value), f"{field_info}{actual_value} unexpectedly contains {expect_value}"
            elif assert_type == "regex_match":
                actual_str = str(actual_value).lower() if isinstance(actual_value, bool) else str(actual_value)
                assert re.match(expect_value, actual_str), f"{field_info}{actual_value} does not match {expect_value}"
            elif assert_type == "not_null":
                assert actual_value is not None, f"{field_info}expected not null"
            elif assert_type == "is_null":
                assert actual_value is None, f"{field_info}expected null, actual {actual_value}"
            else:
                raise ValueError(f"unsupported assert type: {assert_type}")
            logs.info(f"assert passed: {field_info}{assert_type}")
        except AssertionError as exc:
            logs.error(f"assert failed: {exc}")
            allure.attach(str(exc), "assertion_failure", allure.attachment_type.TEXT)
            raise

    def assert_response_simple(self, response_data, assert_rules):
        if not assert_rules:
            logs.info("no response assertions, skipped")
            return

        with allure.step("response assertions"):
            for field_path, expect_value in assert_rules.items():
                assert_type = self._infer_assert_type(expect_value)

                if field_path.startswith("$."):
                    actual_value = self.extract_value_by_jsonpath(response_data, field_path)
                else:
                    actual_value = self.extract_value_by_dot_path(response_data, field_path)

                step_desc = f"{field_path} {assert_type} {expect_value}"
                if expect_value == "not_null":
                    with allure.step(step_desc):
                        self.assert_condition(actual_value, expect_value, "not_null", field_path)
                    continue

                if isinstance(expect_value, str) and expect_value.startswith(">"):
                    min_value = int(expect_value[1:])
                    with allure.step(step_desc):
                        assert int(actual_value) > min_value, f"field[{field_path}] expected > {min_value}, actual {actual_value}"
                        logs.info(f"assert passed: field[{field_path}] > {min_value}")
                    continue

                with allure.step(step_desc):
                    self.assert_condition(actual_value, expect_value, assert_type, field_path)

    def _infer_assert_type(self, expect_value):
        if expect_value is None:
            return "is_null"
        if expect_value == "not_null":
            return "not_null"
        if isinstance(expect_value, str) and expect_value.startswith("regex:"):
            return "regex_match"
        if isinstance(expect_value, str) and expect_value.startswith("contains:"):
            return "contains"
        if isinstance(expect_value, str) and expect_value.startswith("not_contains:"):
            return "not_contains"
        if isinstance(expect_value, str) and expect_value.startswith("not_equals:"):
            return "not_equals"
        if isinstance(expect_value, str) and expect_value.startswith(">"):
            return "greater_than"
        return "equals"

    def extract_value_by_dot_path(self, data, dot_path):
        current = data
        for key in dot_path.split("."):
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                logs.warning(f"dot path not found: {dot_path}")
                return None
        return current

    def extract_value_by_jsonpath(self, data, json_path):
        try:
            result = jsonpath.jsonpath(data, json_path)
        except Exception as exc:
            logs.error(f"jsonpath extract failed: {json_path}, error: {exc}")
            return None

        if not result:
            logs.warning(f"jsonpath not found: {json_path}")
            return None
        return result[0] if len(result) == 1 else result

    def assert_database_simple(self, db_assert_rules):
        if not db_assert_rules:
            logs.info("no database assertions, skipped")
            return

        sql = db_assert_rules.get("sql")
        expect_value = db_assert_rules.get("expect")
        assert_type = db_assert_rules.get("assert_type", "equals")

        if sql and expect_value is not None:
            with allure.step("database assertions"):
                logs.info(f"execute db assert sql: {sql}")
                actual_value = self.db_util.query_one(sql)
                if actual_value:
                    actual_value = actual_value[0] if len(actual_value) == 1 else actual_value
                self.assert_condition(actual_value, expect_value, assert_type, "database_result")
