#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""运行期数据采集与运行后清理。

埋点（record）默认静默：只有设置了 `CES_CLEANUP_LEDGER` 环境变量（或配置项
`[cleanup] ledger`）时才工作，未设置时 `record()` 立即返回，因此框架在本机的
既有行为与输出完全不变。

单独使用：

    python -m common.cleanup --mode snapshot            # 运行前：落全量快照
    python -m common.cleanup --mode apply --dry-run     # 运行后：只看将删除清单
    python -m common.cleanup --mode apply               # 运行后：实际清理

清理范围严格限定在"本轮新建"：埋点记录的创建动作是精确来源；快照差集只用于发现
埋点未覆盖的隐式创建，默认只报告不删除（见 `--delete-diff`）。
"""

import argparse
import copy
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import jsonpath
import requests

from common.auth import create_auth
from common.config_util import config_util

ROOT = Path(__file__).resolve().parents[1]
RULES_PATH = ROOT / "data" / "cleanup_rules.json"

DEFAULT_LEDGER = "reports/cleanup-ledger.jsonl"
DEFAULT_SNAPSHOT = "reports/cleanup-snapshot.json"
DEFAULT_REPORT = "reports/清理报告.md"

TOKEN = re.compile(r"\{([^{}]+)\}")


# ------------------------------------------------------------------ 规则与开关
_rules_cache = None
_create_index_cache = None


def rules():
    global _rules_cache
    if _rules_cache is None:
        _rules_cache = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    return _rules_cache


def _create_index():
    """归一化创建路径 -> 资源名。用于埋点时快速判定是否与清理相关。"""
    global _create_index_cache
    if _create_index_cache is None:
        index = {}
        for name, spec in rules()["resources"].items():
            for path in spec.get("create", []):
                index[_normalize_path(path)] = name
        _create_index_cache = index
    return _create_index_cache


_ledger_state = _UNSET = object()


def ledger_path():
    """埋点输出路径；返回 None 表示埋点关闭。

    只解析一次，且绕开 `config_util.get()` —— 后者在配置项缺失时会打 WARNING，
    挂在每个请求上会把日志刷满，就有了可观测的行为变化。
    """
    global _ledger_state
    if _ledger_state is _UNSET:
        value = os.environ.get("CES_CLEANUP_LEDGER")
        if not value:
            parser = getattr(config_util, "config", None)
            value = parser.get("cleanup", "ledger", fallback="") if parser is not None else ""
        _ledger_state = Path(value) if value else False
    return _ledger_state or None


def _normalize_path(url):
    if not url:
        return ""
    if url.startswith("http"):
        return urlsplit(url).path
    return url.split("?")[0]


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------- 埋点
def _collect_values(node, field, found):
    """递归收集 node 中所有 field 的值（创建请求体里可能嵌着批量数组）。"""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == field and not isinstance(value, (dict, list)):
                if value not in (None, ""):
                    found.append(value)
            else:
                _collect_values(value, field, found)
    elif isinstance(node, list):
        for item in node:
            _collect_values(item, field, found)


def _ids_from_response(body, id_paths):
    found = []
    for path in id_paths:
        try:
            matched = jsonpath.jsonpath(body, path)
        except Exception:
            matched = None
        if not matched:
            continue
        for item in matched:
            if item not in (None, "", False) and item not in found:
                found.append(item)
    return found


def record(method, path, body, response):
    """请求层埋点。

    `response` 可以是 `requests.Response`，也可以是已解析的 dict —— 只有确认这个
    路径是创建接口且埋点已开启时才会去解析响应体，不给普通请求增加开销。

    任何异常都吞掉，绝不影响用例执行。
    """
    try:
        resource = _create_index().get(_normalize_path(path))
        if resource is None:
            return
        target = ledger_path()
        if target is None:
            return

        if hasattr(response, "json"):
            try:
                response_body = response.json()
            except Exception:
                return
        else:
            response_body = response

        spec = rules()["resources"][resource]
        # batchAddRoomInfo 这类批量接口的请求体是 JSON 数组，不能只认 dict
        payload = body if isinstance(body, (dict, list)) else {}

        # key 优先取响应：user/addBatch 的请求体里 userName 只是前缀（`hzk` + number=50
        # 会生成 hzk00..hzk49），真实名字只在响应里。取不到才退回请求体。
        keys = _ids_from_response(response_body, spec.get("key_paths", []))
        if not keys:
            _collect_values(payload, spec.get("key_field", ""), keys)
        ids = _ids_from_response(response_body, spec.get("id_paths", []))
        code = None
        if isinstance(response_body, dict):
            code = response_body.get("code")
        if code is None and not ids and not keys:
            return

        entry = {
            "ts": _now(),
            "resource": resource,
            "method": str(method).upper(),
            "path": _normalize_path(path),
            "code": None if code is None else str(code),
            "keys": keys,
            "ids": ids,
            "create_body": payload,
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass


# ------------------------------------------------------------------- HTTP 客户端
class _ApiError(Exception):
    """接口返回非成功码。必须显式抛出：一旦认证失效，吞掉错误会写出一份空快照，
    之后的对账就会得出"全部都是新增"这种完全错误的结论。"""


class _Client:
    """清理专用轻量客户端：复用框架的 base_url / timeout / 统一鉴权。"""

    def __init__(self):
        self.base_url = config_util.get("api", "base_url", "").rstrip("/")
        self.timeout = config_util.getint("api", "timeout", 30)
        self.session = requests.Session()

    def call(self, method, path, payload=None, params=None):
        method = str(method).upper()
        url = path if path.startswith("http") else self.base_url + path
        headers = {
            "Authorization": create_auth(),
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Content-Language": "zh-CN",
            "Content-Type": "application/json",
        }
        query, body = params, payload
        if isinstance(payload, dict) and payload.get("$request") is True:
            query = payload.get("query")
            body = payload.get("body")

        kwargs = {"headers": headers, "verify": False, "timeout": self.timeout}
        if query:
            kwargs["params"] = query
        if method == "GET":
            kwargs["params"] = kwargs.get("params") or payload
        elif method in {"DELETE", "PATCH", "OPTIONS"}:
            if body is not None:
                kwargs["data"] = json.dumps(body, ensure_ascii=False)
        elif body is not None:
            kwargs["json"] = body

        response = self.session.request(method, url, **kwargs)
        try:
            return response.status_code, response.json()
        except ValueError:
            return response.status_code, {"code": str(response.status_code), "msg": response.text[:200]}

    def pages(self, method, path, payload, records_path, page_size=100, limit=200):
        """分页拉全量。复用 ces440.Runtime._pages 的分页约定。"""
        rows = []
        for page in range(1, limit + 1):
            request_payload = copy.deepcopy(payload) if isinstance(payload, dict) else {}
            request_payload.update(pageNumber=page, pageSize=page_size)
            status, body = self.call(method, path, request_payload)
            if status >= 400 or str(body.get("code")) != "0":
                raise _ApiError(f"{method} {path} -> HTTP {status} code={body.get('code')} msg={body.get('msg')}")
            batch = jsonpath.jsonpath(body, records_path)
            batch = batch[0] if batch and isinstance(batch[0], list) else (batch or [])
            rows.extend(batch)
            if not batch:
                break
            data = body.get("data") if isinstance(body.get("data"), dict) else {}
            pages = data.get("pages")
            total = data.get("total")
            if pages is not None and page >= pages:
                break
            if total is not None and len(rows) >= total:
                break
        return rows

    def list_all(self, name):
        """按 snapshot 配置拉取某类资源的全部记录。"""
        spec = rules()["snapshot"][name]
        return self.pages(
            spec["method"],
            spec["path"],
            spec.get("body", {}),
            spec["records_path"],
            spec.get("page_size", 100),
        )


def _stable_rows(client, name, id_field, attempts=3, delay=1.0):
    """重复分页拉取并取并集，压掉服务端列表的抖动。

    实测：一次 122 条会议室的查询漏回了已存在的 roomId 10034，几分钟后重查它一直在，
    快照集合两边完全一致。分页是按 pageNumber/pageSize 逐页取的，服务端排序一旦不稳定
    （同一批数据里存在并列的排序键），边缘记录就会在两页之间被跳过或重复。

    对账判据是"有没有少"，漏回一条就误报一次误删 —— 而误报的告警比没有告警更糟，
    用户很快就不看了。所以先取并集：真存在的记录总会被某一次读到，真被删掉的读几次也不会有。
    两次连续读到相同的集合就停，抖动没出现时不额外增加请求。
    """
    merged, previous = {}, None
    for attempt in range(attempts):
        rows = client.list_all(name)
        ids = set()
        for record in rows:
            if isinstance(record, dict) and record.get(id_field) is not None:
                key = str(record[id_field])
                merged[key] = record
                ids.add(key)
        if previous is not None and ids == previous:
            break
        previous = ids
        if attempt + 1 < attempts:
            time.sleep(delay)
    return merged


# --------------------------------------------------------------------- 快照
def snapshot(path=DEFAULT_SNAPSHOT):
    client = _Client()
    payload = {"ts": _now(), "base_url": client.base_url, "resources": {}}

    errors = {}
    for name in rules()["snapshot"]:
        if name.startswith("_"):
            continue
        try:
            records = client.list_all(name)
        except Exception as exc:
            errors[name] = str(exc)
            print(f"[snapshot] !! {name} 拉取失败: {exc}")
            records = []
        payload["resources"][name] = records
        print(f"[snapshot] {name}: {len(records)} 条")

    root_spec = rules()["root_org"]
    try:
        _, body = client.call(root_spec["method"], root_spec["path"], root_spec.get("body", {}))
        if str(body.get("code")) != "0":
            raise _ApiError(f"code={body.get('code')} msg={body.get('msg')}")
        name = jsonpath.jsonpath(body, root_spec["name_path"])
        code = jsonpath.jsonpath(body, root_spec["code_path"])
        payload["root_org"] = {
            "departName": name[0] if name else None,
            "code": code[0] if code else None,
        }
    except Exception as exc:
        errors["root_org"] = str(exc)
        print(f"[snapshot] !! 根组织快照失败: {exc}")
        payload["root_org"] = {}

    payload["errors"] = errors
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    if errors:
        print(f"[snapshot] !! 快照不完整，{len(errors)} 项失败：{sorted(errors)}")
        print(f"[snapshot] !! 残留对账将跳过这些资源，请先确认认证信息与接口可用性")
    print(f"[snapshot] 已写入 {target}")
    return payload


# ------------------------------------------------------------------ 目标构建
def _load_ledger(path):
    target = Path(path)
    if not target.exists():
        return []
    entries = []
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except Exception:
            continue
    return entries


def _dedupe(values):
    result = []
    for value in values:
        if value not in (None, "") and value not in result:
            result.append(value)
    return result


def _body_fingerprint(body):
    try:
        return "body:" + json.dumps(body, ensure_ascii=False, sort_keys=True, default=str)
    except Exception:
        return "body:?"


def _build_targets(entries):
    """把埋点条目折叠成"每类资源一组待删目标"。

    同一 key 可能被多次创建/修改（用例会重复建同名对象），后写的 create_body 更新，
    ids 取并集，保证回放删除时用的是最后那套字段。
    """
    targets = {}
    for entry in entries:
        if str(entry.get("code")) != "0":
            continue  # 创建失败的不删
        resource = entry.get("resource")
        keys = _dedupe(entry.get("keys") or [])
        ids = _dedupe(entry.get("ids") or [])
        if not keys and not ids:
            continue
        # 没有 key 时按创建请求体分桶，而不是按第一个 id —— 批量接口一次创建多个对象，
        # 按 id 分桶会把一次创建拆成多个目标，每个都回放整份 body，重复删除同一批。
        primary = keys[0] if keys else (ids[0] if ids else _body_fingerprint(entry.get("create_body")))
        bucket = targets.setdefault(resource, {})
        item = bucket.setdefault(str(primary), {"resource": resource, "key": primary, "keys": keys, "ids": ids,
                                                "create_body": entry.get("create_body") or {}})
        item["ids"] = _dedupe(item["ids"] + ids)
        item["keys"] = _dedupe(item["keys"] + keys)
        item["create_body"] = entry.get("create_body") or item["create_body"]
    return targets


class _Unresolvable(Exception):
    """删除请求里的占位符取不到值。宁可跳过并上报，也不发一个字段是空串的删除请求。"""


def _substitute(node, target):
    """替换占位符：{id} / {key} / {create_body.a.b}"""
    def resolve(name):
        if name == "id":
            if target["ids"]:
                return target["ids"][0]
            # id 没从响应里取到时退回 key —— 会议室/部门的 key_field 本身就是 roomId/departId
            key = target.get("key")
            return key if key and not str(key).startswith("body:") else None
        if name == "key":
            return target.get("key")
        if name.startswith("create_body."):
            current = target.get("create_body") or {}
            for part in name.split(".")[1:]:
                if isinstance(current, dict) and part in current:
                    current = current[part]
                else:
                    return None
            return current
        body = target.get("create_body") or {}
        return body.get(name, target.get("key"))

    if isinstance(node, dict):
        return {key: _substitute(value, target) for key, value in node.items()}
    if isinstance(node, list):
        return [_substitute(item, target) for item in node]
    if isinstance(node, str):
        def replace(match):
            value = resolve(match.group(1))
            if value in (None, ""):
                raise _Unresolvable(f"占位符 {{{match.group(1)}}} 取不到值")
            return str(value)
        return TOKEN.sub(replace, node)
    return node


def _delete_request(resource, target):
    """构造删除请求，返回 (method, path, body, params)。

    `third_department` 的 code 走 query、其余资源走 body —— 这是实测结论，不是风格选择：
    用 body 或 `$request` 信封传那个 code 会得到 9006 Missing parameter。
    """
    spec = rules()["resources"][resource]["delete"]
    if spec.get("body_from") == "create_request":
        body = copy.deepcopy(target.get("create_body") or {})
        if not body:
            raise _Unresolvable("回放创建请求体为空，无法构造删除请求")
        return spec["method"], spec["path"], body, None
    if "query" in spec:
        return spec["method"], spec["path"], None, _substitute(copy.deepcopy(spec["query"]), target)
    return spec["method"], spec["path"], _substitute(copy.deepcopy(spec.get("body", {})), target), None


def _expand(resource, targets):
    """把一次创建产生的多个对象拆成多次删除。

    两种泄漏都靠这里堵住，否则都是"静默只删一个"：
      - `batchAddRoomInfo` 一次建 2 个会议室只回一个响应 -> `{id}` 只取第一个
      - `user/addBatch` 一次生成 50 个用户 -> `{key}` 只取第一个（741 个用户里只会删掉十几个）
    回放创建请求体的资源不拆 —— body 里自带那一批，拆开反而重复回放。
    """
    spec = rules()["resources"][resource]["delete"]
    if spec.get("body_from") == "create_request":
        return targets
    blob = json.dumps(spec, ensure_ascii=False)
    by_id, by_key = "{id}" in blob, "{key}" in blob
    if not by_id and not by_key:
        return targets

    expanded = []
    for target in targets:
        if by_id and len(target["ids"]) > 1:
            for single in target["ids"]:
                clone = dict(target)
                clone["ids"] = [single]
                clone["key"] = single
                expanded.append(clone)
        elif by_key and len(target["keys"]) > 1:
            for single in target["keys"]:
                clone = dict(target)
                clone["key"] = single
                expanded.append(clone)
        else:
            expanded.append(target)
    return expanded


def _depth_order(client, resource, targets):
    """层级资源按深度倒序（叶子先删）。拿不到层级信息时保持原顺序。"""
    rule = rules().get("hierarchical", {}).get(resource)
    if not rule:
        return targets
    try:
        records = client.list_all("department")
    except Exception:
        return targets

    parent_of, id_of_code = {}, {}
    for record in records:
        if not isinstance(record, dict):
            continue
        depart_id = record.get(rule["id_field"])
        parent_of[depart_id] = record.get(rule["parent_field"])
        if record.get("code") is not None:
            id_of_code[str(record["code"])] = depart_id

    def depth(target):
        anchor = None
        if target["ids"]:
            anchor = target["ids"][0]
        elif rule.get("key_field") == "code" and target.get("key") is not None:
            anchor = id_of_code.get(str(target["key"]))
        if anchor is None:
            return 0
        level, seen = 0, set()
        while anchor in parent_of and anchor not in seen:
            seen.add(anchor)
            anchor = parent_of[anchor]
            level += 1
            if level > 64:
                break
        return level

    return sorted(targets, key=depth, reverse=True)


# --------------------------------------------------------------------- 清理
def _classify(resource, status, body):
    """把删除响应分成 ok / gone / protected / fail。

    `gone` 必须当成成功：department/delete 会级联删掉子部门，之后子部门再删就是
    1013 组织不存在；把它当失败会白白重试 5 轮，最后误报成残留。

    `protected` 是平台按设计拒绝删除（如 1026 不能操作系统用户 admin/recordclient）。
    这类目标本来就不该由测试清理，归到残留里会让每次运行都报一次假警，
    久了就没人看这个告警了，所以单独分一档：报告里照实列出，但不影响退出码。
    """
    if status >= 400:
        return "fail"
    code = str(body.get("code"))
    if code == "0":
        return "ok"
    spec = rules()["resources"][resource]
    if code in {str(c) for c in spec.get("already_gone_codes", [])}:
        return "gone"
    if code in {str(c) for c in spec.get("protected_codes", [])}:
        return "protected"
    return "fail"


def apply(dry_run=False, ledger=DEFAULT_LEDGER, snapshot_path=DEFAULT_SNAPSHOT,
          report_path=DEFAULT_REPORT, delete_diff=False):
    client = _Client()
    entries = _load_ledger(ledger)
    targets = _build_targets(entries)

    if not entries:
        print(f"[cleanup] 埋点文件 {ledger} 为空或不存在，无待清理目标。")

    order = [name for name in rules()["delete_order"] if name in targets]
    extra = [name for name in targets if name not in order]
    order.extend(sorted(extra))

    summary, detail, residue, protected_items = [], [], [], []
    # 本轮实际发出过删除请求的标识（id + key），对账时用来区分"我们删的"和"别人删的"。
    # 失败的目标也要收进来：请求已经发出去了，对象没了就有可能是我们删的，宁可告警。
    attempted = {}
    for resource in order:
        items = _expand(resource, list(targets[resource].values()))
        items = _depth_order(client, resource, items)
        bucket = attempted.setdefault(resource, set())
        for target in items:
            bucket.update(str(v) for v in list(target.get("ids") or []) + list(target.get("keys") or [])
                          if v not in (None, ""))
        pending = items
        reasons = {}  # 只在最终仍失败时上报，中间轮次的失败属于正常的级联等待
        for round_no in range(1, rules().get("max_rounds", 5) + 1):
            if not pending:
                break
            next_round, progressed = [], 0
            for target in pending:
                try:
                    method, path, payload, params = _delete_request(resource, target)
                except _Unresolvable as exc:
                    progressed += 1  # 不重试，但算作已处理，避免它挡住后面的轮次
                    reasons[(resource, target["key"])] = f"SKIP {exc}"
                    detail.append((resource, target["key"], f"SKIP {exc}", "-", "-", None))
                    continue
                if dry_run:
                    detail.append((resource, target["key"], "DRY-RUN", method, path,
                                   params or payload))
                    progressed += 1
                    continue
                try:
                    status, body = client.call(method, path, payload, params)
                except Exception as exc:
                    next_round.append(target)
                    reasons[(resource, target["key"])] = f"EXCEPTION {exc}"
                    detail.append((resource, target["key"], f"EXCEPTION {exc}", method, path, payload))
                    continue
                verdict = _classify(resource, status, body)
                if verdict in {"ok", "gone"}:
                    progressed += 1
                    reasons.pop((resource, target["key"]), None)
                    detail.append((resource, target["key"],
                                   "OK" if verdict == "ok" else f"OK(已不存在 code={body.get('code')})",
                                   method, path, params or payload))
                elif verdict == "protected":
                    # 平台拒绝删除，重试也没用。归入受保护档，不参与残留判定。
                    progressed += 1
                    reasons.pop((resource, target["key"]), None)
                    protected_items.append(
                        (resource, target["key"],
                         f"code={body.get('code')} {str(body.get('msg'))[:80]}"))
                    detail.append((resource, target["key"],
                                   f"受保护(平台拒绝删除 code={body.get('code')})",
                                   method, path, params or payload))
                else:
                    next_round.append(target)
                    reasons[(resource, target["key"])] = (
                        f"HTTP {status} code={body.get('code')} msg={str(body.get('msg'))[:80]}")
                    detail.append((resource, target["key"],
                                   f"FAIL http={status} code={body.get('code')} msg={str(body.get('msg'))[:80]}",
                                   method, path, params or payload))
            print(f"[cleanup] {resource} 第{round_no}轮: 成功 {progressed}/{len(pending)}")
            pending = next_round
            if progressed == 0:
                break
        for target in pending:
            residue.append((resource, target["key"],
                            reasons.get((resource, target["key"]), "未处理")))
        ok = sum(1 for item in detail if item[0] == resource and item[2].startswith("OK"))
        summary.append({"resource": resource, "total": len(items), "deleted": ok,
                        "protected": sum(1 for p in protected_items if p[0] == resource),
                        "residue": len(pending) if not dry_run else 0,
                        "residue_keys": [t["key"] for t in pending]})

    diff = _snapshot_diff(client, snapshot_path, attempted)
    root_warning = _root_org_warning(client, snapshot_path)
    _write_report(report_path, summary, detail, residue, protected_items,
                  diff, root_warning, dry_run, delete_diff)
    _print_summary(summary, diff, root_warning, dry_run, report_path)

    if dry_run:
        return 0
    # 有残留要报，但误删了运行前的数据更严重，两者都让退出码非 0。
    # vanished（本轮没删过却消失）不算 —— 那是环境里别人干的，不该由本程序背这个退出码。
    if any(item["residue"] for item in summary):
        return 1
    if any(info.get("lost") for info in diff.values()):
        return 1
    return 0


def _snapshot_diff(client, snapshot_path, attempted=None):
    """清理后与运行前快照对账。返回每类资源新增/减少的条数。

    "运行前存在、跑完后不见了"分两种，必须分开看，否则这道安全信号会被噪声淹没：

      lost    —— 消失的对象**是本轮的删除目标**。清理真的删到了不属于本轮的东西，
                 这是最严重的情况，必须告警并让退出码非 0。
      vanished—— 消失的对象本轮**从未尝试删除**。既然没对它发过删除请求，清理就不可能
                 删掉它，只能是外部并发变更或服务端列表抖动。照实写进报告，但不报误删、
                 不影响退出码：为不是自己做的事每次运行都报一次警，用户很快就会无视告警。
    """
    target = Path(snapshot_path)
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        before = data.get("resources", {})
        broken = set(data.get("errors") or {})
    except Exception:
        return {}

    attempted = attempted or {}
    result = {}
    for name, spec in rules()["snapshot"].items():
        if name.startswith("_"):
            continue
        if name in broken:
            result[name] = {"before": 0, "after": 0, "new": [], "lost": [], "vanished": [],
                            "skipped": "运行前快照失败，无法对账"}
            continue
        id_field = rules().get("hierarchical", {}).get(name, {}).get("id_field")
        if name == "room":
            id_field = "roomId"
        elif name == "user":
            id_field = "userId"
        if not id_field:
            continue
        before_records = [r for r in before.get(name, []) if isinstance(r, dict)]
        try:
            after = _stable_rows(client, name, id_field)
        except Exception as exc:
            result[name] = {"before": len(before_records), "after": 0, "new": [],
                            "lost": [], "vanished": [],
                            "skipped": f"清理后查询失败：{exc}"}
            continue

        before_ids = {str(r.get(id_field)) for r in before_records if r.get(id_field) is not None}
        after_ids = set(after)
        by_id = {str(r[id_field]): r for r in before_records if r.get(id_field) is not None}

        # 判定"是不是我们删的"要按删除请求实际用的标识来比。user 的删除走 userName
        # （body_from: create_request 之前是 {"userName": "{key}"}），而 id_field 是 userId，
        # 只比 id 会把真删过的用户误判成"没删过"。所以 id 和该资源的 key_field 一起比。
        key_field = rules()["resources"].get(name, {}).get("key_field")
        deleted = {str(v) for v in attempted.get(name, ()) if v not in (None, "")}

        lost, vanished = [], []
        for missing in sorted(before_ids - after_ids):
            identity = {missing}
            key_value = (by_id.get(missing) or {}).get(key_field) if key_field else None
            if key_value is not None:
                identity.add(str(key_value))
            (lost if identity & deleted else vanished).append(missing)

        result[name] = {
            "before": len(before_ids),
            "after": len(after_ids),
            "new": sorted(after_ids - before_ids),
            "lost": lost,
            "vanished": vanished,
        }
    return result


def _root_org_warning(client, snapshot_path):
    target = Path(snapshot_path)
    if not target.exists():
        return None
    try:
        before = json.loads(target.read_text(encoding="utf-8")).get("root_org") or {}
    except Exception:
        return None
    if not before:
        return None
    spec = rules()["root_org"]
    try:
        _, body = client.call(spec["method"], spec["path"], spec.get("body", {}))
        name = jsonpath.jsonpath(body, spec["name_path"])
        code = jsonpath.jsonpath(body, spec["code_path"])
    except Exception as exc:
        return f"根组织比对失败，未能确认其是否被改动：{exc}"
    now = {"departName": name[0] if name else None, "code": code[0] if code else None}
    if now != before:
        return f"根组织与运行前不一致：运行前={before}，当前={now}（未自动修改，请人工确认）"
    return None


# --------------------------------------------------------------------- 报告
def _id_list(values, bold=False):
    values = values or []
    if not values:
        return "无"
    text = ", ".join(values[:20])
    if len(values) > 20:
        text += f" …共{len(values)}条"
    return f"**{text}**" if bold else text


def _write_report(path, summary, detail, residue, protected_items,
                  diff, root_warning, dry_run, delete_diff):
    lines = [
        "# 测试数据清理报告",
        "",
        f"- 生成时间：{_now()}",
        f"- 模式：{'dry-run（未实际删除）' if dry_run else '实际执行'}",
        "",
        "## 汇总",
        "",
        "| 资源 | 目标数 | 已删除 | 受保护 | 残留 |",
        "|---|---|---|---|---|",
    ]
    for item in summary:
        lines.append(f"| {item['resource']} | {item['total']} | {item['deleted']} "
                     f"| {item.get('protected', 0)} | {item['residue']} |")
    if not summary:
        lines.append("| （无可清理目标） | 0 | 0 | 0 | 0 |")

    lines.extend(["", "## 清理后对账（与运行前快照对比）", ""])
    if diff:
        lines.extend(["| 资源 | 运行前 | 清理后 | 误删了运行前的数据 | 非本轮删除却消失了 | 新增残留 id |",
                      "|---|---|---|---|---|---|"])
        for name, info in diff.items():
            if info.get("skipped"):
                lines.append(f"| {name} | {info['before']} | — | 未对账 | 未对账 |"
                             f"未对账：{info['skipped']} |")
                continue
            new_ids = ", ".join(info["new"][:20]) or "无"
            if len(info["new"]) > 20:
                new_ids += f" …共{len(info['new'])}条"
            lines.append(f"| {name} | {info['before']} | {info['after']} | "
                         f"{_id_list(info.get('lost'), bold=True)} | "
                         f"{_id_list(info.get('vanished'))} | {new_ids} |")
        lines.extend(["", "> 提示：「新增残留」非空说明本轮有资源未被埋点覆盖或删除失败。"
                          "默认只报告不删除，避免误删并发创建的外部数据。"])
    else:
        lines.append("（无快照，跳过对账；运行前请先执行 `--mode snapshot`）")

    lost_report = {name: info["lost"] for name, info in diff.items()
                   if info.get("lost") and not dry_run}
    if lost_report:
        lines.extend(["", "## ⚠⚠ 误删告警：运行前存在的数据在清理后消失了", ""])
        lines.append("这些对象**是本轮的删除目标**，也就是说清理删到了不属于本轮的东西，"
                     "请立即人工核查：")
        lines.append("")
        for name, keys in lost_report.items():
            lines.append(f"- {name}：{len(keys)} 个 —— {', '.join(keys[:30])}")
        lines.extend(["", "排查方向：确认 `data/cleanup_rules.json` 里该资源的 `create` 路径"
                          "是否把「更新/修改已有对象」的接口也当成了创建接口，"
                          "导致这些已有对象被写进了埋点。", ""])

    vanished_report = {name: info["vanished"] for name, info in diff.items()
                       if info.get("vanished") and not dry_run}
    if vanished_report:
        lines.extend(["", "## 运行前存在、跑完后消失了（但不是本轮删的）", "",
                      "这些对象本轮**从未收到过删除请求**，所以不是清理删的。"
                      "常见原因是测试环境是多人共用的，别人同时在增删数据；"
                      "服务端列表分页抖动也会让某次查询漏回已存在的记录（本程序已重查取并集）。",
                      "列在这里只为留痕，**不需要处理**，也不影响退出码：", ""])
        for name, keys in vanished_report.items():
            lines.append(f"- {name}：{len(keys)} 个 —— {', '.join(keys[:30])}")
        lines.append("")

    if root_warning:
        lines.extend(["", "## ⚠ 根组织告警", "", root_warning])

    not_cleanable = rules().get("not_cleanable") or {}
    if not_cleanable:
        lines.extend(["", "## 已知无法清理（不计入残留）", ""])
        for name, info in not_cleanable.items():
            if name.startswith("_"):
                continue
            lines.extend([f"### {name}", "", f"- 原因：{info.get('reason', '')}", ""])
            if info.get("observed"):
                lines.append(f"- 实测：{info['observed']}")
                lines.append("")

    lines.extend(["", "## 删除明细", ""])
    if detail:
        lines.extend(["| 资源 | 标识 | 结果 | 接口 |", "|---|---|---|---|"])
        for resource, key, result, method, api_path, _payload in detail:
            lines.append(f"| {resource} | {key} | {result} | {method} {api_path} |")
    else:
        lines.append("（无删除动作）")

    if protected_items:
        lines.extend(["", "## 平台保护、未删除（不计入残留）", "",
                      "这些是平台按设计拒绝删除的对象，测试清理本就不该动它们。"
                      "列在这里只为留痕，不需要处理。", ""])
        for resource, key, why in protected_items:
            lines.append(f"- {resource} `{key}`：{why}")

    if residue:
        lines.extend(["", "## ⚠ 残留项", ""])
        for resource, key, why in residue:
            lines.append(f"- {resource} `{key}`：{why}")

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def _print_summary(summary, diff, root_warning, dry_run, report_path):
    print("")
    print("=" * 60)
    print(f"清理结果（{'dry-run，未实际删除' if dry_run else '实际执行'}）")
    for item in summary:
        flag = "" if not item["residue"] else "  <-- 有残留"
        protected = f"，受保护 {item['protected']}" if item.get("protected") else ""
        print(f"  {item['resource']}: 目标 {item['total']}，删除 {item['deleted']}"
              f"{protected}，残留 {item['residue']}{flag}")
    for name, info in diff.items():
        if info.get("skipped"):
            print(f"  [!] {name} 未对账：{info['skipped']}")
        elif info.get("lost") and not dry_run:
            print(f"  [!!] {name} 有 {len(info['lost'])} 个运行前就存在的数据被本轮删掉了 —— 误删！")
        elif info.get("vanished") and not dry_run:
            print(f"  [!] {name} 有 {len(info['vanished'])} 个运行前存在的数据消失了，"
                  f"但不是本轮删除目标（外部并发变更），不影响退出码")
        elif info["new"] and not dry_run:
            print(f"  [!] {name} 清理后仍有 {len(info['new'])} 个新增 id，可能未被埋点覆盖")
    if root_warning:
        print(f"  [!] {root_warning}")
    print(f"报告: {report_path}")
    print("=" * 60)


# ---------------------------------------------------------------------- 入口
def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="CES 测试数据采集与清理。")
    parser.add_argument("--mode", choices=["snapshot", "apply"], required=True,
                        help="snapshot: 运行前快照；apply: 运行后清理")
    parser.add_argument("--dry-run", action="store_true", help="只列出将删除的目标，不实际删除")
    parser.add_argument("--delete-diff", action="store_true",
                        help="同时删除快照差集里新出现的资源（默认只报告，避免误删并发数据）")
    parser.add_argument("--ledger", default=DEFAULT_LEDGER, help="埋点文件路径")
    parser.add_argument("--snapshot", default=DEFAULT_SNAPSHOT, help="快照文件路径")
    parser.add_argument("--report", default=DEFAULT_REPORT, help="清理报告输出路径")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.mode == "snapshot":
        payload = snapshot(args.snapshot)
        return 1 if payload.get("errors") else 0
    return apply(dry_run=args.dry_run, ledger=args.ledger, snapshot_path=args.snapshot,
                 report_path=args.report, delete_diff=args.delete_diff)


if __name__ == "__main__":
    sys.exit(main())
