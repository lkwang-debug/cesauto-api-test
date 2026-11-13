"""Opt-in execution contract for CES 4.40.0 Excel cases."""
import copy
import os
import json
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import allure
import jsonpath
import pytest
import requests

from common import cleanup
from common.record_list_contract import validate_records, split_urls, probe_url, md5_map, identity as record_identity
from common.excel_reader import CASE_ID, REQ_DATA, REQ_HEADERS, EXTRACT_RULES, RESP_ASSERT

MANIFEST = Path(__file__).resolve().parents[1] / "data/ces440_manifest.json"
MISSING = object()
TOKEN = re.compile(r"\$\{([^{}]+)\}")


def manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def ordered_cases(available, specs):
    """Dependencies must exist; DFS provides stable order even across sheets."""
    result, visiting, done = [], set(), set()
    def visit(cid):
        if cid in visiting:
            raise ValueError(f"dependency cycle: {cid}")
        if cid in done:
            return
        if cid not in available or cid not in specs:
            raise ValueError(f"missing or disabled dependency: {cid}")
        visiting.add(cid)
        for dep in specs[cid].get("depends", []):
            visit(dep)
        visiting.remove(cid)
        done.add(cid)
        result.append(available[cid])
    for cid in specs:
        if specs[cid].get("manual") and cid not in available:
            continue
        visit(cid)
    return result


def selected_specs(specs, prefixes, case_order=None):
    """Return selected cases plus their complete dependency closure."""
    wanted = {cid for cid in specs if any(cid.startswith(prefix) for prefix in prefixes)}
    selected = set()
    def include(cid):
        if cid in selected:
            return
        if cid not in specs:
            raise ValueError(f"unknown dependency: {cid}")
        for dependency in specs[cid].get("depends", []):
            include(dependency)
        selected.add(cid)
    for cid in wanted:
        include(cid)
    result = {cid: spec for cid, spec in specs.items() if cid in selected}
    if case_order:
        priority = {cid: i for i, cid in enumerate(case_order)}
        result = dict(sorted(result.items(), key=lambda pair: priority.get(pair[0], len(priority))))
    return result


def resolve(value, variables):
    if isinstance(value, dict):
        return {k: resolve(v, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, variables) for v in value]
    if not isinstance(value, str):
        return value
    def get(name):
        if name not in variables:
            raise KeyError(f"unresolved variable: {name}")
        return copy.deepcopy(variables[name])
    full = TOKEN.fullmatch(value)
    if full:
        return get(full[1])
    return TOKEN.sub(lambda m: str(get(m[1])), value)


def at(body, path):
    if path == "$":
        return body
    matches = jsonpath.jsonpath(body, path)
    return MISSING if matches is False or not matches else matches[0] if len(matches) == 1 else matches


def check(value, rule, field="$"):
    if isinstance(rule, dict):
        op = rule["op"]
        if op == "absent":
            assert value is MISSING, f"{field}: expected absent"
            return
        assert value is not MISSING, f"{field}: missing field"
        if op == "equals":
            assert value == rule['value'], f"{field}: value differs"
        elif op == "rejected":
            assert str(value) != "0", f"{field}: documented invalid request accepted"
        elif op == "type":
            assert type(value) is {"integer": int, "object": dict, "array": list, "string": str, "boolean": bool}[rule["value"]], f"{field}: wrong type {type(value).__name__}"
        elif op == "gt":
            assert type(value) in (int, float) and value > rule['value'], f"{field}: expected number > {rule['value']}, actual {value!r}"
        elif op == "all":
            assert isinstance(value, list), f"{field}: expected array"
            if rule.get("nonempty"):
                assert value, f"{field}: expected matching data"
            for i, item in enumerate(value):
                assertions(item, rule["rules"], f"{field}[{i}]")
        elif op in ("includes", "excludes"):
            assert isinstance(value, list)
            found = any(all(at(item, k) is not MISSING and at(item, k) == v for k, v in rule["match"].items()) for item in value)
            assert found == (op == "includes"), f"{field}: {op} {rule['match']}"
        elif op == "set_equals":
            assert isinstance(value, list)
            canonical = lambda xs: sorted(json.dumps(x, sort_keys=True, ensure_ascii=False) for x in xs)
            assert canonical(value) == canonical(rule["value"]), f"{field}: collection differs"
        elif op == "key_set_equals":
            assert isinstance(value, list), f"{field}: expected array"
            key = rule["key"]
            expected = list(rule["value"])
            assert all(isinstance(item, dict) and key in item for item in value), f"{field}: every item must contain {key}"
            actual = [item[key] for item in value]
            assert len(actual) == len(set(actual)), f"{field}: duplicate {key} values"
            assert sorted(actual) == sorted(expected), f"{field}: expected {key} set {expected!r}, actual {actual!r}"
            detail = rule.get("detail")
            if detail:
                assert all(isinstance(item.get(detail), str) and item[detail].strip() for item in value), f"{field}: missing {detail} detail"
        elif op == "time_range":
            assert isinstance(value, str), f"{field}: expected datetime string"
            stamp = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
            assert datetime.strptime(rule["begin"], "%Y-%m-%d %H:%M:%S") <= stamp <= datetime.strptime(rule["end"], "%Y-%m-%d %H:%M:%S"), f"{field}: outside requested time range"
        elif op == "record_fields":
            validate_records(value)
        else:
            raise ValueError(f"unknown assertion: {op}")
        return
    assert value is not MISSING, f"{field}: missing field"
    if rule == "not_null":
        assert value is not None, f"{field}: null"
    elif isinstance(rule, str) and rule.startswith("contains:"):
        assert rule[9:] in str(value), f"{field}: {value!r} does not contain {rule[9:]!r}"
    elif isinstance(rule, str) and rule.startswith("not_equals:"):
        raw = rule[11:]
        try:
            expected = json.loads(raw)
        except ValueError:
            expected = raw
        assert value != expected, f"{field}: unexpected {value!r}"
    elif isinstance(rule, str) and rule.startswith("regex:"):
        assert re.fullmatch(rule[6:], str(value)), f"{field}: full regex mismatch"
    else:
        # Preserve leading zeroes in business error codes; never cast '0002' to 2.
        equal = value == rule if type(value) is type(rule) else str(value) == str(rule)
        assert equal, f"{field}: expected {rule!r}, actual {value!r}"


