from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


ROOT = Path("E:/VSCode_Project/公有云用例设计")
WORKBOOK = ROOT / "私有云服务器地址上报_新版用例设计与测试用例.xlsx"
SHEET_NAME = "多server地址上报"
HEADERS = [
    "CaseName（用例名称）",
    "Importance（用例级别）",
    "Preconditions（前置条件）",
    "StepActions（步骤）",
    "ExpectedResults（期望结果）",
]

REPORT_FIELDS = (
    "产品ID、客户端版本、客户端IP、客户端地域、服务器地址、服务器地域、端口、房间号、安装时间、"
    "规则ID、匹配类型、风险等级、上报时间、安装时间/第一次打开app的时间"
)
LOW = "客户端/移动端正常入会，音视频正常，屏幕共享可用，不弹风险提示。"
MEDIUM = "客户端/移动端正常入会，音视频和屏幕共享可用，弹窗提示：当前配置的私有云服务器存在安全风险，请确认服务器来源可靠后继续使用。"
HIGH = "客户端/移动端允许入会，音视频正常，屏幕共享入口置灰或点击不可用，弹窗提示：当前私有云服务器安全风险较高，屏幕共享功能已禁用。"
CRITICAL = "客户端/移动端禁止登录和入会，弹窗提示：当前私有云服务器存在极高安全风险，为保障账号和数据安全，客户端/移动端 将退出；倒计时5S后退出到登录/入会界面。"


def lines(*items: str) -> str:
    return "\n".join(f"{idx}. {item}" for idx, item in enumerate(items, 1))


def row(name: str, importance: str, pre: str, steps: str, expected: str) -> list[str]:
    return [name, importance, pre, steps, expected]


def base_pre(extra: str) -> str:
    return lines(
        "已获取有效 BOSS 登录账号和客户端/移动端测试账号",
        "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险规则，按用例要求准备风险规则",
        "如用例涉及排序，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险等级，按用例要求确认或调整 sort_order",
        extra,
    )


def expected_records(count: int, final_level: str, client_behavior: str, detail: str) -> str:
    return lines(
        f"BOSS后台-私有云上报记录按房间号查询，生成 {count} 条有效上报记录，上报内容包含：{REPORT_FIELDS}",
        detail,
        f"客户端/移动端最终按风险等级排序最高的 {final_level} 处理",
        client_behavior,
    )


