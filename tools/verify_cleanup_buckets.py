#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""验证清理模块的两档判定：protected（平台保护）不计残留，lost（误删）必须报警并让退出码非 0。

用假 client 跑，不碰真实环境。产物写在 reports/_verify/ 下。
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import cleanup  # noqa: E402

TMP = ROOT / "reports" / "_verify"
if TMP.exists():
    shutil.rmtree(TMP)
TMP.mkdir(parents=True)

SNAPSHOT = TMP / "snap.json"
LEDGER = TMP / "ledger.jsonl"
REPORT = TMP / "report.md"


class FakeClient:
    """按 (method, path) 给出预设响应；list_all 返回固定的清理后集合。"""

    def __init__(self, delete_responses, after):
        self.delete_responses = delete_responses
        self.after = after
        self.calls = []

    def call(self, method, path, payload=None, params=None):
        self.calls.append((method, path, payload or params))
        return self.delete_responses.get((method, path), (200, {"code": "0"}))

    def list_all(self, name):
        return self.after.get(name, [])


def write_snapshot(users):
    SNAPSHOT.write_text(json.dumps(
        {"resources": {"department": [], "room": [], "user": users}, "errors": {}},
        ensure_ascii=False), encoding="utf-8")


def write_ledger(names):
    """按 record() 实际写入的字段形状构造埋点。"""
    LEDGER.write_text("\n".join(json.dumps({
        "resource": "user", "method": "POST", "path": "/api/v1/user/add",
        "code": "0", "keys": [n], "ids": [], "create_body": {"userName": n},
    }, ensure_ascii=False) for n in names) + "\n", encoding="utf-8")


def run_case(label, delete_responses, snapshot_users, after_users, expect_exit,
             ledger_users=None):
    write_snapshot(snapshot_users)
    write_ledger(ledger_users if ledger_users is not None
                 else [u["userName"] for u in snapshot_users] or ["newbie"])
    fake = FakeClient(delete_responses, {"user": after_users})
    cleanup._Client = lambda: fake
    code = cleanup.apply(ledger=LEDGER, snapshot_path=SNAPSHOT, report_path=REPORT)
    text = REPORT.read_text(encoding="utf-8")
    status = "PASS" if code == expect_exit else f"FAIL(退出码 {code}，期望 {expect_exit})"
    print(f"[{status}] {label}")
    return text, fake


failures = []


def expect(condition, message):
    if not condition:
        failures.append(message)
        print(f"   [FAIL] {message}")


# --- 场景 1：平台保护（1026）不算残留，也不影响退出码 -------------------------
text, fake = run_case(
    "1026 归入受保护档，退出码 0",
    {("POST", "/api/v1/user/del"): (200, {"code": "1026", "msg": "不能对系统用户admin、recordclient进行操作。"})},
    snapshot_users=[{"userId": 1, "userName": "HZK_admin"}],
    after_users=[{"userId": 1, "userName": "HZK_admin"}],
    expect_exit=0,
)
expect(len(fake.calls) == 1, f"应只尝试删除 1 次（不重试），实际 {len(fake.calls)} 次")
expect("平台保护、未删除" in text, "报告里应有受保护小节")
expect("HZK_admin" in text, "受保护小节应点名对象")
expect("## ⚠ 残留项" not in text, "不应出现残留小节")
expect("误删告警" not in text, "不应出现误删告警")

# --- 场景 2：误删了运行前就存在的用户 ---------------------------------------
text, _ = run_case(
    "运行前存在的用户跑完消失，退出码 1 并告警",
    {},
    snapshot_users=[{"userId": 100, "userName": "preexisting_user"}],
    after_users=[],
    expect_exit=1,
)
expect("误删告警" in text, "报告里应有误删告警小节")
expect("preexisting_user" in text, "告警里应点名具体对象")

# --- 场景 3：正常删除，退出码 0，无任何告警 ---------------------------------
text, _ = run_case(
    "本轮新建的对象正常删除，退出码 0、无告警",
    {},
    snapshot_users=[],
    after_users=[],
    expect_exit=0,
)
expect("误删告警" not in text, "场景 3 不应出现误删告警")
expect("## ⚠ 残留项" not in text, "场景 3 不应出现残留小节")

# --- 场景 4：运行前的用户消失，但本轮从没删过它（外部并发变更） -------------
# 回归 reports 里的真实误报：room 10034 在快照里、清理后那次查询没读到，实际一直在。
# 本轮删的是本轮新建的对象；消失的那个运行前就在、且不在删除目标里。
text, fake = run_case(
    "非本轮删除目标消失了：只留痕，不报误删、退出码 0",
    {},
    snapshot_users=[{"userId": 10034, "userName": "preexisting_user"}],
    after_users=[],
    expect_exit=0,
    ledger_users=["brand_new_user"],
)
expect("误删告警" not in text, "场景 4 不应出现误删告警（本轮没删过它）")
expect("但不是本轮删的" in text, "场景 4 应有「不是本轮删的」小节")
expect("10034" in text, "场景 4 应点名具体对象")
expect(any(call[:2] == ("POST", "/api/v1/user/del") for call in fake.calls),
       "场景 4 仍应删掉本轮新建的用户")

# --- 场景 5：本轮删过它、它也真的没了 -> 仍然必须报误删 ----------------------
# 场景 4 放宽了判定，这一条守住底线：真删过的绝不能因为放宽而漏报。
text, _ = run_case(
    "本轮删除目标消失：仍然报误删、退出码 1",
    {},
    snapshot_users=[{"userId": 200, "userName": "we_deleted_this"}],
    after_users=[],
    expect_exit=1,
    ledger_users=["we_deleted_this"],
)
expect("误删告警" in text, "场景 5 必须报误删")
expect("we_deleted_this" in text or "200" in text, "场景 5 应点名具体对象")

print("")
if failures:
    print(f"有 {len(failures)} 项未通过：")
    for item in failures:
        print(f"  - {item}")
    sys.exit(1)
print("全部通过")