def assertions(body, rules, prefix=""):
    for path, rule in rules.items():
        with allure.step(f"{prefix}{path}: {rule}"):
            check(at(body, path if path.startswith("$") else "$." + path), rule, prefix + path)


def choose_record_group(samples):
    """Prefer mixed scopes, but do not block global tests on single-user data."""
    usable = [(group, rows) for group, rows in samples if rows]
    if not usable:
        return None
    return max(usable, key=lambda item: (len({r.get("recordScope") for r in item[1]}), len(item[1])))[0]


def matching_records(rows, filters):
    return [r for r in rows if (filters.get("recordScope", 0) == 0 or r.get("recordScope") == filters["recordScope"])
            and ("status" not in filters or r.get("status") == filters["status"])]


def choose_filter_group(samples, filters):
    return choose_record_group([(group, rows) for group, rows in samples if matching_records(rows, filters)])


class Runtime:
    def __init__(self, request_util, config):
        self.client = request_util
        self.config = config
        from common.api_versions import normalize
        self.protocol_version = normalize(os.environ.get('CES_TEST_VERSION') or config.get('test','execute_version','4.40'))
        self.specs = manifest()["cases"]
        self.values = {"v440_run": uuid.uuid4().hex[:12]}
        self.results = {}
        self.root_restore = None
        self.root_restore_failed = False
        user = config.get("control", "authorized_user_1", "")
        if str(user).isdigit():
            self.values["v440_record_user_id"] = int(user)
            self.values["control_authorized_user_1"] = int(user)
        for k, v in config.items("ces440").items():
            if v.strip():
                self.values["v440_" + k] = int(v) if v.isdigit() else v

    def send(self, method, path, payload, headers=None):
        with allure.step(f"请求路径：{method} {path}"):
            return self._send(method, path, payload, headers)

    def _send(self, method, path, payload, headers=None):
        envelope = isinstance(payload, dict) and payload.get("$request") is True
        if envelope:
            query = payload.get("query")
            has_body = "body" in payload
            body = payload.get("body")
        else:
            query = payload if method == "GET" else None
            has_body = method != "GET"
            body = payload
        if hasattr(self,'config') and getattr(self,'protocol_version','4.40.1') in ('4.40.0','4.40.1'):
            from common.execution_gates import guard_delete
            guard_delete(self,method,path,body)
        if query and any(v is None for v in query.values()):
            raise ValueError("Query has no JSON null: omit key or use literal 'null' / empty string")
        hdr = self.client._normalize_headers(headers, default_content_type=has_body)
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if has_body else None
        req = requests.Request(method, self.client._normalize_url(path), params=query, data=data, headers=hdr)
        prepared = self.client.session.prepare_request(req)
        visible_headers = {k: ("[redacted]" if k.lower() == "authorization" else v) for k, v in prepared.headers.items()}
        allure.attach(json.dumps({"method": method, "url": prepared.url, "headers": visible_headers,
                                  "body_present": has_body, "body": body if has_body else None}, ensure_ascii=False, indent=2),
                      "actual_request", allure.attachment_type.JSON)
        response = self.client.session.send(prepared, timeout=self.client.timeout, verify=False)
        self.last_http_status = response.status_code
        self.client._log_response(response)
        assert response.status_code < 500, f"HTTP {response.status_code}: backend exception"
        try:
            result = response.json()
        except ValueError:
            result = {"code": str(response.status_code), "msg": "non-JSON response", "data": response.text}
        cleanup.record(method, path, body if has_body else (query or {}), result)
        return result

    def pages(self, method, path, payload, limit=100):
        with allure.step(f"分页查询：{method} {path}"):
            return self._pages(method, path, payload, limit)

    def _pages(self, method, path, payload, limit=100):
        payload = copy.deepcopy(payload)
        envelope = payload.get("$request") is True
        params = payload.setdefault("query" if method == "GET" else "body", {}) if envelope else payload
        rows = []
        for page in range(1, limit + 1):
            params.update(pageNumber=page, pageSize=100)
            body = self.send(method, path, payload)
            if path == "/api/v1/room/record-summaries" and str(body.get("code")) == "4021" and body.get("msg") == "用户不存在":
                pytest.skip(f"ENVIRONMENT: configured recording user does not exist: {params.get('userId')}")
            assertions(body, {"$.code": "0", "$.data.records": {"op": "type", "value": "array"}})
            batch = body["data"]["records"]
            rows.extend(batch)
            pages = body["data"].get("pages")
            total = body["data"].get("total")
            if not batch and total is not None and len(rows) < total:
                raise AssertionError("pagination ended before total records; cannot prove absence")
            if pages is not None and page >= pages or total is not None and len(rows) >= total or not batch:
                if total is not None:
                    assert len(rows) == total, "pagination count differs from total"
                body["data"]["records"] = rows
                return body
        raise AssertionError("pagination limit reached; coverage incomplete")

    def extract(self, rules, body, optional=False):
        outputs = {}
        for key, rule in rules.items():
            if isinstance(rule, dict):
                if rule.get("type") != "first_item_where":
                    raise ValueError(f"unsupported extraction: {rule}")
                items = jsonpath.jsonpath(body, rule.get("items_path", "$.data.records[*]")) or []
                selected = [i for i in items if self.client._match_extract_rule(i, rule.get("match", {}))
                            and self.client._match_gt_rule(i, rule.get("gt", {}))]
                value = selected[0].get(rule["field"], MISSING) if selected else MISSING
            elif isinstance(rule, str) and rule.startswith("$"):
                value = at(body, rule)
            else:
                value = rule
            if value is MISSING or value is None or value == "" or value == []:
                if optional:
                    continue
                pytest.skip(f"ENVIRONMENT: extraction unavailable: {key}")
            outputs[key] = value
        return outputs

    def restore_root(self):
        if self.root_restore is None:
            return
        snapshot = self.root_restore
        from common.department_contract import DepartmentContract
        body = DepartmentContract(self).write_root(snapshot['body']['code'],snapshot['body']['departName'])
        assertions(body, {"$.code": "0"})
        now = self.pages("POST", "/api/v1/department/list", {})
        current = {r["departId"]: r for r in now["data"]["records"]}
        for previous in snapshot["records"]:
            row = current.get(previous["departId"], {})
            for key in ("departName", "code", "parentCode", "parentDepartId"):
                assert row.get(key) == previous.get(key), f"root restore differs: {previous['departId']} {key}"
        self.root_restore = None

    def verify_probe(self, probe):
        """Only documented read endpoints may be polled after a mutation."""
        read_posts = {"/api/v1/user/list", "/api/v1/department/list", "/api/v1/room/userInRoom", "/api/v1/room/roomList"}
        assert probe["method"] == "GET" or probe["method"] == "POST" and probe["path"] in read_posts
        for attempt in range(3):
            result = self.pages(probe["method"], probe["path"], probe.get("data", {})) if probe.get("paginate") else self.send(probe["method"], probe["path"], probe.get("data", {}))
            if "assert" not in probe:
                return
            try:
                assertions(result, probe["assert"])
                return
            except AssertionError:
                if attempt == 2:
                    raise
                time.sleep(0.5)

    def run_setup(self, action):
        action = resolve(action, self.values)
        title = action.get("title", action["path"])
        with allure.step("前置数据：" + title):
            execute = self.pages if action.get("paginate") else self.send
            response = execute(action["method"], action["path"], action.get("data", {}))
            assertions(response, action.get("assert", {"$.code": "0"}))
            outputs = self.extract(action.get("extract", {}), response)
            self.values.update(outputs)

    def select_department_pair(self):
        with allure.step("前置数据：从组织全量列表同一记录提取code和departId"):
            response = self.pages("POST", "/api/v1/department/list", {})
            records = response["data"]["records"]
            candidates = [row for row in records if row.get("code") not in (None, "")
                          and type(row.get("departId")) is int]
            if not candidates:
                pytest.skip("ENVIRONMENT: no department record contains both code and departId")
            selected = candidates[0]
            self.values["v440_s29_depart_code"] = selected["code"]
            self.values["v440_s29_depart_id"] = selected["departId"]
            allure.attach(json.dumps({"code": selected["code"], "departId": selected["departId"]},
                                     ensure_ascii=False, indent=2),
                          "同一组织记录提取值", allure.attachment_type.JSON)

    def capture_auth_set(self, room, users, label):
        authorized = []
        evidence = []
        for username in users:
            response = self.send("GET", "/api/v1/room/roomList/" + username, {})
            if str(response.get("code")) == "1012" and response.get("msg") == "用户不存在":
                evidence.append({"userName": username, "roomId": room, "authorized": False,
                                 "userExists": False, "returnedRoomIds": []})
                continue
            assertions(response, {"$.code": "0", "$.data": {"op": "type", "value": "array"}})
            room_ids = [item.get("roomId") for item in response["data"] if isinstance(item, dict)]
            present = any(str(room_id) == str(room) for room_id in room_ids)
            evidence.append({"userName": username, "roomId": room, "authorized": present,
                             "userExists": True, "returnedRoomIds": room_ids})
            if present:
                authorized.append(username)
        allure.attach(json.dumps({"roomId": room, "authorizedUsers": sorted(authorized),
                                  "evidence": evidence}, ensure_ascii=False, indent=2),
                      label, allure.attachment_type.JSON)
        return sorted(authorized)

    def snapshot_auth_sets(self, definitions):
        for definition in definitions:
            resolved = resolve(definition, self.values)
            with allure.step("前置授权集合：" + resolved["name"]):
                self.values[resolved["name"]] = self.capture_auth_set(
                    resolved["room"], resolved["users"], "授权集合前置证据")

    def verify_auth_sets(self, definitions):
        for definition in definitions:
            resolved = resolve(definition, self.values)
            with allure.step("结果验证：" + resolved["label"]):
                before = set(resolved["snapshot"])
                expected = (before | set(resolved.get("added", []))) - set(resolved.get("removed", []))
                actual = set(self.capture_auth_set(
                    resolved["room"], resolved["users"], "授权集合结果证据"))
                allure.attach(json.dumps({"before": sorted(before), "added": sorted(resolved.get("added", [])),
                                          "removed": sorted(resolved.get("removed", [])),
                                          "expected": sorted(expected), "actual": sorted(actual)},
                                         ensure_ascii=False, indent=2),
                              "授权集合差异", allure.attachment_type.JSON)
                assert actual == expected, f"authorization set differs: expected {sorted(expected)}, actual {sorted(actual)}"

    def recording_samples_from_room(self, room):
        """Discover groups in the configured single-user recording room."""
        with allure.step("前置数据：从config.ini配置的单用户录制会议室查询文件基线"):
            allure.attach(json.dumps({"配置项": "[ces440] single_user_record_room_id", "roomId": room},
                                     ensure_ascii=False, indent=2), "单用户录制参数来源", allure.attachment_type.JSON)
            groups = {}
            for recording_type in (1, 3):
                response = self.pages("GET", "/api/v1/room/record-summaries/room",
                                      {"roomId": room, "type": recording_type})
                for row in response["data"]["records"]:
                    assert str(row.get("roomId")) == str(room), "single-user recording candidate belongs to another room"
                    if row.get("type") in (1, 3) and row.get("durationSeconds", 0) > 0 and row.get("groupId"):
                        groups[row["groupId"]] = row
            samples = []
            for group in groups:
                response = self.pages("GET", f"/api/v1/room/record-summaries/{group}/records", {})
                samples.append((group, response["data"]["records"]))
            return samples

    def prepare_record_filter(self, filters):
        samples = getattr(self, "record_samples", [])
        room = self.values.get("v440_single_user_record_room_id")
        if filters.get("recordScope") == 2 and room is not None:
            if type(room) is not int or room <= 0:
                raise ValueError("[ces440] single_user_record_room_id must be a positive integer")
            cached = getattr(self, "single_user_record_samples", None)
            if cached is None or cached[0] != room:
                cached = (room, self.recording_samples_from_room(room))
                self.single_user_record_samples = cached
            samples = cached[1]
        selected = choose_filter_group(samples, filters)
        if selected is None:
            source = f" in configured single-user room {room}" if filters.get("recordScope") == 2 and room else ""
            pytest.skip("ENVIRONMENT: no candidate group has matching state/scope" + source)
        self.values["v440_record_group"] = selected
        self.values["v440_record_baseline"] = next(rows for group, rows in samples if group == selected)

    def record_list_pages(self, path, query, validate=True):
        rows = []
        size = query.get('pageSize', 100)
        expected_total = None
        for page in range(1, 101):
            params = {**query, 'pageNumber': page, 'pageSize': size}
            response = self.send('GET', path, params)
            assert self.last_http_status == 200, f'录制列表HTTP {self.last_http_status}'
            assertions(response, {'$.code': '0', '$.msg': 'contains:SUCCESS'})
            self.check_page(response, params)
            total = response['data']['total']
            if expected_total is None:
                expected_total = total
            assert total == expected_total, '分页期间录制总数变化，无法比较完整基线'
            batch = response['data']['records']
            if validate:
                validate_records(batch, protocol=getattr(self,'protocol_version','4.40.1'))
            rows.extend(batch)
            if page >= response['data']['pages']:
                assert len(rows) == total, '录制分页结果不完整'
                return rows
        raise AssertionError('录制列表超过100页，查询未完成')

    def configured_record_samples(self, scope):
        section, key = ('record', 'room_id') if scope == 1 else ('ces440', 'single_user_record_room_id')
        value = str(self.config.get(section, key, '')).strip()
        assert value.isdigit() and int(value) > 0, f'前置失败：[{section}] {key}必须为正整数'
        room = int(value)
        allure.attach(json.dumps({'配置项': f'[{section}] {key}', 'roomId': room, 'recordScope': scope}, ensure_ascii=False),
                      '录制样本会议室来源', allure.attachment_type.JSON)
        cache = getattr(self, '_record_room_samples', {})
        if room not in cache:
            candidates = {}
            for recording_type in (1, 3):
                response = self.pages('GET', '/api/v1/room/record-summaries/room',
                                      {'roomId': room, 'type': recording_type})
                assert self.last_http_status == 200, f'录制摘要HTTP {self.last_http_status}'
                for row in response['data']['records']:
                    assert str(row.get('roomId')) == str(room), '录制摘要不属于配置会议室'
                    if row.get('type') in (1, 3) and row.get('groupId'):
                        candidates[row['groupId']] = row
            cache[room] = [(group, self.record_list_pages(
                f'/api/v1/room/record-summaries/{group}/records', {}, validate=False)) for group in candidates]
            self._record_room_samples = cache
        return cache[room]

    def prepare_record_list(self, spec, query):
        scope = spec['record_source']
        candidates = []
        samples = self.configured_record_samples(scope)
        assert samples, (f'前置关联失败：recordScope={scope}的配置会议室摘要查询为空，无法提取groupId；'
                         '这不等于后台没有录制任务，请核查摘要查询条件、数据源及会议日志关联')
        for group, rows in samples:
            completed = [r for r in rows if r.get('status') == 6 and r.get('recordScope') == scope
                         and type(r.get('userId')) is int and (r['userId'] == 0 if scope == 1 else r['userId'] > 0)]
            if completed:
                candidates.append((group, rows))
        assert candidates, f'前置关联失败：摘要已返回，但未匹配到recordScope={scope}的已完成文件；请核查任务与文件关联'
        if spec.get('record_pagination'):
            combined = list(candidates)
            if not any(len(rows) >= 2 and all(r.get('status') == 6 for r in rows) for _, rows in combined):
                combined.extend(self.configured_record_samples(2))
            candidates = [(g, rows) for g, rows in combined if len(rows) >= 2
                          and all(r.get('status') == 6 for r in rows)]
            if not candidates:
                pytest.skip('ENVIRONMENT: 同一groupId下不足两条稳定的已完成记录，分页覆盖未完成')
        group, baseline = max(candidates, key=lambda pair: len(pair[1]))
        self.values.update(v440_record_group=group, v440_record_baseline=baseline)
        allure.attach(json.dumps({'groupId': group, 'recordScope': scope, 'records': baseline}, ensure_ascii=False, indent=2),
                      '动态录制样本及完整基线', allure.attachment_type.JSON)

    def verify_record_links(self, response, fields, dual_stack=False):
        completed = [r for r in response['data']['records'] if r['status'] == 6]
        assert completed, '没有可验证地址的已完成记录'
        if dual_stack:
            import ipaddress
            def versions(value):
                result = set()
                for url in split_urls(value):
                    try:
                        result.add(ipaddress.ip_address(urlsplit(url).hostname).version)
                    except ValueError:
                        pass
                return result
            completed = [r for r in completed if all(versions(r[f]) == {4, 6} for f in fields)]
            if not completed:
                pytest.skip('ENVIRONMENT: 未取得真实IPv4/IPv6双栈地址，双栈访问未覆盖')
        row = completed[0]
        allure.attach(json.dumps({'groupId': self.values['v440_record_group'], 'recordId': row['recordId'],
                                  'fileId': row['fileId'], 'userId': row['userId'], 'fields': fields}, ensure_ascii=False),
                      '媒体地址关联记录', allure.attachment_type.JSON)
        for field in fields:
            with allure.step('下载地址检查' if field == 'playUrl' else '播放地址检查'):
                for url in split_urls(row[field]):
                    probe_url(url)

    def verify_record_md5(self, path):
        baseline = self.record_list_pages(path, {})
        expected = md5_map(baseline)
        assert expected, '没有已完成文件用于MD5一致性校验'
        evidence = []
        for query in ({'status': 6}, {'recordScope': 1, 'status': 6},
                      {'recordScope': 2, 'status': 6}, {'pageSize': 1}):
            rows = self.record_list_pages(path, query)
            actual = md5_map(rows)
            allowed = md5_map([r for r in baseline if (not query.get('recordScope') or r['recordScope'] == query['recordScope'])])
            for key in actual.keys() & allowed.keys():
                assert actual[key] == allowed[key], f'fileId={key}跨查询md5不一致'
            evidence.append({'query': query, 'expected': allowed, 'actual': actual})
        latest = md5_map(self.record_list_pages(path, {}))
        for key in latest.keys() & expected.keys():
            assert latest[key] == expected[key], f'fileId={key}重复查询md5变化'
        allure.attach(json.dumps(evidence, ensure_ascii=False, indent=2), '同文件MD5跨查询对照（未下载整文件）', allure.attachment_type.JSON)
        if latest.keys() != expected.keys():
            pytest.skip('ENVIRONMENT: 文件集合变化，MD5集合比较未完成')
        for item in evidence:
            assert item['actual'] == item['expected'], '筛选或分页遗漏文件的MD5'

    def select_record_type_sample(self, kind):
        key='record_summary_room_id_type'+str(kind)
        seen=set()

        def verify_room(raw, source):
            if raw is None or str(raw).strip()=='':return False
            value=str(raw).strip()
            assert value.isdigit() and int(value)>0,source+'必须为正整数，不能发送未解析变量'
            room=int(value)
            if room in seen:return False
            seen.add(room)
            allure.attach(json.dumps({'source':source,'roomId':room,'type':kind},ensure_ascii=False),
                          '参数来源',allure.attachment_type.JSON)
            response=self.pages('GET','/api/v1/room/record-summaries/room',{'roomId':room,'type':kind})
            if not response['data']['records']:return False
            for row in response['data']['records']:
                assert str(row['roomId'])==str(room) and row['type']==kind
                assert row.get('groupId') and type(row.get('durationSeconds')) is int
            self.values[key]=room
            if hasattr(self.client,'extract_dict'):self.client.extract_dict[key]=room
            return True

        with allure.step('优先复用前置提取；无样本时按录制用户动态发现并反查'):
            for source,raw in (
                ('R04_003前置提取：'+key,self.values.get(key)),
                ('共享提取值：'+key,getattr(self.client,'extract_dict',{}).get(key)),
                ('config.ini [record] room_id',self.config.get('record','room_id','')),
                ('config.ini [ces440] single_user_record_room_id',self.config.get('ces440','single_user_record_room_id',''))):
                if verify_room(raw,source):return
            raw=self.values.get('control_authorized_user_1') or self.config.get('control','authorized_user_1','')
            if raw is not None and str(raw).strip():
                user=str(raw).strip()
                assert user.isdigit() and int(user)>0,'录制查询用户ID必须为正整数'
                response=self.pages('GET','/api/v1/room/record-summaries',{'userId':int(user),'onlyCreated':True})
                for row in response['data']['records']:
                    if row.get('type')!=kind:continue
                    assert str(row.get('creatorUserId'))==user,'onlyCreated查询返回了其他用户的摘要'
                    if verify_room(row['roomId'],'录制用户'+user+'创建的摘要动态提取'):return
            pytest.skip('ENVIRONMENT: 前置提取、配置会议室及录制用户摘要均未取得type='+str(kind)+'样本')

    def run(self, case):
        cid = case[CASE_ID]
        spec = self.specs[cid]
        if spec.get('revision_assertions'):
            spec=copy.deepcopy(spec)
            spec['assertions']=spec['revision_assertions'].get(getattr(self,'protocol_version','4.40.1'),{'$.code':{'op':'rejected'}})
        if getattr(self, 'protocol_version', '4.40.1') == '4.40.0':
            spec = copy.deepcopy(spec)
            if spec.get('record_contract'):
                spec['record_contract'] = False
                spec['assertions'] = {'$.code':'0','$.msg':'contains:SUCCESS','$.data.records':{'op':'type','value':'array'}}
                if isinstance(spec.get('request'), dict) and spec['request'].get('status') in (3,4):
                    spec['request']['status'] = {3:1,4:2}[spec['request']['status']]
        case = copy.deepcopy(case)
        if "assertions" in spec:
            case[RESP_ASSERT] = spec["assertions"]
        if "extract" in spec:
            case[EXTRACT_RULES] = spec["extract"]
        for key in {**case.get(EXTRACT_RULES, {}), **spec.get('extra_extract', {})}:
            self.values.pop(key, None)
            if hasattr(self.client, 'extract_dict'):
                self.client.extract_dict.pop(key, None)
        self.results[cid] = "failed"
        try:
            if self.root_restore_failed:
                pytest.skip("RESTORE: root restore failed; subsequent writes stopped")
            for dep in spec.get("depends", []):
                if self.results.get(dep) != "passed":
                    pytest.skip(f"DEPENDENCY: {dep} = {self.results.get(dep, 'not executed')}")
            if spec.get('depends'):
                with allure.step('前置依赖检查'):
                    allure.attach(json.dumps({dep: self.results[dep] for dep in spec['depends']}, ensure_ascii=False, indent=2), '前置用例结果', allure.attachment_type.JSON)
            if spec.get("blocked"):
                pytest.skip("CONTRACT/ENVIRONMENT: " + spec["blocked"])
            for k, v in spec.get("seed", {}).items():
                self.values[k] = resolve(v, self.values)
            if cid.startswith('MC09_') and 'v440_control_' in json.dumps({'case':case,'spec':spec}):
                from common.online_fixture import bind_control
                bind_control(self)
            if spec.get('controlled_delete'):
                from common.execution_gates import select_disposable_case
                select_disposable_case(self,cid)
            if spec.get('coverage_action'):
                from common.api_coverage import Coverage
                Coverage(self).run(case, spec)
                self.results[cid] = 'passed'
                return
            if spec.get('record_type_config'):
                self.select_record_type_sample(spec['record_type_config'])
                self.results[cid]='passed';return
            if spec.get('department_action'):
                from common.department_contract import DepartmentContract
                DepartmentContract(self).run(case, spec)
                self.results[cid] = 'passed'
                return
            if spec.get('prepare_update_departments'):
                from common.api_coverage import Coverage
                c = Coverage(self)
                roots = [r for r in c.pages('/api/v1/department/list',{}) if r.get('parentDepartId') == 0]
                assert len(roots)==1
                for tag in ('a','b'):
                    data=c.ok(c.call('/api/v1/department/add',{'parentDepartId':roots[0]['departId'],
                        'departName':'UPDATE_'+cid+'_'+tag+'_'+self.values['v440_run']}))
                    self.values['v440_update_org_'+tag]=data['departId']
            for action in spec.get("setup", []):
                self.run_setup(action)
            if spec.get("select_department_pair"):
                self.select_department_pair()
            snapshots = {}
            for snapshot in spec.get('snapshots', []):
                probe = resolve(snapshot, self.values)
                body = self.pages(probe['method'], probe['path'], probe.get('data', {}))
                for name, rule in probe['extract'].items():
                    value = at(body, rule)
                    assert value is not MISSING, f"snapshot missing: {name}"
                    snapshots[name] = value
            if snapshots:
                self.values.update(snapshots)
            self.snapshot_auth_sets(spec.get("auth_set_snapshots", []))
            full_auth_before = None
            if spec.get('full_authorization_check'):
                from common.api_coverage import Coverage
                coverage=Coverage(self)
                full_auth_baseline=coverage.inherent_auth()
                full_auth_before={'target':coverage.auth(self.values['v440_room_id']),
                                  'other':coverage.auth(self.values['v440_other_room_id'])}
                coverage.attach(full_auth_before,'清权前会议完整授权名单')
            if 'record_source' in spec:
                self.prepare_record_list(spec, spec.get('request', case[REQ_DATA]))
            elif spec.get('task_source'):
                self.prepare_record_list({'record_source':spec['task_source']},{})
                self.values['record_summary_record_group_id']=self.values['v440_record_group']
            elif spec.get("record_baseline"):
                candidates = self.values.get("v440_record_candidates", [])
                samples = []
                for candidate in candidates:
                    if candidate.get("type") not in (1, 3) or candidate.get("durationSeconds", 0) <= 0:
                        continue
                    group = candidate["groupId"]
                    data = self.pages("GET", f"/api/v1/room/record-summaries/{group}/records", {})
                    rows = data["data"]["records"]
                    samples.append((group, rows))
                    if {1, 2}.issubset({r.get("recordScope") for r in rows}):
                        break
                selected = choose_record_group(samples)
                if selected is None:
                    pytest.skip("ENVIRONMENT: candidate groups have no recording files")
                self.values["v440_record_group"] = selected
                self.record_samples = samples
            if spec.get("record_filter") and 'record_source' not in spec:
                filters = resolve(spec.get("request", case[REQ_DATA]), self.values)
                self.prepare_record_filter(filters)
            try:
                effective_case = copy.deepcopy(case)
                if "request" in spec:
                    effective_case[REQ_DATA] = spec["request"]
                resolved = resolve(effective_case, self.values)
                options = resolve(spec, self.values)
            except KeyError as exc:
                pytest.skip("ENVIRONMENT: " + str(exc))
            method = resolved["请求方法"]
            path = resolved["接口路径"]
            payload = options.get("request", resolved[REQ_DATA])
            if options.get("verification_limit"):
                with allure.step("验证范围说明"):
                    allure.attach(options["verification_limit"], "自动化验证边界", allure.attachment_type.TEXT)
            if options.get("control_guard"):
                dedicated = self.values.get("v440_control_room_id")
                if dedicated == int(self.config.get("control", "room_id", "0")):
                    pytest.skip("ENVIRONMENT: use a dedicated control room, not the legacy shared room")
                username = self.values["v440_control_user_name"]
                users = self.pages("POST", "/api/v1/user/list", {"searchKey": username, "searchType": "1"})
                matches = [u for u in users["data"]["records"] if u.get("userName") == username]
                if len(matches) != 1 or matches[0].get("userId") != self.values["v440_control_user_id"]:
                    pytest.skip("ENVIRONMENT: control_user_id does not match control_user_name; no USER_REMOVE sent")
            if options.get("record_filter"):
                expected = matching_records(self.values["v440_record_baseline"], payload)
                if not expected:
                    pytest.skip("ENVIRONMENT: baseline has no matching state/scope; empty results would not prove filtering")
            if options.get("before"):
                for probe in options["before"]:
                    with allure.step('前置检查：' + probe['path']):
                        response = self.pages(probe["method"], probe["path"], probe.get("data", {})) if probe.get("paginate") else self.send(probe["method"], probe["path"], probe.get("data", {}))
                        try:
                            assertions(response, probe["assert"])
                        except AssertionError as exc:
                            pytest.skip(f"ENVIRONMENT: prerequisite not met: {exc}")
            if options.get("root_update"):
                baseline = self.pages("POST", "/api/v1/department/list", {})
                roots = [r for r in baseline["data"]["records"] if r.get("parentDepartId") == 0]
                if len(roots) != 1 or not roots[0].get("code"):
                    pytest.skip("ENVIRONMENT: existing root with recoverable code required")
                root = roots[0]
                self.root_restore = {"body": {"departName": root["departName"], "code": root["code"]}, "records": baseline["data"]["records"]}
                self.values["v440_root_original_id"] = root["departId"]
            execute = self.pages if options.get("paginate") else self.send
            rejection_checker=None;rejection_before=None
            if options.get('rejection_state_check'):
                from common.api_coverage import Coverage
                rejection_checker=Coverage(self)
                with allure.step('错误参数请求前的目标数据快照'):
                    rejection_before=rejection_checker.rejection_snapshot(payload,options['rejection_state_check'])
            with allure.step('主接口请求'):
                response = execute(method, path, payload, **({} if options.get("paginate") else {"headers": resolved.get(REQ_HEADERS)}))
            if "http_status" in options:
                assert self.last_http_status == options["http_status"], f"HTTP status expected {options['http_status']}, actual {self.last_http_status}"
            if options.get("find"):
                matches = [r for r in response["data"]["records"] if all(r.get(k) == v for k, v in options["find"].items())]
                if not matches:
                    pytest.skip("ENVIRONMENT: target not found across pages")
                assert len(matches) == 1, "ambiguous target; refusing first-item selection"
                response["data"]["records"] = matches
            if options.get("need_records") and not response.get("data", {}).get("records"):
                pytest.skip("ENVIRONMENT: no matching recording sample")
            response_error = None
            with allure.step('响应断言'):
                try:
                    assertions(response, resolved.get(RESP_ASSERT, {}))
                except AssertionError as exc:
                    if not options.get("verify_after_on_failure"):
                        raise
                    response_error = exc
            if options.get('page_contract') and response_error is None:
                self.check_page(response, payload)
            if options.get('protocol_profile') and response_error is None:
                from common.protocol_versions import verify_response
                verify_response(response, options['protocol_profile'])
            if options.get('controlled_delete') and method=='DELETE' and response_error is None:
                assert type(response['data']['deletedCount']) is int and response['data']['deletedCount']==len(payload['groupIds']),'成功删除数量与独立目标不符'
                assert not response['data'].get('failedGroupIds'), '独立删除目标存在失败项'
            if options.get('record_contract') and response_error is None:
                validate_records(response['data']['records'])
                if options.get('record_transient'):
                    count = len(response['data']['records'])
                    allure.attach(json.dumps({'status': payload['status'], 'sample_count': count,
                                              'verification': '已验证返回记录状态' if count else '仅验证查询成功，未取得真实状态样本'}, ensure_ascii=False),
                                  '瞬态任务覆盖说明', allure.attachment_type.JSON)
                if options.get('record_link_fields'):
                    self.verify_record_links(response, options['record_link_fields'], options.get('record_dual_stack', False))
            outputs = {} if response_error else self.extract(
                {**resolved.get(EXTRACT_RULES, {}), **options.get("extra_extract", {})},
                response, options.get("optional_extract", False))
            for record_type in options.get("discover_room_types", []) if response_error is None else []:
                key = f"record_summary_room_id_type{record_type}"
                if key in outputs:
                    continue
                rooms = dict.fromkeys(row['roomId'] for row in response['data']['records'] if row.get('roomId') is not None)
                for room in rooms:
                    queried = self.pages("GET", "/api/v1/room/record-summaries/room", {"roomId": room, "type": record_type})
                    if any(row.get('type') == record_type for row in queried['data']['records']):
                        outputs[key] = room
                        break
            if options.get("record_filter") and not options.get('record_transient') and response_error is None:
                if options.get('record_contract'):
                    all_filtered = self.record_list_pages(path, payload)
                    latest = self.record_list_pages(path, {})
                else:
                    all_filtered = self.pages(method, path, payload)["data"]["records"]
                    latest = self.pages("GET", path, {})["data"]["records"]
                identity = lambda rows: sorted((r.get("recordId", ""), r.get("fileId", ""), r.get("status"), r.get("recordScope")) for r in rows)
                if identity(latest) != identity(self.values["v440_record_baseline"]):
                    pytest.skip("ENVIRONMENT: recording state changed during comparison")
                assert identity(all_filtered) == identity(expected), "filtered set differs from stable baseline"
                actual_page = identity(response['data']['records'])
                assert len(actual_page) == len(set(actual_page)), "duplicate records in requested page"
                assert set(actual_page).issubset(set(identity(expected))), "requested page contains nonmatching records"
                assert response['data']['total'] == len(expected), "filtered total differs from matching baseline"
                current, size = payload.get('pageNumber', 1), payload.get('pageSize', 10)
                assert len(actual_page) == min(size, max(0, len(expected) - (current - 1) * size)), "requested page length incorrect"
            if options.get('record_pagination') and response_error is None:
                rows = self.record_list_pages(path, {'pageSize': 1})
                latest = self.record_list_pages(path, {})
                expected_keys = record_identity(self.values['v440_record_baseline'])
                assert record_identity(latest) == expected_keys, '分页期间基线变化，无法验证完整性'
                assert record_identity(rows) == expected_keys, '分页记录遗漏或重复'
                allure.attach(json.dumps({'baseline_keys': expected_keys, 'actual_keys': record_identity(rows), 'pageSize': 1}, ensure_ascii=False),
                              '分页完整性证据', allure.attachment_type.JSON)
            if options.get('record_md5_consistency') and response_error is None:
                self.verify_record_md5(path)
            verification_errors = []
            if rejection_checker is not None:
                with allure.step('参数拒绝后目标数据及副作用反查'):
                    try:
                        after=rejection_checker.rejection_snapshot(payload,options['rejection_state_check'])
                        rejection_checker.verify_rejection_snapshot(rejection_before,after,options['rejection_state_check'])
                    except AssertionError as exc:
                        verification_errors.append(str(exc))
            for probe in options.get("after", []):
                with allure.step("结果验证：" + probe["path"]):
                    try:
                        self.verify_probe(probe)
                    except AssertionError as exc:
                        if not options.get("verify_after_on_failure"):
                            raise
                        verification_errors.append(f"{probe['path']}: {exc}")
            try:
                self.verify_auth_sets(options.get("auth_set_checks", []))
            except AssertionError as exc:
                if not options.get("verify_after_on_failure"):
                    raise
                verification_errors.append(f"授权集合: {exc}")
            if options.get("root_update"):
                current = self.pages("POST", "/api/v1/department/list", {})
                assertions(current, {"$.data.records": {"op": "includes", "match": {"$.departId": self.values["v440_root_original_id"], "$.code": payload["code"], "$.departName": payload["departName"]}}})
            if options.get("pending"):
                pytest.skip("CONTRACT: observed response and side effects; " + options["pending"])
            if response_error or verification_errors:
                details = []
                if response_error:
                    details.append("响应断言失败: " + str(response_error))
                details.extend("副作用反查失败: " + item for item in verification_errors)
                raise AssertionError("; ".join(details)) from response_error
            self.values.update(outputs)
            if full_auth_before is not None:
                after={'target':coverage.auth(self.values['v440_room_id']),
                       'other':coverage.auth(self.values['v440_other_room_id'])}
                coverage.attach(after,'清权后会议完整授权名单')
                assert after['target']==full_auth_baseline,'整室清权后仍有业务授权用户或系统基线被误改'
                assert after['other']==full_auth_before['other'],'整室清权误改其他会议权限'
            if hasattr(self.client, 'extract_dict'):
                self.client.extract_dict.update(outputs)
            if outputs:
                with allure.step('提取值（断言通过后发布）'):
                    allure.attach(json.dumps(outputs, ensure_ascii=False, indent=2), '提取值', allure.attachment_type.JSON)
            self.results[cid] = "passed"
        except pytest.skip.Exception:
            self.results[cid] = "skipped"
            raise
        finally:
            if spec.get("root_update") and self.root_restore:
                with allure.step("always restore root and verify relationships"):
                    try:
                        self.restore_root()
                    except Exception:
                        self.root_restore_failed = True
                        self.results[cid] = "failed"
                        raise

    @staticmethod
    def check_page(response, payload):
        data = response['data']
        assertions(response, {'$.data.total': {'op': 'type', 'value': 'integer'},
                              '$.data.current': {'op': 'type', 'value': 'integer'},
                              '$.data.size': {'op': 'type', 'value': 'integer'},
                              '$.data.pages': {'op': 'type', 'value': 'integer'},
                              '$.data.records': {'op': 'type', 'value': 'array'}})
        page, size = payload.get('pageNumber', 1), payload.get('pageSize', 10)
        assert data['current'] == page and data['size'] == size, 'returned pagination differs from request'
        assert data['total'] >= 0 and data['pages'] == (data['total'] + size - 1) // size, 'invalid pagination total/pages'
        assert len(data['records']) == min(size, max(0, data['total'] - (page - 1) * size)), 'page record count does not match total'
