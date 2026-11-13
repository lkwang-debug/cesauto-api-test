from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


ROOT = Path("E:/VSCode_Project/公有云用例设计")
WORKBOOK = ROOT / "私有云服务器地址上报_新版用例设计与测试用例.xlsx"
HEADERS = [
    "CaseName（用例名称）",
    "Importance（用例级别）",
    "Preconditions（前置条件）",
    "StepActions（步骤）",
    "ExpectedResults（期望结果）",
]

REPORT_FIELDS = "产品ID、客户端版本、客户端IP、客户端地域、服务器地址、服务器地域、端口、房间号、安装时间、规则ID、匹配类型、风险等级、上报时间、安装时间/第一次打开app的时间"
MEDIUM = "客户端/移动端正常入会，音视频和屏幕共享可用，弹窗提示：当前配置的私有云服务器存在安全风险，请确认服务器来源可靠后继续使用。"
HIGH = "客户端/移动端允许入会，音视频正常，屏幕共享入口置灰或点击不可用，弹窗提示：当前私有云服务器安全风险较高，屏幕共享功能已禁用。"
CRITICAL = "客户端/移动端禁止登录和入会，弹窗提示：当前私有云服务器存在极高安全风险，为保障账号和数据安全，客户端/移动端 将退出；倒计时5S后退出到登录/入会界面。"


def lines(*items: str) -> str:
    return "\n".join(f"{idx}. {item}" for idx, item in enumerate(items, 1))


def style_sheet(ws) -> None:
    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    thin = Side(style="thin", color="D9E2F3")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = border
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    widths = [46, 16, 76, 92, 108]
    for idx, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def find_sheet(wb, prefix: str):
    for ws in wb.worksheets:
        if ws.title.startswith(prefix):
            return ws
    raise KeyError(prefix)


def existing_names(ws) -> set[str]:
    return {str(ws.cell(row, 1).value or "") for row in range(2, ws.max_row + 1)}


def append_if_missing(ws, row: list[str]) -> None:
    if row[0] not in existing_names(ws):
        ws.append(row)


def update_t_sheet(wb) -> None:
    ws = find_sheet(wb, "T_")
    rows = [
        [
            "T08 iOS使用第一次启动时间",
            "3",
            lines("已获取 iOS 客户端测试包和 BOSS 登录账号", "iOS 客户端首次安装后未启动过，私有云服务器地址可用"),
            lines("iOS 客户端首次启动，记录首次启动时间", "进入服务器设置，填写私有云服务器地址 auto-private.test.local、端口1089并保存", "客户端使用邀请码入会，入会后进行屏幕共享", "BOSS后台-私有云上报记录按房间号查询"),
            lines("BOSS后台-私有云上报记录新增一条记录，上报内容包含："+REPORT_FIELDS, "安装时间/第一次打开app的时间显示为 iOS 首次启动时间", "客户端/移动端按命中风险等级正常执行对应入会、提示和功能限制"),
        ],
        [
            "T09 iOS升级后第一次启动时间不变",
            "3",
            lines("iOS 已安装旧版本并完成首次启动，已记录旧版本首次启动时间", "准备升级到支持私有云上报的新版本"),
            lines("iOS 客户端从旧版本升级到支持上报版本", "升级后启动客户端并配置私有云服务器地址 auto-private.test.local:1089", "客户端使用邀请码入会", "BOSS后台-私有云上报记录按房间号查询"),
            lines("如果旧版本从未上报，升级到支持上报版本后第一次会记录启动时间", "如果旧版本已记录第一次启动时间，升级后该时间不变，不因升级刷新", "BOSS 上报记录中安装时间/第一次打开app的时间符合上述规则"),
        ],
        [
            "T10 iOS卸载重装后重新写入第一次启动时间",
            "3",
            lines("iOS 客户端已安装并记录过第一次启动时间", "可执行卸载重装操作"),
            lines("卸载 iOS 客户端并重新安装", "重新安装后首次启动客户端，记录新的首次启动时间", "配置私有云服务器地址并使用邀请码入会", "BOSS后台-私有云上报记录按房间号查询"),
            lines("卸载重装后重新写入第一次启动时间", "BOSS 上报记录中安装时间/第一次打开app的时间为重装后的首次启动时间", "客户端/移动端按命中风险等级执行对应处置"),
        ],
        [
            "T11 Android使用第一次安装时间",
            "3",
            lines("已获取 Android 客户端测试包和 BOSS 登录账号", "Android 客户端首次安装，私有云服务器地址可用"),
            lines("Android 客户端首次安装后记录安装时间", "启动客户端，配置私有云服务器地址 auto-private.test.local:1089", "客户端使用邀请码入会并进行屏幕共享", "升级客户端版本后再次入会并查询上报记录"),
            lines("Android 上报字段使用第一次安装时间", "升级后第一次安装时间不变，不因升级刷新", "BOSS 上报记录中安装时间显示为第一次安装时间，客户端行为按命中风险等级处理"),
        ],
        [
            "T12 Windows使用第一次启动时间且本地记录未删则永久保持",
            "3",
            lines("已获取 Windows 客户端测试包和 BOSS 登录账号", "Windows 客户端本地首次启动记录未删除"),
            lines("Windows 客户端首次启动，记录第一次启动时间", "配置私有云服务器地址 auto-private.test.local:1089 并入会", "关闭后重新打开或升级客户端，再次入会", "BOSS后台-私有云上报记录查询两次记录"),
            lines("Windows 使用第一次启动时间作为上报时间来源", "只要本地首次启动记录不删除，后续重新打开或升级后该时间永久保持不变", "BOSS 上报记录中安装时间/第一次打开app的时间保持首次启动时间"),
        ],
    ]
    for item in rows:
        append_if_missing(ws, item)


