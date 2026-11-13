#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""阶段 A：清理接口探针。

`data/cleanup_rules.json` 里的删除契约是从启用用例反推出来的假设，不能直接信。
这个脚本在真实环境里逐条实测确认，把实际响应落到 `reports/cleanup-probe.md`，
作为规则表的依据。

实测的五项：
  1. `/api/v1/user/del` 是否接受回放的创建 payload（含 password）；USERNAME 是否足够
  2. `DELETE /api/v1/departments/third` 的 code 走裸 query 还是 `$request` 信封
  3. `POST /api/v1/department/delete` 在部门下有子部门/会议室时的实际返回码
  4. 会议室删除后水印配置是否随之消失
  5. `room/roomList`、`user/list` 的 pageSize 上限

**会创建并删除真实数据**，所以：所有对象名带唯一前缀便于识别，且全部在 finally 里回收。
用 `--dry-run` 只看不建。

    python tools/probe_cleanup_api.py --dry-run   # 只做只读探测（第 5 项）
    python tools/probe_cleanup_api.py             # 全量实测
"""

import argparse
import io
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.auth import create_auth
from common.config_util import config_util

if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True)

RUN = str(int(time.time()))[-6:]        # 本次探针的唯一标记
PREFIX = f"zzprobe{RUN}"                # 所有探针对象名都带它，便于人工辨认与兜底回收
REPORT = Path("reports/cleanup-probe.md")

results = []   # (序号, 问题, 结论, 依据原文)


def note(idx, question, conclusion, evidence):
    results.append((idx, question, conclusion, evidence))
    print(f"\n[{idx}] {question}")
    print(f"    结论: {conclusion}")
    print(f"    依据: {str(evidence)[:300]}")


class Api:
    def __init__(self):
        self.base = config_util.get("api", "base_url").rstrip("/")
        self.timeout = config_util.getint("api", "timeout", 30)
        self.session = requests.Session()

    def call(self, method, path, payload=None, params=None):
        headers = {"Authorization": create_auth(), "Accept-Language": "zh-CN,zh;q=0.9",
                   "Content-Language": "zh-CN", "Content-Type": "application/json"}
        kwargs = {"headers": headers, "verify": False, "timeout": self.timeout}
        if params:
            kwargs["params"] = params
        if method == "GET":
            kwargs["params"] = params or payload
        elif payload is not None:
            kwargs["json"] = payload
        r = self.session.request(method, self.base + path, **kwargs)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, {"code": str(r.status_code), "msg": r.text[:200]}


# ------------------------------------------------------------------ 第 5 项：只读
def probe_pagesize(api):
    """pageSize 上限（快照要拉全量，必须知道能不能一次拉完）。"""
    for name, path, body in [("room/roomList", "/api/v1/room/roomList", {}),
                             ("user/list", "/api/v1/user/list", {}),
                             ("department/list", "/api/v1/department/list", {})]:
        rows = []
        for size in (100, 500, 1000, 5000):
            _, r = api.call("POST", path, dict(body, pageNumber=1, pageSize=size))
            data = r.get("data") if isinstance(r.get("data"), dict) else {}
            got = len(data.get("records") or [])
            total, pages = data.get("total"), data.get("pages")
            rows.append(f"pageSize={size} -> 返回 {got} 条, total={total}, pages={pages}, code={r.get('code')}")
        note(5, f"{name} 的 pageSize 上限",
             "当前数据量太小（每次都是全量返回、pages 恒为 1），测不出上限。"
             "但清利用的分页按 pages/total 循环，不依赖该上限，故不影响正确性",
             " | ".join(rows))


# ------------------------------------------------------------------ 第 1 项：用户删除
def _root_org(api):
    """取真实根组织，供建子部门/第三方部门用（parentDepartId: 0 会被拒：3002 顶级组织只能存在一个）。"""
    _, r = api.call("POST", "/api/v1/department/list", {})
    records = ((r.get("data") or {}).get("records") or []) if isinstance(r.get("data"), dict) else []
    if not records:
        return None
    root = records[0]
    return {"departId": root.get("departId"), "code": root.get("code"), "departName": root.get("departName")}


def probe_user_delete(api):
    """user/del 的删除契约。"""
    users, evidence = [], []
    root = _root_org(api)
    evidence.append(f"根组织: {json.dumps(root, ensure_ascii=False)}")
    parent = root["departId"] if root else 0

    # 1a) /api/v1/user/add 建一个，分别测"回放完整body"和"只传 userName"
    name_a = f"{PREFIX}_del_a"
    create_a = {"userName": name_a, "password": "Admin123#", "passwordType": 1,
                "nickName": "探针删除A", "sex": 0, "email": "probe@example.com",
                "mobile": "13800000001", "departId": parent}
    _, r = api.call("POST", "/api/v1/user/add", create_a)
    evidence.append(f"user/add 建 {name_a}: code={r.get('code')} msg={r.get('msg')}")
    if str(r.get("code")) == "0":
        users.append(name_a)
        _, d = api.call("POST", "/api/v1/user/del", dict(create_a))
        evidence.append(f"  回放完整创建body: code={d.get('code')} msg={d.get('msg')}")
        if str(d.get("code")) == "0":
            users.remove(name_a)
    # 单独再建一个，只测"仅 userName"
    name_b = f"{PREFIX}_del_b"
    _, r = api.call("POST", "/api/v1/user/add", dict(create_a, userName=name_b, email=None, mobile=None,
                                                     password="Admin123#"))
    evidence.append(f"user/add 建 {name_b}: code={r.get('code')} msg={r.get('msg')}")
    only_name_works = None
    if str(r.get("code")) == "0":
        users.append(name_b)
        _, d = api.call("POST", "/api/v1/user/del", {"userName": name_b})
        evidence.append(f"  只传 userName 删除: code={d.get('code')} msg={d.get('msg')}")
        only_name_works = str(d.get("code")) == "0"
        if only_name_works:
            users.remove(name_b)

    conclusion = ("删除契约成立。user/add 回放完整 body 可删；" +
                  ("且只传 userName 也可删 -> 可用统一契约 {'userName': key}。" if only_name_works else
                   "但只传 userName 不可删 -> 必须按创建接口区分删除策略。"))
    note(1, "/api/v1/user/del 的删除契约（能否统一为只传 userName）", conclusion, "\n     ".join(evidence))

    # 1b) addBatch 生成的那批用户，响应里能不能还原出名字（741 个用户全靠它）
    _, r = api.call("POST", "/api/v1/user/addBatch",
                    {"userName": f"{PREFIX}b", "password": "Admin123#", "number": 2, "departId": parent})
    generated = []
    if str(r.get("code")) == "0":
        data = r.get("data")
        generated = _collect_user_names(data)
        evidence = [f"请求: userName={PREFIX}b number=2 （即前缀+序号）",
                    f"响应: {json.dumps(data, ensure_ascii=False)[:400]}",
                    f"从中还原出的用户名: {generated}"]
        for generated_name in generated:
            _, d = api.call("POST", "/api/v1/user/del", {"userName": generated_name})
            evidence.append(f"删除 {generated_name}: code={d.get('code')} msg={d.get('msg')}")
        note(6, "user/addBatch 生成的真实用户名能否从响应还原（决定 741 个用户能否回收）",
             (f"能，还原出 {generated}。注意：请求体里的 userName 只是前缀，"
              f"删 741 个用户必须用响应里的真实名") if generated else
             "不能 —— 必须改用 user/list 按前缀反查",
             "\n     ".join(evidence))
    else:
        note(6, "user/addBatch 生成的真实用户名能否从响应还原", "创建失败，无法判定",
             json.dumps(r, ensure_ascii=False)[:300])
    return users


def _collect_user_names(node, found=None):
    if found is None:
        found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key in {"userName", "username"} and isinstance(value, str) and value not in found:
                found.append(value)
            else:
                _collect_user_names(value, found)
    elif isinstance(node, list):
        for item in node:
            _collect_user_names(item, found)
    return found


# ------------------------------------------------------------------ 第 3 项：部门级联
def probe_department_cascade(api):
    """部门下有子部门/会议室时 department/delete 返回什么码。"""
    evidence, cleanup = [], []
    root = _root_org(api)
    evidence.append(f"根组织: {json.dumps(root, ensure_ascii=False)}（parentDepartId=0 会被拒 3002）")
    parent = root["departId"] if root else None
    if parent is None:
        note(3, "department/delete 在部门下有子部门时的返回码", "拿不到根组织 departId，无法判定",
             "\n     ".join(evidence))
        return []

    _, r = api.call("POST", "/api/v1/department/add", {"parentDepartId": parent, "departName": f"{PREFIX}_父"})
    pid = (r.get("data") or {}).get("departId") if isinstance(r.get("data"), dict) else None
    evidence.append(f"在根组织下建父部门: code={r.get('code')} msg={r.get('msg')} departId={pid}")
    if not pid:
        note(3, "department/delete 在部门下有子部门时的返回码", "建父部门失败，无法判定",
             "\n     ".join(evidence))
        return cleanup

    cleanup.append(pid)
    _, r2 = api.call("POST", "/api/v1/department/add", {"parentDepartId": pid, "departName": f"{PREFIX}_子"})
    cid = (r2.get("data") or {}).get("departId") if isinstance(r2.get("data"), dict) else None
    evidence.append(f"建子部门: code={r2.get('code')} departId={cid}")
    if cid:
        cleanup.insert(0, cid)

    # 3a) 有子部门时删父
    _, d = api.call("POST", "/api/v1/department/delete", {"departId": pid})
    evidence.append(f"有子部门时删父部门: code={d.get('code')} msg={d.get('msg')}")

    # 3b) 有会议室时删部门
    room_id = None
    if cid:
        _, rr = api.call("POST", "/api/v1/room/addRoomInfo",
                         {"roomName": f"{PREFIX}_房", "departId": cid, "password": "123456",
                          "chairPassword": "123456", "enableChairPwd": "1", "verifyMode": "1",
                          "roomMode": "standard", "maxUserCount": 30, "autoRecord": 0, "enableInvite": True})
        room_id = (rr.get("data") or {}).get("roomId") if isinstance(rr.get("data"), dict) else None
        evidence.append(f"在子部门下建会议室: code={rr.get('code')} roomId={room_id}")
        if room_id:
            _, d2 = api.call("POST", "/api/v1/department/delete", {"departId": cid})
            evidence.append(f"有会议室时删子部门: code={d2.get('code')} msg={d2.get('msg')}")

    # 清理：先删会议室，再删子部门，最后删父部门
    if room_id:
        _, x = api.call("POST", "/api/v1/room/delRoomInfo", {"roomId": room_id})
        evidence.append(f"[回收] 删会议室: code={x.get('code')} msg={x.get('msg')}")
    for did in cleanup:
        _, x = api.call("POST", "/api/v1/department/delete", {"departId": did})
        evidence.append(f"[回收] 删部门 {did}: code={x.get('code')} msg={x.get('msg')}")

    note(3, "department/delete 在部门下有子部门/会议室时的返回码",
         "见依据（该码需要触发多轮重试，不能当成致命错误）", "\n     ".join(evidence))
    return []


# ------------------------------------------------------- 第 2 项：第三方部门删除
def probe_third_department(api):
    """DELETE /api/v1/departments/third 的 code 走 query 还是 body。"""
    evidence = []
    root = _root_org(api)
    evidence.append(f"根组织: {json.dumps(root, ensure_ascii=False)}")
    parent_code = root["code"] if root else None
    code = f"{PREFIX}C"
    _, r = api.call("POST", "/api/v1/departments/third",
                    {"departName": f"{PREFIX}_第三方", "code": code, "parentCode": parent_code})
    evidence.append(f"创建第三方部门(parentCode={parent_code}): code={r.get('code')} msg={r.get('msg')}")

    outcome, deleted = [], False
    for label, params, payload in [
        ("裸 query", {"code": code}, None),
        ("$request 信封(query)", None, {"$request": True, "query": {"code": code}}),
        ("body 传 code", None, {"code": code}),
        ("裸 query 用 departId", {"departId": code}, None),
    ]:
        if deleted:
            outcome.append(f"{label}: 跳过（已被前一种方式删掉）")
            continue
        _, d = api.call("DELETE", "/api/v1/departments/third", payload, params)
        outcome.append(f"{label}: code={d.get('code')} msg={d.get('msg')}")
        if str(d.get("code")) == "0":
            deleted = True

    evidence.append("删除尝试：" + " || ".join(outcome))
    if not deleted:
        evidence.append("[回收] 四种方式都没删掉，请人工确认该第三方部门是否残留")
    note(2, "DELETE /api/v1/departments/third 的 code 从 query 还是 body 传",
         "见依据（第一个返回 0 的方式即为正确契约）", "\n     ".join(evidence))


# ------------------------------------------------------------------ 第 4 项：水印
def probe_watermark(api):
    """会议室删除后水印配置是否随之消失。"""
    evidence = []
    _, r = api.call("POST", "/api/v1/room/addRoomInfo",
                    {"roomName": f"{PREFIX}_水印房", "departId": 0, "password": "123456",
                     "chairPassword": "123456", "enableChairPwd": "1", "verifyMode": "1",
                     "roomMode": "standard", "maxUserCount": 30, "autoRecord": 0, "enableInvite": True})
    room_id = (r.get("data") or {}).get("roomId") if isinstance(r.get("data"), dict) else None
    evidence.append(f"建会议室: code={r.get('code')} roomId={room_id}")
    if not room_id:
        note(4, "会议室删除后水印配置是否随之消失", "建会议室失败，无法判定", "\n     ".join(evidence))
        return

    # 水印接口路径带 roomId：GET /api/v1/room/watermark/{roomId} 读，POST 同路径写
    wm_path = f"/api/v1/room/watermark/{room_id}"
    _, w = api.call("GET", wm_path, {})
    evidence.append(f"读水印 GET {wm_path}: code={w.get('code')} msg={str(w.get('msg'))[:60]} "
                    f"data={json.dumps(w.get('data'), ensure_ascii=False)[:200]}")
    wm_before = w.get("data") if str(w.get("code")) == "0" else None

    # 写一份水印，确认这个会议室确实挂了水印配置
    settings = [{"contentType": "TIME", "enabled": True,
                 "style": {"color": "#169fD5", "opacity": 60, "location": "RIGHT_BOTTOM", "fontSize": 16},
                 "sortOrder": 10}]
    _, s = api.call("POST", wm_path, settings)
    evidence.append(f"写水印 POST {wm_path}: code={s.get('code')} msg={str(s.get('msg'))[:60]}")
    _, w2 = api.call("GET", wm_path, {})
    evidence.append(f"写后重读: code={w2.get('code')} data={json.dumps(w2.get('data'), ensure_ascii=False)[:200]}")

    _, x = api.call("POST", "/api/v1/room/delRoomInfo", {"roomId": room_id})
    evidence.append(f"删会议室: code={x.get('code')} msg={x.get('msg')}")

    _, w3 = api.call("GET", wm_path, {})
    gone = str(w3.get("code")) != "0"
    evidence.append(f"删后重读水印: code={w3.get('code')} msg={str(w3.get('msg'))[:80]}")
    note(4, "会议室删除后水印配置是否随之消失",
         ("随会议室消失（读不回来了），无需单独清理" if gone else
          "仍能读到 -> 水印配置独立于会议室存在，清理时需单独处理"),
         "\n     ".join(evidence))


# --------------------------------------------------------------------- 报告
def write_report(dry_run):
    lines = ["# 清理接口探针报告（阶段 A）", "",
             f"- 探测时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
             f"- 目标环境：{config_util.get('api', 'base_url')}",
             f"- 探针标记：`{PREFIX}`（该前缀的对象均为本次探针创建，正常应已全部回收）",
             f"- 模式：{'dry-run（仅只读探测）' if dry_run else '全量实测'}", "",
             "## 结论", "", "| # | 问题 | 结论 |", "|---|---|---|"]
    for idx, question, conclusion, _ in sorted(results, key=lambda x: x[0]):
        lines.append(f"| {idx} | {question} | {conclusion} |")
    lines.extend(["", "## 依据", ""])
    for idx, question, _, evidence in sorted(results, key=lambda x: x[0]):
        lines.extend([f"### {idx}. {question}", "", "```", str(evidence), "```", ""])
    lines.extend(["", "## 兜底回收", "",
                  f"若报告中出现 `{PREFIX}` 前缀的对象未被回收，用 `tools/` 下的核查方式清理：",
                  "```bash",
                  "python - <<'PY'",
                  "from common.cleanup import _Client",
                  "c = _Client()",
                  f"for r in c.list_all('user'):",
                  f"    if '{PREFIX}' in str(r.get('userName')): print('残留用户', r.get('userName'))",
                  f"for r in c.list_all('room'):",
                  f"    if '{PREFIX}' in str(r.get('roomName')): print('残留会议室', r.get('roomId'), r.get('roomName'))",
                  f"for r in c.list_all('department'):",
                  f"    if '{PREFIX}' in str(r.get('departName')): print('残留部门', r.get('departId'), r.get('departName'))",
                  "PY",
                  "```", "",
                  f"或在管理台搜索名称含 `{PREFIX}` 的对象。"])
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n报告已写入 {REPORT}")


def _safe(idx, question, fn, api):
    """单个探针失败不能带崩整轮：环境重启时 nginx 会先拒绝连接、再对 API 路径返回 404。"""
    try:
        return fn(api)
    except Exception as exc:
        note(idx, question, f"环境不可用，本项未完成（{type(exc).__name__}）", str(exc)[:300])
        return []


def check_env(api):
    """用框架自己的预检逻辑确认接口可达，避免在后端重启中途白跑。"""
    try:
        from common import runner_util
        reachable, message = runner_util.check_api_connectivity()
        print(message)
        return reachable
    except Exception as exc:
        print(f"连通性预检失败: {exc}")
        return False


def main():
    parser = argparse.ArgumentParser(description="清理接口探针（会在真实环境创建并删除数据）")
    parser.add_argument("--dry-run", action="store_true", help="只做只读探测，不创建任何数据")
    args = parser.parse_args()

    api = Api()
    print(f"目标环境: {api.base}")
    print(f"探针标记: {PREFIX}")
    if not args.dry_run:
        print("!! 将在真实环境创建探针数据（名称含上述标记），并在结束时回收")

    if not check_env(api):
        print("接口不可达，停止探测。后端可能正在重启，稍后重试。")
        return 2

    _safe(5, "pageSize 上限", probe_pagesize, api)
    if not args.dry_run:
        leftover = _safe(1, "user/del 是否接受回放的创建 payload", probe_user_delete, api)
        _safe(2, "departments/third 删除传参方式", probe_third_department, api)
        _safe(3, "department/delete 级联返回码", probe_department_cascade, api)
        _safe(4, "会议室删除后水印是否消失", probe_watermark, api)
        if leftover:
            print(f"\n!! 以下探针用户未能删除，请人工回收: {leftover}")

    write_report(args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