def build_cases() -> list[list[str]]:
    return [
        row(
            "MS01 单地址 server 上报",
            "2",
            base_pre("确认默认中国地域规则启用，风险等级 LOW。"),
            lines(
                "客户端/移动端只配置一个私有云服务器地址 114.114.114.114:1089",
                "使用邀请码入会，入会后进行音视频和屏幕共享",
                "BOSS后台-私有云上报记录按房间号和服务器地址查询",
            ),
            expected_records(1, "LOW", LOW, "该记录命中中国地域规则，匹配类型为地域匹配，风险等级为 LOW。"),
        ),
        row(
            "MS02 内网地址 + 域名",
            "3",
            base_pre("确认 10.20.30.40 命中 LOW；新增或确认域名 risk-domain.test.local 命中 MEDIUM 或 HIGH 规则。"),
            lines(
                "客户端/移动端同时配置 server 地址：10.20.30.40:1089、risk-domain.test.local:1089",
                "使用邀请码入会，入会后尝试音视频和屏幕共享",
                "BOSS后台-私有云上报记录按房间号查询两条记录",
            ),
            expected_records(
                2,
                "较高风险等级",
                "若域名命中 MEDIUM，则客户端弹中风险提示且屏幕共享可用；若域名命中 HIGH，则客户端展示高风险文案且屏幕共享禁用。",
                "内网地址记录命中 LOW；域名记录命中其配置的风险规则；最终结果取两条记录中 sort_order 更大的风险等级。",
            ),
        ),
        row(
            "MS03 内网地址 + 外网地址",
            "3",
            base_pre("确认 10.20.30.40 命中 LOW；确认 13.250.0.1 归属新加坡并命中东南亚 HIGH 规则。"),
            lines(
                "客户端/移动端同时配置 server 地址：10.20.30.40:1089、13.250.0.1:1089",
                "使用邀请码入会，入会后尝试屏幕共享",
                "BOSS后台-私有云上报记录按房间号查询两条记录",
            ),
            expected_records(
                2,
                "HIGH",
                HIGH,
                "10.20.30.40 记录风险等级为 LOW；13.250.0.1 记录风险等级为 HIGH；LOW sort_order 小于 HIGH，最终返回 HIGH。",
            ),
        ),
        row(
            "MS04 内网地址 + 外网地址 + 域名",
            "3",
            base_pre("准备三类规则：10.20.30.40 命中 LOW，auto-medium.test.local 命中 MEDIUM，13.250.0.1 命中 HIGH。"),
            lines(
                "客户端/移动端同时配置 server 地址：10.20.30.40:1089、13.250.0.1:1089、auto-medium.test.local:1089",
                "使用邀请码入会，入会后尝试屏幕共享",
                "BOSS后台-私有云上报记录按房间号查询三条记录",
            ),
            expected_records(
                3,
                "HIGH",
                HIGH,
                "三条记录分别命中 LOW、HIGH、MEDIUM；按风险等级 sort_order 最大值取 HIGH 作为最终客户端处置。",
            ),
        ),
        row(
            "MS05 多 server 包含 CRITICAL",
            "3",
            base_pre("准备多个 server 规则，其中 203.0.113.25 命中 CRITICAL，其余地址命中 LOW 或 HIGH。"),
            lines(
                "客户端/移动端同时配置 server 地址：114.114.114.114:1089、13.250.0.1:1089、203.0.113.25:1089",
                "分别使用账号登录入会和匿名入会",
                "BOSS后台-私有云上报记录按房间号查询多条记录",
            ),
            expected_records(
                3,
                "CRITICAL",
                CRITICAL,
                "多条记录中至少一条命中 CRITICAL；CRITICAL 的 sort_order 最高，最终返回 CRITICAL。",
            ),
        ),
        row(
            "MS06 多 server 风险等级排序验证",
            "3",
            base_pre("在私有云风险等级中确认 LOW sort_order=1、MEDIUM sort_order=2、HIGH sort_order=3；准备三个地址分别命中 LOW/MEDIUM/HIGH。"),
            lines(
                "客户端/移动端同时配置 LOW 地址、MEDIUM 地址、HIGH 地址",
                "使用邀请码入会并尝试屏幕共享",
                "BOSS后台-私有云上报记录按房间号查询三条记录",
            ),
            expected_records(
                3,
                "HIGH",
                HIGH,
                "三个地址分别生成 LOW、MEDIUM、HIGH 记录；因为 sort_order 数值越大风险越高，最终返回 HIGH。",
            ),
        ),
        row(
            "MS07 修改风险等级排序后多 server 返回结果变化",
            "3",
            base_pre("准备 LOW、MEDIUM、HIGH 三个命中地址；在私有云风险等级中将 MEDIUM 的排序临时调整为大于 HIGH。"),
            lines(
                "客户端/移动端同时配置 LOW 地址、MEDIUM 地址、HIGH 地址并入会",
                "观察客户端最终提示和功能限制",
                "BOSS后台-私有云上报记录按房间号查询三条记录",
                "用例结束后将风险等级排序恢复为 LOW=1、MEDIUM=2、HIGH=3、CRITICAL=4",
            ),
            expected_records(
                3,
                "MEDIUM",
                MEDIUM,
                "三条记录仍分别展示各自命中的风险等级；最终结果按调整后的 sort_order 返回 MEDIUM，证明不是按等级名称固定判断。",
            ),
        ),
        row(
            "MS08 多 server 部分 DNS 解析失败",
            "2",
            base_pre("准备一个可正常命中 LOW 的地址 114.114.114.114；准备一个 DNS 解析失败域名 dns-fail.test.local。"),
            lines(
                "客户端/移动端同时配置 server 地址：114.114.114.114:1089、dns-fail.test.local:1089",
                "使用邀请码入会",
                "BOSS后台-私有云上报记录按房间号和服务器地址查询",
            ),
            lines(
                "正常地址 114.114.114.114 生成有效上报记录，上报内容包含："+REPORT_FIELDS,
                "DNS 失败地址按设计提示或跳过，不影响正常地址记录生成",
                "客户端/移动端不崩溃不卡死；最终处置按成功匹配地址和失败策略综合处理",
            ),
        ),
        row(
            "MS09 多 server 部分格式非法",
            "2",
            base_pre("准备一个正常地址 114.114.114.114:1089 和一个非法地址 bad-address。"),
            lines(
                "客户端/移动端同时配置 server 地址：114.114.114.114:1089、bad-address",
                "使用邀请码入会或保存配置",
                "BOSS后台-私有云上报记录按房间号查询",
            ),
            lines(
                "非法地址不生成有效上报记录",
                "客户端/移动端提示服务器地址异常或按参数错误策略处理，不崩溃不卡死",
                "正常地址如允许继续上报，则生成有效记录且字段完整；如客户端拦截保存，则不产生脏记录",
            ),
        ),
        row(
            "MS10 多 server 上报内容字段一致性",
            "2",
            base_pre("准备三个有效 server 地址，分别命中不同风险规则；客户端/移动端使用同一账号、同一版本、同一邀请码入会。"),
            lines(
                "客户端/移动端同时配置三个有效 server 地址并入会",
                "BOSS后台-私有云上报记录按本次房间号查询全部记录",
                "逐条核对列表字段",
            ),
            lines(
                "多条上报记录中产品ID、客户端版本、客户端IP、客户端地域、房间号、安装时间/第一次打开app时间一致",
                "serverAddress、serverPort、服务器地域、规则ID、匹配类型、风险等级分别对应各自 server",
                "客户端/移动端最终按多条记录中 sort_order 最大的风险等级执行处置",
            ),
        ),
    ]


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
    widths = [42, 16, 72, 86, 100]
    for idx, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def convert_importance(value: object) -> object:
    mapping = {"P0": "3", "P1": "2", "P2": "1", "3": "3", "2": "2", "1": "1"}
    if value is None:
        return value
    return mapping.get(str(value).strip(), value)


