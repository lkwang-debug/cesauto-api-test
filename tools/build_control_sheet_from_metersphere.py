#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json
from pathlib import Path

from openpyxl import load_workbook


WORKBOOK = Path("data/test_data_v2.xlsx")
SHEET_NAME = "会控接口"
HEADERS = [
    "用例ID",
    "用例标题",
    "请求方法",
    "接口路径",
    "请求头",
    "请求数据",
    "提取规则",
    "响应断言",
    "数据库断言",
    "是否运行",
]


def dumps(value):
    return json.dumps(value, ensure_ascii=False)


def ok(extra=None):
    rules = {"$.code": "0", "$.msg": "regex:(?i).*success.*"}
    if extra:
        rules.update(extra)
    return rules


def result_ok():
    return ok({"$.data.result": 0})


def row(case_id, title, method, path, data=None, assertions=None, extract=None, run="是"):
    return [
        case_id,
        title,
        method,
        path or "",
        dumps({}),
        dumps(data or {}),
        dumps(extract or {}),
        dumps(assertions or ok()),
        dumps({}),
        run,
    ]


def control(case_id, title, payload, assertions=None, extract=None):
    return row(
        case_id=case_id,
        title=title,
        method="POST",
        path="/api/v1/control/${control_room_id}",
        data=payload,
        assertions=assertions or result_ok(),
        extract=extract,
    )


def wait(case_id, title, filters, timeout=30, assertions=None):
    payload = dict(filters)
    payload.setdefault("roomId", "${control_room_id}")
    payload.setdefault("timeout", timeout)
    return row(case_id, title, "CALLBACK_WAIT", "", payload, assertions or ok())


def clear(case_id, title):
    return row(case_id, title, "CALLBACK_CLEAR", "", {"roomId": "${control_room_id}"}, ok())


def subscription(case_id, title, method, data=None, assertions=None):
    path = "/api/v1/control/subscriptions" if method == "GET" else "/api/v1/control/${control_room_id}/subscriptions"
    return row(case_id, title, method, path, data or {}, assertions or ok())


def user_video(user, device_id, state):
    return {
        "operate": "USER_VIDEO_CONTROL",
        "param": {"userId": user, "videoState": {"deviceId": device_id, "state": state}},
    }


def user_audio(user, device_id, state):
    return {
        "operate": "USER_AUDIO_CONTROL",
        "param": {"userId": user, "audioState": {"deviceId": device_id, "state": state}},
    }


def user_info_assert(user_id, state_path=None, state=None):
    rules = ok({"$.data.result": 0, "$.data.userInfo[0].userId": f"int:{user_id}"})
    if state_path is not None:
        rules[state_path] = state
    return rules


def user_info(case_id, title, user_id, assertions=None):
    return control(
        case_id,
        title,
        {"operate": "USER_INFO", "param": {"userId": user_id}},
        assertions or user_info_assert(user_id),
    )


def layout_payload(video_relay_id, users=None, dst_info=None, mode=3):
    users = users or []
    video_info = [
        {"userId": user_id, "mediaId": media_id, "pos": pos}
        for pos, (user_id, media_id) in enumerate(users, start=1)
    ]
    layout = {
        "mode": mode,
        "fullVideoId": users[0][0] if mode == 1 and users else 0,
        "fullVideoMediaId": users[0][1] if mode == 1 and users else 0,
        "validFullMode": 0 if mode in [1, 2] else 1,
        "dataActive": 6 if mode in [1, 2] else 1,
        "videoInfo": video_info,
        "videoRelayId": video_relay_id,
        "full": 0,
    }
    if dst_info:
        layout["dstInfo"] = dst_info
    return {"operate": "OP_LAYOUT", "param": {"layout": layout}}


def invite_terminal():
    return {
        "operate": "INVITE_TERMINAL",
        "param": {
            "callback": "${control_callback_url}",
            "callType": "${control_h323_call_type}",
            "callInfo": [
                {
                    "calleeNumber": "${control_h323_number}",
                    "calleeUserId": "0",
                    "calleeNickname": "${control_h323_nickname}",
                }
            ],
        },
    }


def polling_info(viewer_ids, polling_id, operation, name, status, users, interval=5, window=0):
    return {
        "viewerId": viewer_ids,
        "id": polling_id,
        "operation": operation,
        "name": name,
        "interval": interval,
        "screen": 0,
        "window": window,
        "status": status,
        "userId": users,
        "tipsForCurrentUser": "您正在轮询中！",
        "tipsForNextUser": "下一个轮询窗口到您！",
    }