def update_a_sheet(wb) -> None:
    ws = find_sheet(wb, "A_")
    for row in range(2, ws.max_row + 1):
        name = str(ws.cell(row, 1).value or "")
        if name == "完全匹配优先级最高":
            ws.cell(row, 1).value = "客户端安装地域匹配优先级最高"
            ws.cell(row, 3).value = lines("已获取有效 BOSS 登录账号和客户端/移动端测试账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险规则")
            ws.cell(row, 4).value = lines(
                "创建客户端安装地域匹配规则A：限制使用时间=首次启动/安装后7天内，地域=中国/广东，风险等级=HIGH，状态启用，优先级100",
                "创建完全匹配规则B：服务器地址192.168.3.212，风险等级=MEDIUM，状态启用，优先级1",
                "创建正则匹配规则C：192.168.3.X，风险等级=LOW，状态启用，优先级1",
                "创建地域匹配规则D：中国，风险等级=LOW，状态启用，优先级1，并确认 DEFAULT 规则启用",
                "客户端/移动端满足规则A的第一次启动/安装时间和中国/广东地域条件，设置服务器地址192.168.3.212:1089后入会",
            )
            ws.cell(row, 5).value = lines(
                "客户端安装地域匹配优先级最高，优先命中规则A",
                "命中规则A后不再继续匹配完全匹配、正则匹配、地域匹配和默认规则",
                "BOSS后台-私有云上报记录新增记录，匹配类型为客户端安装地域匹配，风险等级为HIGH，上报内容包含："+REPORT_FIELDS,
                HIGH,
            )
        if name == "A12 同类型匹配规则，优先级数值小的优先级越高-正在匹配规则":
            ws.cell(row, 1).value = "A12 同类型匹配规则，优先级数值小的优先级越高-正则匹配规则"

    append_if_missing(ws, [
        "当客户端安装地域匹配不到，能正常匹配到完全匹配",
        "3",
        lines("已获取有效 BOSS 登录账号和客户端/移动端测试账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险规则"),
        lines(
            "创建客户端安装地域匹配规则A：限制使用时间=首次启动/安装后7天内，地域=中国/广东，风险等级=HIGH，状态启用，优先级100",
            "创建完全匹配规则B：服务器地址192.168.3.212，风险等级=MEDIUM，状态启用，优先级100",
            "客户端/移动端使用不满足规则A的地域或首次启动/安装时间超过7天",
            "客户端/移动端设置服务器地址192.168.3.212:1089并使用邀请码入会",
            "BOSS后台-私有云上报记录按服务器地址查询",
        ),
        lines(
            "客户端安装地域匹配规则A不命中",
            "继续向后匹配并正常命中完全匹配规则B",
            "BOSS后台-私有云上报记录新增记录，匹配类型为完全匹配，风险等级为MEDIUM，上报内容包含："+REPORT_FIELDS,
            MEDIUM,
        ),
    ])