def remove_multiserver_from_report_sheet(wb) -> None:
    if "上报内容字段校验" not in wb.sheetnames:
        return
    ws = wb["上报内容字段校验"]
    rows_to_delete = []
    for row_idx in range(2, ws.max_row + 1):
        name = str(ws.cell(row_idx, 1).value or "")
        if "多地址" in name or "多 server" in name or "多server" in name or "server[]" in name:
            rows_to_delete.append(row_idx)
    for row_idx in reversed(rows_to_delete):
        ws.delete_rows(row_idx, 1)


def update_workbook() -> None:
    wb = load_workbook(WORKBOOK)
    remove_multiserver_from_report_sheet(wb)

    if SHEET_NAME in wb.sheetnames:
        del wb[SHEET_NAME]
    insert_at = wb.sheetnames.index("上报内容字段校验") if "上报内容字段校验" in wb.sheetnames else len(wb.sheetnames)
    ws = wb.create_sheet(SHEET_NAME, insert_at)
    ws.append(HEADERS)
    for item in build_cases():
        ws.append(item)
    style_sheet(ws)

    for sheet in wb.worksheets:
        if sheet.max_column >= 2 and str(sheet.cell(1, 2).value or "").startswith("Importance"):
            for row_idx in range(2, sheet.max_row + 1):
                sheet.cell(row_idx, 2).value = convert_importance(sheet.cell(row_idx, 2).value)
        style_sheet(sheet)

    wb.save(WORKBOOK)


def validate() -> None:
    wb = load_workbook(WORKBOOK, read_only=True, data_only=True)
    assert SHEET_NAME in wb.sheetnames
    ws = wb[SHEET_NAME]
    assert ws.max_row - 1 == 10, ws.max_row - 1
    names = [ws.cell(row, 1).value for row in range(2, ws.max_row + 1)]
    for case_id in [f"MS{idx:02d}" for idx in range(1, 11)]:
        assert any(str(name).startswith(case_id) for name in names), case_id
    assert [ws.cell(row, 2).value for row in range(2, ws.max_row + 1)] == ["2", "3", "3", "3", "3", "3", "3", "2", "2", "2"]

    report_ws = wb["上报内容字段校验"]
    report_names = "\n".join(str(report_ws.cell(row, 1).value or "") for row in range(2, report_ws.max_row + 1))
    assert "多地址" not in report_names
    assert "server[]" not in report_names

    all_importance = []
    all_text = []
    for sheet in wb.worksheets:
        if sheet.max_column >= 2 and str(sheet.cell(1, 2).value or "").startswith("Importance"):
            for row in range(2, sheet.max_row + 1):
                all_importance.append(str(sheet.cell(row, 2).value))
        for row in sheet.iter_rows(values_only=True):
            all_text.extend("" if value is None else str(value) for value in row)
    assert not any(value in {"P0", "P1", "P2"} for value in all_importance)
    text = "\n".join(all_text)
    for token in ["sort_order", "内网地址 + 域名", "内网地址 + 外网地址", "CRITICAL", "屏幕共享功能已禁用", "产品ID、客户端版本"]:
        assert token in text, token
    print("validated workbook:", WORKBOOK)
    print("sheets:", wb.sheetnames)
    print("multi-server rows:", ws.max_row - 1)


def main() -> None:
    update_workbook()
    validate()


if __name__ == "__main__":
    main()