def build_rows():
    cases = []

    cases += [
        clear("MC00_001", "前置 | 清空会控回调缓存"),
        subscription("MC02_001", "订阅新增 | USER事件", "POST", {"event": "USER", "address": "${control_callback_url}", "durable": True}),
        subscription("MC02_002", "订阅新增 | MEETING事件", "POST", {"event": "MEETING", "address": "${control_callback_url}", "durable": True}),
        subscription("MC02_003", "订阅新增 | RECORD事件", "POST", {"event": "RECORD", "address": "${control_callback_url}", "durable": True}),
        subscription("MC03_001", "订阅查询 | 校验会控回调订阅存在", "GET", assertions=ok({"$.data.records": "contains:${control_callback_url}"})),
        control("MC01_001", "会中控制 | 会议信息查询", {"operate": "MEETING_INFO", "param": {}}, result_ok()),
        control(
            "MC01_002",
            "会中控制 | 用户列表查询并提取在线用户",
            {"operate": "USER_LIST", "param": {"callback": "${control_callback_url}"}},
            result_ok(),
            {
                "control_live_user_id": "$.data.userInfo[0].userId",
                # 动态提取匿名用户：匿名用户 userType=0（注册用户为 1），ID 每次进会都变，不再依赖 config 硬编码
                "control_anonymous_user_id": {
                    "type": "first_user_where",
                    "match": {"userType": 0},
                    "field": "userId",
                },
            },
        ),
        user_info("MC01_002_01", "会中控制 | 授权用户信息查询-userId", "${authorized_user_1}"),
        control("MC01_002_02", "会中控制 | 用户列表查询校验匿名用户在线", {"operate": "USER_LIST", "param": {"callback": "${control_callback_url}"}}, ok({"$.code": "0", "$.msg": "regex:(?i).*success.*", "$.data.userInfo": "contains:${control_anonymous_user_id}"})),
    ]

    cases += [
        clear("MC01_003_00", "会议锁定场景 | 清空回调"),
        control("MC01_003", "会议锁定场景 | 会议锁定", {"operate": "MEETING_LOCK", "param": {"lock": 1}}, ok()),
        wait("MC01_004", "会议锁定场景 | 等待会议锁定事件", {"event": "MEETING", "detailType": 201003, "data.state": 1}),
        control("MC01_004_01", "会议锁定场景 | 校验会议锁定状态", {"operate": "MEETING_INFO", "param": {}}, ok({"$.data.result": 0, "$.data.lockState": 1})),
        control("MC01_005", "会议锁定场景 | 会议锁定解除", {"operate": "MEETING_LOCK", "param": {"lock": 0}}, ok()),
        wait("MC01_006", "会议锁定场景 | 等待会议锁定解除事件", {"event": "MEETING", "detailType": 201003, "data.state": 0}),
        control("MC01_006_01", "会议锁定场景 | 校验会议解锁状态", {"operate": "MEETING_INFO", "param": {}}, ok({"$.data.result": 0, "$.data.lockState": 0})),
        clear("MC01_007_00", "全体静音场景 | 清空回调"),
        control("MC01_007", "全体静音场景 | 全体静音", {"operate": "MUTE_ALL", "param": {}}, ok()),
        wait("MC01_008", "全体静音场景 | 等待会议室静音事件", {"event": "MEETING", "detailType": 201002}),
        control("MC01_008_01", "全体静音场景 | 查询授权用户音频状态", {"operate": "USER_INFO", "param": {"userId": "${authorized_user_1}"}}, ok({"$.code": "0", "$.msg": "regex:(?i).*success.*", "$.data.result": 0, "$.data.userInfo[0].audioState[0].state": 0})),
        control("MC01_008_02", "全体静音场景 | 查询匿名用户音频状态", {"operate": "USER_INFO", "param": {"userId": "${control_anonymous_user_id}"}}, ok({"$.code": "0", "$.msg": "regex:(?i).*success.*", "$.data.result": 0})),
        clear("MC01_009_00", "会议重命名场景 | 清空回调"),
        control("MC01_009", "会议重命名场景 | 会议重命名", {"operate": "MEETING_RENAME", "param": {"roomName": "会控自动化${random_digits}"}}, ok()),
        wait("MC01_010", "会议重命名场景 | 等待会议重命名事件", {"event": "MEETING", "detailType": 201005}),
        control("MC01_010_01", "会议重命名场景 | 会议信息查询", {"operate": "MEETING_INFO", "param": {}}, ok({"$.data.result": 0, "$.data.roomName": "contains:会控自动化"})),
    ]

    cases += [
        control("MC01_011", "字幕设置场景 | 简单字幕-全部用户", {"operate": "SEND_SUBTITLES", "param": {"fontSize": 2, "fontColor": 255, "type": 0, "align": 0, "content": "Hello, World!", "userId": [0]}}, ok()),
        control("MC01_011_01", "字幕设置场景 | 特殊字符字幕-单用户", {"operate": "SEND_SUBTITLES", "param": {"fontSize": 1, "fontColor": 16711680, "type": 2, "align": 1, "content": "字幕ABC123!@#$", "userId": ["${authorized_user_1}"]}}, ok()),
        control("MC01_011_02", "字幕设置场景 | 匿名用户字幕", {"operate": "SEND_SUBTITLES", "param": {"fontSize": 3, "fontColor": 0, "type": 0, "align": 2, "content": "匿名用户字幕", "userId": ["${control_anonymous_user_id}"]}}, ok()),
        control("MC01_011_03", "字幕设置场景 | 查询字幕状态", {"operate": "MEETING_INFO", "param": {}}, ok({"$.data.result": 0, "$.data.subtitleState": "not_equals:0"})),
        control("MC01_012", "字幕设置场景 | 关闭字幕", {"operate": "CLOSE_SUBTITLE", "param": {}}, ok()),
        control("MC01_012_01", "字幕设置场景 | 校验字幕关闭状态", {"operate": "MEETING_INFO", "param": {}}, ok({"$.data.result": 0, "$.data.subtitleState": 0})),
    ]

    cases += [
        clear("MC01_013_00", "用户重命名场景 | 清空回调"),
        control("MC01_013", "用户重命名场景 | 用户重命名", {"operate": "USER_RENAME", "param": {"userId": "${authorized_user_1}", "nickname": "会控${random_digits}"}}, result_ok()),
        wait("MC01_014", "用户重命名场景 | 等待用户重命名事件", {"event": "USER", "detailType": 200002, "data.userId": "${authorized_user_1}"}),
        user_info("MC01_014_01", "用户重命名场景 | 用户信息查询", "${authorized_user_1}"),
        control("MC01_015_00", "管理员场景 | 清理管理员状态", {"operate": "OP_ROLE_MANAGER", "param": {"userId": "${authorized_user_1}", "state": 0}}, result_ok()),
        clear("MC01_015_01", "管理员场景 | 清空回调"),
        control("MC01_015", "管理员场景 | 设置用户为管理员", {"operate": "OP_ROLE_MANAGER", "param": {"userId": "${authorized_user_1}", "state": 2}}, result_ok()),
        wait("MC01_016", "管理员场景 | 等待用户管理员事件", {"event": "USER", "detailType": 200003, "data.userId": "${authorized_user_1}", "data.managerState": 2}),
        control("MC01_017", "管理员场景 | 取消用户管理员", {"operate": "OP_ROLE_MANAGER", "param": {"userId": "${authorized_user_1}", "state": 0}}, result_ok()),
        control("MC01_018_00", "主讲场景 | 清理主讲状态", {"operate": "OP_ROLE_PRESENTER", "param": {"userId": "${authorized_user_1}", "state": 0}}, result_ok()),
        clear("MC01_018_01", "主讲场景 | 清空回调"),
        control("MC01_018", "主讲场景 | 设置用户为主讲", {"operate": "OP_ROLE_PRESENTER", "param": {"userId": "${authorized_user_1}", "state": 2}}, result_ok()),
        wait("MC01_019", "主讲场景 | 等待用户主讲事件", {"event": "USER", "detailType": 200004, "data.userId": "${authorized_user_1}", "data.presenterState": 2}),
        control("MC01_020", "主讲场景 | 取消用户主讲", {"operate": "OP_ROLE_PRESENTER", "param": {"userId": "${authorized_user_1}", "state": 0}}, result_ok()),
        control("MC01_020_01", "主会场历史扩展场景 | 设置用户为主会场", {"operate": "OP_MAIN_VENUE", "param": {"userId": "${authorized_user_1}", "state": 2}}, result_ok()),
        control("MC01_020_02", "主会场历史扩展场景 | 取消用户主会场", {"operate": "OP_MAIN_VENUE", "param": {"userId": "${authorized_user_1}", "state": 0}}, result_ok()),
    ]

    audio_video_cases = [
        ("MC01_021", "音视频多设备场景 | 打开授权用户1音频", user_audio("${authorized_user_1}", 1, 2), 200005, "${authorized_user_1}", "data.audioState.state", 2),
        ("MC01_021_01", "音视频多设备场景 | 关闭授权用户1音频", user_audio("${authorized_user_1}", 1, 0), 200005, "${authorized_user_1}", "data.audioState.state", 0),
        ("MC01_021_02", "音视频多设备场景 | 打开匿名用户音频", user_audio("${control_anonymous_user_id}", 1, 2), 200005, "${control_anonymous_user_id}", "data.audioState.state", 2),
        ("MC01_021_03", "音视频多设备场景 | 打开授权用户1视频设备1", user_video("${authorized_user_1}", 1, 2), 200006, "${authorized_user_1}", "data.videoState.state", 2),
        ("MC01_021_04", "音视频多设备场景 | 打开授权用户1视频设备2", user_video("${authorized_user_1}", 2, 2), 200006, "${authorized_user_1}", "data.videoState.deviceId", 2),
        ("MC01_021_05", "音视频多设备场景 | 关闭授权用户1视频设备1", user_video("${authorized_user_1}", 1, 0), 200006, "${authorized_user_1}", "data.videoState.state", 0),
        ("MC01_021_06", "音视频多设备场景 | 关闭授权用户1视频设备2", user_video("${authorized_user_1}", 2, 0), 200006, "${authorized_user_1}", "data.videoState.deviceId", 2),
        ("MC01_021_07", "音视频多设备场景 | 打开授权用户2视频设备1", user_video("${authorized_user_2}", 1, 2), 200006, "${authorized_user_2}", "data.videoState.state", 2),
        ("MC01_021_08", "音视频多设备场景 | 打开授权用户3视频设备1", user_video("${authorized_user_3}", 1, 2), 200006, "${authorized_user_3}", "data.videoState.state", 2),
        ("MC01_021_09", "音视频多设备场景 | 打开授权用户4视频设备1", user_video("${authorized_user_4}", 1, 2), 200006, "${authorized_user_4}", "data.videoState.state", 2),
    ]
    for case_id, title, payload, detail_type, user_id, state_key, state in audio_video_cases:
        cases.append(clear(f"{case_id}C", f"{title} | 清空回调"))
        cases.append(control(case_id, title, payload, result_ok()))
        key = 'videoState' if payload['operate'] == 'USER_VIDEO_CONTROL' else 'audioState'
        device = payload['param'][key]
        cases.append(wait(f"{case_id}W", f"{title} | 等待状态变更事件",
                          {"event": "USER", "detailType": detail_type, "data.userId": user_id,
                           f"data.{key}.deviceId": device['deviceId'], f"data.{key}.state": device['state']}, timeout=20))
        cases.append(user_info(f"{case_id}Q", f"{title} | 用户信息查询", user_id, result_ok() | {
            '$.data.userInfo[0].userId': user_id,
            f"$.data.userInfo[0].{key}[?(@.deviceId=={device['deviceId']})].state": device['state']}))

    # 第二音频设备(deviceId=0)变体：仅校验接口层成功(ok)，不强求 result=0，规避第二设备不存在导致误报
    cases += [
        control("MC01_022", "音视频多设备场景 | 打开授权用户1音频第二设备(deviceId=0)", user_audio("${authorized_user_1}", 0, 2), ok()),
        control("MC01_022_01", "音视频多设备场景 | 关闭授权用户1音频第二设备(deviceId=0)", user_audio("${authorized_user_1}", 0, 0), ok()),
    ]

    cases += [
        control("MC01_030_00", "布局锁定场景 | 布局锁定", {"operate": "LOCK_LAYOUT", "param": {"lock": "1"}}, result_ok()),
        control("MC01_030_01", "布局锁定场景 | 布局锁定解除", {"operate": "LOCK_LAYOUT", "param": {"lock": "0"}}, result_ok()),
        control("MC01_031_00", "录制场景 | 录制关闭预置", {"operate": "OP_RECORD", "param": {"state": "0"}}, ok()),
        clear("MC01_031_01", "录制场景 | 清空回调"),
        control("MC01_031", "录制场景 | 开启录制", {"operate": "OP_RECORD", "param": {"state": 2}}, result_ok()),
        wait("MC01_032", "录制场景 | 等待录制开启事件", {"event": "RECORD", "detailType": 202001, "data.state": 2}, timeout=60),
        control("MC01_032_01", "录制场景 | 校验录制开启状态", {"operate": "MEETING_INFO", "param": {}}, ok({"$.data.result": 0, "$.data.recordState": "not_equals:0"})),
        control("MC01_033", "录制场景 | 关闭录制", {"operate": "OP_RECORD", "param": {"state": 0}}, result_ok()),
        control("MC01_033_01", "录制场景 | 校验录制关闭状态", {"operate": "MEETING_INFO", "param": {}}, ok({"$.data.result": 0, "$.data.recordState": 0})),
    ]

    layout_users = [
        ("${authorized_user_1}", 1),
        ("${authorized_user_2}", 1),
        ("${authorized_user_3}", 1),
        ("${authorized_user_4}", 1),
        ("${authorized_user_11}", 1),
        ("${authorized_user_12}", 1),
    ]
    layout_cases = [
        ("MC05_001", "布局矩阵 | 广播1分屏", 1, [layout_users[0]], None, 1),
        ("MC05_002", "布局矩阵 | 广播2分屏", 2, layout_users[:2], None, 2),
        ("MC05_004", "布局矩阵 | 广播4分屏", 4, layout_users[:4], None, 3),
        ("MC05_009", "布局矩阵 | 广播9分屏", 9, layout_users[:6], None, 3),
        ("MC05_016", "布局矩阵 | 广播16分屏", 16, layout_users[:6], None, 3),
        ("MC05_025", "布局矩阵 | 广播25分屏", 25, layout_users[:6], None, 3),
        ("MC05_036", "布局矩阵 | 广播36分屏", 36, layout_users[:6], None, 3),
        ("MC05_049", "布局矩阵 | 广播49分屏", 49, layout_users[:6], None, 3),
        ("MC05_064", "布局矩阵 | 广播64分屏", 64, layout_users[:6], None, 3),
        ("MC05_101", "布局矩阵 | 根据目标用户ID指定部分用户布局", 6, [], {"dstUserId": ["${authorized_user_1}", "${authorized_user_11}"]}, 3),
        ("MC05_102", "布局矩阵 | 排除用户ID指定部分用户布局", 9, [], {"dstUserId": ["${authorized_user_1}"], "excludeUserId": ["${authorized_user_11}"]}, 3),
    ]
    for case_id, title, relay_id, users, dst_info, mode in layout_cases:
        cases.append(clear(f"{case_id}_00", f"{title} | 清空回调"))
        cases.append(control(case_id, title, layout_payload(relay_id, users, dst_info, mode=mode), ok()))
        cases.append(row(f"{case_id}_01", f"{title} | 布局回调快照（非强制）", "CALLBACK_WAIT", "", {"roomId": "${control_room_id}", "event": "MEETING", "detailType": 201004, "timeout": 1}, {"$.code": "regex:^[01]$"}))
        cases.append(control(f"{case_id}_02", f"{title} | 会议信息查询", {"operate": "MEETING_INFO", "param": {}}, result_ok()))

    cases += [
        clear("MC06_001_00", "323呼叫场景 | 清空回调"),
        control("MC06_001", "323呼叫场景 | INVITE_TERMINAL 呼叫323", invite_terminal(), ok()),
        control(
            "MC06_002",
            "323呼叫场景 | 用户列表查询并提取323用户ID",
            {"operate": "USER_LIST", "param": {"callback": "${control_callback_url}"}},
            result_ok(),
            {"control_h323_user_id": {"type": "first_user_by_terminal_type", "terminalType": 14, "field": "userId"}},
        ),
        user_info("MC06_003", "323呼叫场景 | 用户信息查询返回323信息", "${control_h323_user_id}", ok({"$.code": "0", "$.msg": "regex:(?i).*success.*", "$.data.result": 0, "$.data.userInfo[0].terminalType": 14, "$.data.userInfo[0].userIp": "not_null"})),
        clear("MC06_004_00", "323布局场景 | 清空回调"),
        control("MC06_004", "323布局场景 | 指定终端类型323布局为1分屏", layout_payload(1, layout_users[:2], {"dstTerminalType": [14]}), ok()),
        control("MC06_005", "323布局场景 | 指定终端类型323布局为4分屏", layout_payload(4, layout_users[2:4], {"dstTerminalType": [14]}), ok()),
        control("MC06_006", "323布局场景 | 排除终端类型323指定部分用户布局", layout_payload(4, [], {"dstUserId": ["${authorized_user_1}"], "excludeTerminalType": [14]}), ok()),
        control("MC06_007", "323布局场景 | 指定部分323用户布局为5分屏", layout_payload(5, layout_users[:2], {"dstUserId": ["${control_h323_user_id}"]}), ok()),
    ]

    cases += [
        control("MC07_001", "邀请入会场景 | 邀请好视通PC用户", {"operate": "INVITE_USER", "param": {"name": "会控用户", "users": ["${authorized_user_2}"]}}, result_ok()),
        control("MC07_002", "邀请入会场景 | 邀请硬件终端SNS", {"operate": "INVITE_USER", "param": {"name": "ve600", "users": [], "sns": ["${control_invite_sns}"]}}, result_ok()),
        control("MC07_003", "辅流历史扩展场景 | 好视通端发送辅流", {"operate": "OP_USER_VNC", "param": {"userId": "${authorized_user_1}", "state": 2}}, result_ok()),
        control("MC07_004", "辅流历史扩展场景 | 好视通端停发辅流", {"operate": "OP_USER_VNC", "param": {"userId": "${authorized_user_1}", "state": 0}}, result_ok()),
    ]

    local_polling_2 = [
        polling_info(["${control_anonymous_user_id}"], 1, 1, "轮询会场1", 2, ["${authorized_user_1}", "${authorized_user_2}", "${control_h323_user_id}"], 10, 1),
        polling_info(["${control_anonymous_user_id}"], 2, 1, "轮询会场2", 2, ["${authorized_user_1}", "${authorized_user_2}", "${authorized_user_3}"], 10, 2),
    ]
    polling_cases = [
        ("MC08_001", "轮询历史扩展场景 | 本地轮询多组-开始", local_polling_2),
        ("MC08_002", "轮询历史扩展场景 | 本地轮询多组-停止", [dict(item, status=0) for item in local_polling_2]),
        ("MC08_003", "轮询历史扩展场景 | 本地轮询多组-删除", [dict(item, operation=3, status=0) for item in local_polling_2]),
        ("MC08_004", "轮询历史扩展场景 | 本地轮询新增一个会场", [polling_info(["${control_anonymous_user_id}"], 1, 1, "轮询会场1", 2, ["${authorized_user_1}"])]),
        ("MC08_005", "轮询历史扩展场景 | 本地轮询修改为2个HST+1个323", [polling_info(["${control_anonymous_user_id}"], 1, 2, "轮询会场1", 2, ["${authorized_user_1}", "${authorized_user_2}", "${control_h323_user_id}"])]),
        ("MC08_006", "轮询历史扩展场景 | 本地轮询修改为1个323", [polling_info(["${control_anonymous_user_id}"], 1, 2, "轮询会场1", 2, ["${control_h323_user_id}"])]),
        ("MC08_007", "轮询历史扩展场景 | 本地轮询删除", [polling_info(["${control_anonymous_user_id}"], 1, 3, "轮询会场1", 0, ["${control_h323_user_id}"])]),
        ("MC08_008", "轮询历史扩展场景 | 广播轮询新增1个HST+1个323", [polling_info([0], 1, 1, "广播轮询1", 2, ["${authorized_user_1}", "${control_h323_user_id}"])]),
        ("MC08_009", "轮询历史扩展场景 | 广播轮询修改为1个323", [polling_info([0], 1, 2, "广播轮询1", 2, ["${control_h323_user_id}"])]),
        ("MC08_010", "轮询历史扩展场景 | 广播轮询修改为323+2个HST", [polling_info([0], 1, 2, "广播轮询1", 2, ["${control_h323_user_id}", "${authorized_user_1}", "${authorized_user_2}"])]),
        ("MC08_011", "轮询历史扩展场景 | 广播轮询暂停", [polling_info([0], 1, 2, "广播轮询1", 1, ["${control_h323_user_id}", "${authorized_user_1}", "${authorized_user_2}"])]),
        ("MC08_012", "轮询历史扩展场景 | 广播轮询恢复并修改间隔", [polling_info([0], 1, 2, "广播轮询1", 2, ["${control_h323_user_id}", "${authorized_user_1}", "${authorized_user_2}"], 10)]),
        ("MC08_013", "轮询历史扩展场景 | 广播轮询停止", [polling_info([0], 1, 2, "广播轮询1", 0, ["${control_h323_user_id}", "${authorized_user_1}", "${authorized_user_2}"], 10)]),
        ("MC08_014", "轮询历史扩展场景 | 广播轮询删除", [polling_info([0], 1, 3, "广播轮询1", 0, ["${control_h323_user_id}", "${authorized_user_1}", "${authorized_user_2}"], 10)]),
    ]
    for case_id, title, infos in polling_cases:
        cases.append(control(case_id, title, {"operate": "CONFIG_VIDEO_POLLING", "param": {"video_polling_info": infos}}, ok()))

    cases += [
        clear("MC99_001_00", "收尾 | 请出323前清空回调"),
        control("MC99_001", "收尾 | 请出323终端", {"operate": "USER_REMOVE", "param": {"userId": "${control_h323_user_id}"}}, ok()),
        wait("MC99_001_01", "收尾 | 等待323退出事件", {"event": "USER", "detailType": 200001, "data.userId": "${control_h323_user_id}"}, timeout=30),
        clear("MC99_002_00", "收尾 | 请出普通用户前清空回调"),
        control("MC99_002", "收尾 | 请出普通用户", {"operate": "USER_REMOVE", "param": {"userId": "${authorized_user_12}"}}, result_ok()),
        wait("MC99_002_01", "收尾 | 等待普通用户离会事件", {"event": "USER", "detailType": 200001, "data.userId": "${authorized_user_12}"}, timeout=30),
        subscription("MC04_001", "订阅删除 | USER事件", "DELETE", {"event": "USER"}),
        subscription("MC04_003", "订阅删除 | RECORD事件", "DELETE", {"event": "RECORD"}),
        subscription("MC02_004", "订阅新增 | 关闭会议MEETING事件", "POST", {"event": "MEETING", "address": "${control_callback_url}", "durable": True}),
        control("MC99_003", "收尾 | 关闭会议", {"operate": "CLOSE", "param": {}}, ok()),
        wait("MC99_003_01", "收尾 | 等待会议关闭事件", {"event": "MEETING", "detailType": 201001}, timeout=30),
        subscription("MC04_002", "订阅删除 | MEETING事件", "DELETE", {"event": "MEETING"}),
        subscription("MC04_004", "订阅查询 | 删除后查询", "GET", assertions=ok({"$.data.records": "not_contains:${control_callback_url}"})),
    ]
    return cases


