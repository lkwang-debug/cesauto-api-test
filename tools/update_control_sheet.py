#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json
from pathlib import Path

import openpyxl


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


def ok_assert(extra=None):
    data = {
        "$.code": "0",
        "$.msg": "regex:(?i).*success.*",
    }
    if extra:
        data.update(extra)
    return data


def control_case(case_id, title, payload, assertions=None, run="是", extract=None):
    return [
        case_id,
        title,
        "POST",
        "/api/v1/control/${control_room_id}",
        dumps({}),
        dumps(payload),
        dumps(extract or {}),
        dumps(assertions or ok_assert()),
        dumps({}),
        run,
    ]


def callback_case(case_id, title, method, data, assertions=None, run="是"):
    return [
        case_id,
        title,
        method,
        "",
        dumps({}),
        dumps(data),
        dumps({}),
        dumps(assertions or ok_assert()),
        dumps({}),
        run,
    ]


def subscription_case(case_id, title, method, path, data, assertions=None, run="是"):
    return [
        case_id,
        title,
        method,
        path,
        dumps({}),
        dumps(data),
        dumps({}),
        dumps(assertions or ok_assert()),
        dumps({}),
        run,
    ]


def rows():
    common_result = ok_assert({"$.data.result": 0})
    no_data_ok = ok_assert()
    wait_meeting_rename = {"roomId": "${control_room_id}", "event": "MEETING", "detailType": 201005, "timeout": 15}
    wait_room_lock = {"roomId": "${control_room_id}", "event": "MEETING", "detailType": 201003, "timeout": 15}
    wait_room_silent = {"roomId": "${control_room_id}", "event": "MEETING", "detailType": 201002, "timeout": 15}
    wait_layout = {"roomId": "${control_room_id}", "event": "MEETING", "detailType": 201004, "timeout": 15}
    wait_user_rename = {
        "roomId": "${control_room_id}",
        "event": "USER",
        "detailType": 200002,
        "data.userId": "${control_live_user_id}",
        "timeout": 15,
    }
    wait_manager = {
        "roomId": "${control_room_id}",
        "event": "USER",
        "detailType": 200003,
        "data.userId": "${control_live_user_id}",
        "timeout": 15,
    }
    wait_presenter = {
        "roomId": "${control_room_id}",
        "event": "USER",
        "detailType": 200004,
        "data.userId": "${control_live_user_id}",
        "timeout": 15,
    }
    wait_audio = {
        "roomId": "${control_room_id}",
        "event": "USER",
        "detailType": 200005,
        "data.userId": "${control_live_user_id}",
        "timeout": 15,
    }
    wait_video = {
        "roomId": "${control_room_id}",
        "event": "USER",
        "detailType": 200006,
        "data.userId": "${control_live_user_id}",
        "timeout": 15,
    }

    cases = [
        callback_case("MC00_001", "清空会控回调缓存", "CALLBACK_CLEAR", {"roomId": "${control_room_id}"}),
        subscription_case(
            "MC02_001",
            "订阅新增 | USER事件",
            "POST",
            "/api/v1/control/${control_room_id}/subscriptions",
            {"event": "USER", "address": "${control_callback_url}", "durable": True},
        ),
        subscription_case(
            "MC02_002",
            "订阅新增 | MEETING事件",
            "POST",
            "/api/v1/control/${control_room_id}/subscriptions",
            {"event": "MEETING", "address": "${control_callback_url}", "durable": True},
        ),
        subscription_case(
            "MC02_003",
            "订阅新增 | RECORD事件",
            "POST",
            "/api/v1/control/${control_room_id}/subscriptions",
            {"event": "RECORD", "address": "${control_callback_url}", "durable": True},
        ),
        subscription_case(
            "MC03_001",
            "订阅查询 | 校验当前会议室订阅存在",
            "GET",
            "/api/v1/control/subscriptions",
            {},
            ok_assert({"$.data.records": "contains:${control_callback_url}"}),
        ),
        control_case(
            "MC01_001",
            "会中控制 | 会议信息查询",
            {"operate": "MEETING_INFO", "param": {}},
            common_result,
        ),
        control_case(
            "MC01_002",
            "会中控制 | 用户列表查询",
            {"operate": "USER_LIST", "param": {"callback": "${control_callback_url}"}},
            common_result,
            extract={"control_live_user_id": "$.data.userInfo[0].userId"},
        ),
        control_case("MC01_003", "会中控制 | 会议锁定", {"operate": "MEETING_LOCK", "param": {"lock": 1}}, no_data_ok),
        callback_case("MC01_004", "会中控制 | 等待会议锁定事件", "CALLBACK_WAIT", wait_room_lock),
        control_case("MC01_005", "会中控制 | 会议锁定解除", {"operate": "MEETING_LOCK", "param": {"lock": 0}}, no_data_ok),
        callback_case("MC01_006", "会中控制 | 等待会议锁定解除事件", "CALLBACK_WAIT", wait_room_lock),
        control_case("MC01_007", "会中控制 | 全体静音", {"operate": "MUTE_ALL", "param": {}}, no_data_ok),
        callback_case("MC01_008", "会中控制 | 等待全体静音事件", "CALLBACK_WAIT", wait_room_silent),
        control_case(
            "MC01_009",
            "会中控制 | 会议重命名",
            {"operate": "MEETING_RENAME", "param": {"roomName": "会控自动化${random_digits}"}},
            no_data_ok,
        ),
        callback_case("MC01_010", "会中控制 | 等待会议重命名事件", "CALLBACK_WAIT", wait_meeting_rename),
        control_case(
            "MC01_011",
            "会中控制 | 字幕设置",
            {
                "operate": "SEND_SUBTITLES",
                "param": {
                    "fontSize": 2,
                    "fontColor": 255,
                    "type": 0,
                    "align": 0,
                    "content": "Hello world",
                    "userId": [0],
                },
            },
            no_data_ok,
        ),
        control_case("MC01_012", "会中控制 | 字幕关闭", {"operate": "CLOSE_SUBTITLE", "param": {}}, no_data_ok),
        control_case(
            "MC01_013",
            "会中控制 | 用户重命名",
            {"operate": "USER_RENAME", "param": {"userId": "${control_live_user_id}", "nickname": "会控${random_digits}"}},
            common_result,
        ),
        callback_case("MC01_014", "会中控制 | 等待用户重命名事件", "CALLBACK_WAIT", wait_user_rename),
        control_case(
            "MC01_015",
            "会中控制 | 设置用户为管理员",
            {"operate": "OP_ROLE_MANAGER", "param": {"userId": "${control_live_user_id}", "state": 2}},
            common_result,
        ),
        callback_case("MC01_016", "会中控制 | 等待用户管理员事件", "CALLBACK_WAIT", wait_manager),
        control_case(
            "MC01_017",
            "会中控制 | 取消用户管理员",
            {"operate": "OP_ROLE_MANAGER", "param": {"userId": "${control_live_user_id}", "state": 0}},
            common_result,
        ),
        control_case(
            "MC01_018",
            "会中控制 | 设置用户为主讲",
            {"operate": "OP_ROLE_PRESENTER", "param": {"userId": "${control_live_user_id}", "state": 2}},
            common_result,
        ),
        callback_case("MC01_019", "会中控制 | 等待用户主讲事件", "CALLBACK_WAIT", wait_presenter),
        control_case(
            "MC01_020",
            "会中控制 | 取消用户主讲",
            {"operate": "OP_ROLE_PRESENTER", "param": {"userId": "${control_live_user_id}", "state": 0}},
            common_result,
        ),
        control_case(
            "MC01_021",
            "会中控制 | 控制用户音频关闭",
            {"operate": "USER_AUDIO_CONTROL", "param": {"userId": "${control_live_user_id}", "audioState": {"deviceId": 1, "state": 0}}},
            common_result,
        ),
        callback_case("MC01_022", "会中控制 | 等待用户音频事件", "CALLBACK_WAIT", wait_audio),
        control_case(
            "MC01_023",
            "会中控制 | 控制用户音频打开",
            {"operate": "USER_AUDIO_CONTROL", "param": {"userId": "${control_live_user_id}", "audioState": {"deviceId": 1, "state": 2}}},
            common_result,
        ),
        control_case(
            "MC01_024",
            "会中控制 | 控制用户视频关闭",
            {"operate": "USER_VIDEO_CONTROL", "param": {"userId": "${control_live_user_id}", "videoState": {"deviceId": 1, "state": 0}}},
            common_result,
        ),
        callback_case("MC01_025", "会中控制 | 等待用户视频事件", "CALLBACK_WAIT", wait_video),
        control_case(
            "MC01_026",
            "会中控制 | 控制用户视频打开",
            {"operate": "USER_VIDEO_CONTROL", "param": {"userId": "${control_live_user_id}", "videoState": {"deviceId": 1, "state": 2}}},
            common_result,
        ),
        control_case(
            "MC01_027",
            "会中控制 | 布局设置",
            {
                "operate": "OP_LAYOUT",
                "param": {
                    "layout": {
                        "mode": 3,
                        "full": 0,
                        "dataActive": 6,
                        "videoRelayId": 1,
                        "fullVideoId": 0,
                        "fullVideoMediaId": 0,
                        "validFullMode": 0,
                        "videoInfo": [{"userId": "${control_live_user_id}", "mediaId": 1, "pos": 1}],
                    }
                },
            },
            no_data_ok,
        ),
        callback_case("MC01_028", "会中控制 | 等待布局变更事件", "CALLBACK_WAIT", wait_layout),
        subscription_case(
            "MC04_001",
            "订阅删除 | USER事件",
            "DELETE",
            "/api/v1/control/${control_room_id}/subscriptions",
            {"event": "USER"},
        ),
        subscription_case(
            "MC04_002",
            "订阅删除 | MEETING事件",
            "DELETE",
            "/api/v1/control/${control_room_id}/subscriptions",
            {"event": "MEETING"},
        ),
        subscription_case(
            "MC04_003",
            "订阅删除 | RECORD事件",
            "DELETE",
            "/api/v1/control/${control_room_id}/subscriptions",
            {"event": "RECORD"},
        ),
        subscription_case(
            "MC04_004",
            "订阅查询 | 删除后查询",
            "GET",
            "/api/v1/control/subscriptions",
            {},
            ok_assert({"$.data.records": "not_contains:${control_callback_url}"}),
        ),
        control_case("MC99_001", "高风险禁跑 | 关闭会议", {"operate": "CLOSE", "param": {}}, no_data_ok, run="否"),
        control_case(
            "MC99_002",
            "高风险禁跑 | 请出用户",
            {"operate": "USER_REMOVE", "param": {"userId": "${control_live_user_id}"}},
            no_data_ok,
            run="否",
        ),
        control_case("MC99_003", "高风险禁跑 | 开启录制", {"operate": "OP_RECORD", "param": {"state": 2}}, no_data_ok, run="否"),
        control_case(
            "MC99_004",
            "高风险禁跑 | 邀请用户入会",
            {"operate": "INVITE_USER", "param": {"name": "会控用户", "users": ["${authorized_user_2}"]}},
            common_result,
            run="否",
        ),
        control_case(
            "MC99_005",
            "高风险禁跑 | 终端呼叫",
            {
                "operate": "INVITE_TERMINAL",
                "param": {
                    "callback": "${control_callback_url}",
                    "callType": 2,
                    "callInfo": [{"calleeNumber": "192.168.3.9", "calleeNickname": "huawei323", "calleeUserId": "0"}],
                },
            },
            no_data_ok,
            run="否",
        ),
        control_case(
            "MC99_006",
            "高风险禁跑 | 添加拉流地址",
            {
                "operate": "PULL_STREAM_ADD",
                "param": {
                    "userName": "监控摄像头",
                    "leaveMode": 0,
                    "protocolParam": "{\"streamType\":\"rtsp\",\"streamAddr\":\"rtsp://127.0.0.1:554/live\"}",
                },
            },
            common_result,
            run="否",
        ),
        control_case(
            "MC99_007",
            "高风险禁跑 | 轮询配置",
            {
                "operate": "CONFIG_VIDEO_POLLING",
                "param": {
                    "video_polling_info": [
                        {
                            "viewerId": [0],
                            "id": 1,
                            "operation": 1,
                            "name": "广播轮询1",
                            "interval": 5,
                            "screen": 0,
                            "window": 0,
                            "status": 2,
                            "userId": ["${control_live_user_id}", "${authorized_user_2}"],
                        }
                    ]
                },
            },
            no_data_ok,
            run="否",
        ),
    ]
    callback_wait_disabled = {"MC01_022", "MC01_025", "MC01_028"}
    for case in cases:
        if case[0] in callback_wait_disabled:
            case[-1] = "否"
    return cases


def main():
    workbook = openpyxl.load_workbook(WORKBOOK)
    if SHEET_NAME in workbook.sheetnames:
        del workbook[SHEET_NAME]
    sheet = workbook.create_sheet(SHEET_NAME)
    sheet.append(HEADERS)
    for row in rows():
        sheet.append(row)
    for column_cells in sheet.columns:
        max_length = max(len(str(cell.value or "")) for cell in column_cells)
        sheet.column_dimensions[column_cells[0].column_letter].width = min(max(max_length + 2, 12), 80)
    workbook.save(WORKBOOK)
    workbook.close()
    print(f"updated {WORKBOOK} sheet={SHEET_NAME} rows={len(rows())}")


if __name__ == "__main__":
    main()