def update_b_sheet(wb) -> None:
    ws = find_sheet(wb, "B_")
    rows = [
        [
            "B22 新增客户端安装地域规则-国家级别",
            "3",
            lines("已获取有效 BOSS 登录账号和客户端/移动端测试账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险规则"),
            lines(
                "点击新增，匹配类型选择客户端安装地域匹配",
                "限制使用时间填写首次启动/安装后7天内，地域级别选择国家级别，地域填写中国，风险等级选择MEDIUM，状态启用，优先级100",
                "客户端/移动端首次启动/安装时间在7天内，客户端地域为中国，设置私有云服务器地址并入会",
                "BOSS后台-私有云上报记录按房间号查询",
            ),
            lines("BOSS后台-私有云上报记录新增记录，匹配类型为客户端安装地域匹配，风险等级为MEDIUM，上报内容包含："+REPORT_FIELDS, MEDIUM),
        ],
        [
            "B23 新增客户端安装地域规则-省级级别",
            "3",
            lines("已获取有效 BOSS 登录账号和客户端/移动端测试账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险规则"),
            lines(
                "点击新增，匹配类型选择客户端安装地域匹配",
                "限制使用时间填写首次启动/安装后7天内，地域级别选择省级级别，地域填写中国/广东，风险等级选择HIGH，状态启用，优先级100",
                "客户端/移动端首次启动/安装时间在7天内，客户端地域为中国/广东，设置私有云服务器地址并入会",
                "入会后尝试屏幕共享",
                "BOSS后台-私有云上报记录按房间号查询",
            ),
            lines("BOSS后台-私有云上报记录新增记录，匹配类型为客户端安装地域匹配，风险等级为HIGH，上报内容包含："+REPORT_FIELDS, HIGH),
        ],
        [
            "B24 客户端安装地域规则-限制使用时间内命中",
            "3",
            lines("已获取有效 BOSS 登录账号和客户端/移动端测试账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险规则"),
            lines(
                "新增客户端安装地域匹配规则：限制使用时间=首次启动/安装后7天内，地域=中国，风险等级=HIGH，状态启用，优先级100",
                "准备首次启动/安装时间在7天内的客户端/移动端",
                "客户端/移动端设置私有云服务器地址并入会，入会后尝试屏幕共享",
                "BOSS后台-私有云上报记录按房间号查询",
            ),
            lines("客户端满足限制使用时间，命中客户端安装地域匹配规则", "BOSS后台-私有云上报记录匹配类型为客户端安装地域匹配，风险等级为HIGH", HIGH),
        ],
        [
            "B25 客户端安装地域规则-超过限制使用时间不命中",
            "3",
            lines("已获取有效 BOSS 登录账号和客户端/移动端测试账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险规则"),
            lines(
                "新增客户端安装地域匹配规则A：限制使用时间=首次启动/安装后7天内，地域=中国，风险等级=HIGH，状态启用，优先级100",
                "新增完全匹配规则B：服务器地址192.168.3.212，风险等级=MEDIUM，状态启用，优先级100",
                "准备首次启动/安装时间超过7天的客户端/移动端",
                "客户端/移动端设置服务器地址192.168.3.212:1089并入会",
                "BOSS后台-私有云上报记录按服务器地址查询",
            ),
            lines("客户端超过限制使用时间，不命中客户端安装地域匹配规则A", "继续向后匹配并命中完全匹配规则B", "BOSS后台-私有云上报记录匹配类型为完全匹配，风险等级为MEDIUM", MEDIUM),
        ],
        [
            "B26 客户端安装地域规则-地域不匹配不命中",
            "3",
            lines("已获取有效 BOSS 登录账号和客户端/移动端测试账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险规则"),
            lines(
                "新增客户端安装地域匹配规则A：限制使用时间=首次启动/安装后7天内，地域=中国/广东，风险等级=HIGH，状态启用，优先级100",
                "新增完全匹配规则B：服务器地址192.168.3.213，风险等级=LOW，状态启用，优先级100",
                "客户端/移动端首次启动/安装时间在7天内，但客户端地域为中国/北京",
                "客户端/移动端设置服务器地址192.168.3.213:1089并入会，入会后尝试屏幕共享",
                "BOSS后台-私有云上报记录按服务器地址查询",
            ),
            lines("客户端地域不满足规则A，不命中客户端安装地域匹配", "继续向后匹配并命中完全匹配规则B", "BOSS后台-私有云上报记录匹配类型为完全匹配，风险等级为LOW", "客户端/移动端正常入会，音视频正常，屏幕共享可用，不弹风险提示。"),
        ],
        [
            "B27 客户端安装地域规则-不同风险等级处置",
            "3",
            lines("已获取有效 BOSS 登录账号和客户端/移动端测试账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险规则"),
            lines(
                "分别新增三条客户端安装地域匹配规则：地域=中国/广东，限制使用时间=7天内，风险等级分别为MEDIUM、HIGH、CRITICAL，状态启用",
                "分别使用满足时间和地域条件的客户端/移动端触发三次入会",
                "每次入会后观察弹窗、音视频、屏幕共享和是否退出",
                "BOSS后台-私有云上报记录按房间号查询三次记录",
            ),
            lines("MEDIUM 记录匹配类型为客户端安装地域匹配，风险等级为MEDIUM，"+MEDIUM, "HIGH 记录匹配类型为客户端安装地域匹配，风险等级为HIGH，"+HIGH, "CRITICAL 记录匹配类型为客户端安装地域匹配，风险等级为CRITICAL，"+CRITICAL),
        ],
    ]
    for item in rows:
        append_if_missing(ws, item)


