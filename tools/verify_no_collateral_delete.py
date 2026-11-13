#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""反向验证：预先在环境里放一个会议室和一个用户，跑完整流程后确认它们还在。

清理的核心承诺是"只删本轮用例创建的对象，环境里原有的数据不会被动"。

正向证据（埋点、清理报告、请求日志里都找不到某个对象）只能证明"没对它发过删除请求"，
挡不住级联删除这类间接影响 —— 比如删部门连带删掉部门下的会议室、删用户连带删掉其会议室。
所以这里直接验证结果：

    python tools/verify_no_collateral_delete.py plant
    python tools/run_packaged.py "<解压目录>" exe
    python tools/verify_no_collateral_delete.py check

plant 建的两个对象不在埋点里（不在本轮创建集合内），因此清理**不应该**碰它们。
check 连查两次列表，取并集再判定，避免服务端列表抖动把"漏回一条"误判成"被删了"。
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from common import cleanup  # noqa: E402

STATE = ROOT / "reports" / "_keepguard.json"


def plant():
    client = cleanup._Client()
    stamp = time.strftime("%H%M%S")
    room_name = f"zzkeep_room_{stamp}"
    user_name = f"zzkeep_u_{stamp}"

    status, body = client.call("POST", "/api/v1/room/addRoomInfo", {
        "roomName": room_name,
        "password": "123456",
        "enableChairPwd": "1",
        "verifyMode": "1",
        "roomMode": "standard",
        "departId": 0,
        "maxUserCount": 30,
        "chairPassword": "123456",
        "autoRecord": 0,
        "enableInvite": True,
        "menteeAdvance": True,
        "source": "",
    })
    if str(body.get("code")) != "0":
        print(f"[x] 预置会议室失败：HTTP {status} code={body.get('code')} msg={body.get('msg')}")
        return 1
    room_id = (body.get("data") or {}).get("roomId")

    status, body = client.call("POST", "/api/v1/user/add", {
        "userName": user_name,
        "password": "admin123",
        "passwordType": 0,
        "nickName": room_name,
    })
    if str(body.get("code")) != "0":
        print(f"[x] 预置用户失败：HTTP {status} code={body.get('code')} msg={body.get('msg')}")
        return 1
    user_id = (body.get("data") or {}).get("userId")

    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({
        "planted_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "room": {"id": room_id, "name": room_name},
        "user": {"id": user_id, "name": user_name},
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[√] 已预置会议室 {room_name} (roomId={room_id})")
    print(f"[√] 已预置用户   {user_name} (userId={user_id})")
    print(f"    记录在 {STATE}")
    print("")
    print("接下来：跑一遍完整流程（打包版双击 exe，或 tools/run_packaged.py），")
    print("然后执行 check 确认这两个对象还在。")
    return 0


def _present(client, resource, id_field, wanted):
    """重复拉取取并集：列表抖动时漏回一条不算"不存在"。"""
    seen = set()
    for attempt in range(3):
        rows = client.list_all(resource)
        ids = {str(r[id_field]) for r in rows if isinstance(r, dict) and r.get(id_field) is not None}
        seen |= ids
        if wanted & seen:
            return True, seen
        if attempt < 2:
            time.sleep(3)
    return False, seen


def check():
    if not STATE.exists():
        print(f"[x] 没有找到预置记录 {STATE}，请先执行 plant")
        return 2
    state = json.loads(STATE.read_text(encoding="utf-8"))
    client = cleanup._Client()

    failures = []
    for resource, id_field, key in (("room", "roomId", "room"), ("user", "userId", "user")):
        item = state[key]
        wanted = {str(item["id"])}
        alive, seen = _present(client, resource, id_field, wanted)
        if alive:
            print(f"[√] {resource} {item['name']} (id={item['id']}) 仍在，未被误删")
        else:
            failures.append(key)
            print(f"[×] {resource} {item['name']} (id={item['id']}) 不见了 —— 被误删！"
                  f"（当前 {resource} 共 {len(seen)} 条）")

    print("")
    if failures:
        print(f"反向验证未通过：{failures} 被删掉了，清理波及了运行前就存在的数据。")
        return 1
    print("反向验证通过：运行前预置的数据在跑完之后依然存在，清理只动了本轮创建的对象。")
    return 0


def main():
    parser = argparse.ArgumentParser(description="清理的误删反向验证。")
    parser.add_argument("mode", choices=["plant", "check"])
    args = parser.parse_args()
    return plant() if args.mode == "plant" else check()


if __name__ == "__main__":
    sys.exit(main())