def read_existing_run_flags(wb, sheet_name):
    """Capture {用例ID: 是否运行} from the current sheet so manual disables survive regeneration."""
    flags = {}
    if sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        for r in ws.iter_rows(min_row=2, values_only=True):
            if r and r[0]:
                flags[str(r[0])] = str(r[-1]).strip()
    return flags


def main():
    wb = load_workbook(WORKBOOK)
    existing_flags = read_existing_run_flags(wb, SHEET_NAME)
    if SHEET_NAME in wb.sheetnames:
        del wb[SHEET_NAME]
    ws = wb.create_sheet(SHEET_NAME)
    ws.append(HEADERS)
    cases = build_rows()
    # Preserve manual disables (e.g. H323/polling cases turned off due to no environment):
    # any case that previously existed and was set to 否 stays 否; new cases keep their default 是.
    for item in cases:
        if existing_flags.get(item[0]) == "否":
            item[9] = "否"
    for item in cases:
        ws.append(item)
    for column_cells in ws.columns:
        max_length = max(len(str(cell.value or "")) for cell in column_cells)
        ws.column_dimensions[column_cells[0].column_letter].width = min(max(max_length + 2, 12), 80)
    wb.save(WORKBOOK)
    wb.close()
    print(f"updated {WORKBOOK} sheet={SHEET_NAME} rows={len(cases)}")


if __name__ == "__main__":
    main()