def validate(wb) -> None:
    t = find_sheet(wb, "T_")
    a = find_sheet(wb, "A_")
    b = find_sheet(wb, "B_")
    all_t_names = "\n".join(str(t.cell(row, 1).value or "") for row in range(2, t.max_row + 1))
    for token in ["T08 iOS使用第一次启动时间", "T09 iOS升级后第一次启动时间不变", "T10 iOS卸载重装后重新写入第一次启动时间", "T11 Android使用第一次安装时间", "T12 Windows使用第一次启动时间且本地记录未删则永久保持"]:
        assert token in all_t_names, token

    all_a_names = "\n".join(str(a.cell(row, 1).value or "") for row in range(2, a.max_row + 1))
    assert "客户端安装地域匹配优先级最高" in all_a_names
    assert "当客户端安装地域匹配不到，能正常匹配到完全匹配" in all_a_names
    assert "完全匹配优先级最高" not in all_a_names
    assert "正在匹配规则" not in all_a_names

    all_b_names = "\n".join(str(b.cell(row, 1).value or "") for row in range(2, b.max_row + 1))
    for case_id in [f"B{idx}" for idx in range(22, 28)]:
        assert case_id in all_b_names, case_id

    for ws in [t, a, b]:
        for row in range(2, ws.max_row + 1):
            assert str(ws.cell(row, 2).value or "") in {"1", "2", "3"}, (ws.title, row, ws.cell(row, 2).value)
            expected = str(ws.cell(row, 5).value or "")
            for forbidden in ["DB", "数据库", "t_report_record", "t_risk_rule", "version_id"]:
                assert forbidden not in expected, (ws.title, row, forbidden)

    text = "\n".join(
        "" if value is None else str(value)
        for ws in [t, a, b]
        for row in ws.iter_rows(values_only=True)
        for value in row
    )
    for token in ["客户端安装地域匹配", "限制使用时间", "国家级别", "省级级别", "第一次启动时间", "第一次安装时间", "第一次打开app的时间"]:
        assert token in text, token


def main() -> None:
    wb = load_workbook(WORKBOOK)
    update_t_sheet(wb)
    update_a_sheet(wb)
    update_b_sheet(wb)
    for ws in wb.worksheets:
        style_sheet(ws)
    validate(wb)
    wb.save(WORKBOOK)
    print("updated:", WORKBOOK)


if __name__ == "__main__":
    main()
