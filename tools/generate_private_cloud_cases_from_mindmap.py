from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


ROOT = Path("E:/VSCode_Project/公有云用例设计")
REVIEWED_PATH = ROOT / "私有云服务器地址上报_新版用例设计与测试用例 - 人工评审.xlsx"
OUTPUT_PATH = ROOT / "私有云服务器地址上报_新版用例设计与测试用例.xlsx"

HEADERS = [
    "CaseName（用例名称）",
    "Importance（用例级别）",
    "Preconditions（前置条件）",
    "StepActions（步骤）",
    "ExpectedResults（期望结果）",
]

SHEET_ORDER = [
    "00_说明与处置模板",
    "T_上报触发时机专项",
    "A_默认规则与默认优先级",
    "B_新增规则与新增优先级",
    "C_平台侧IP判定规则",
    "D_首次上报IP自动判定",
    "E_修改规则等级业务流",
    "F_多地址server上报",
    "私有云风险规则",
    "私有云风险等级",
    "私有云上报记录",
    "J_上报接口签名参数",
    "K_权限安全历史快照",
    "上报内容字段校验",
]

REPORT_FIELDS = "产品ID、客户端版本、客户端IP、客户端地域、服务器地址、服务器地域、端口、房间号、安装时间、规则ID、匹配类型、风险等级、上报时间、安装时间/第一次打开app的时间"
LOW = "客户端/移动端正常入会，音视频正常，屏幕共享可用，不弹风险提示。"
MEDIUM = "客户端/移动端正常入会，音视频和屏幕共享可用，弹窗提示：当前配置的私有云服务器存在安全风险，请确认服务器来源可靠后继续使用。"
HIGH = "客户端/移动端正常入会，音视频正常，屏幕共享入口置灰或点击不可用，弹窗提示：当前私有云服务器安全风险较高，屏幕共享功能已禁用。"
CRITICAL = "客户端/移动端禁止登录和入会，弹窗提示：当前私有云服务器存在极高安全风险，为保障账号和数据安全，客户端/移动端 将退出；倒计时5S后退出到登录/入会界面。"


def lines(*items: str) -> str:
    return "\n".join(f"{idx}. {item}" for idx, item in enumerate(items, 1))


def case(name: str, importance: str, pre: str, steps: str, expected: str) -> list[str]:
    return [name, importance, pre, steps, expected]


def boss_rule_pre(extra: str = "已获取有效 BOSS 登录账号和客户端/移动端测试账号") -> str:
    return lines(extra, "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险规则")


def boss_level_pre() -> str:
    return lines("已获取有效 BOSS 登录账号和客户端/移动端测试账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云风险等级")


def boss_record_pre() -> str:
    return lines("已获取有效 BOSS 登录账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云上报记录", "环境中已有客户端/移动端入会产生的上报记录")


def add_rule_steps(match_type: str, pattern: str, level: str, priority: str, address: str) -> str:
    return lines(
        f"在私有云风险规则页面点击新增，匹配类型选择{match_type}，匹配模式填写 {pattern}，风险等级选择 {level}，状态选择启用，优先级填写 {priority}，备注填写 AUTO_CASE",
        "点击保存，确认列表中新增规则显示正确",
        f"客户端/移动端进入服务器设置，选择私有云服务器，填写服务器地址 {address}、端口 1089 并保存",
        "客户端/移动端使用邀请码入会，入会后验证音视频和屏幕共享",
        "回到 BOSS 后台-私有云上报记录，按服务器地址查询本次上报记录",
    )


def risk_expected(match_type: str, rule_name: str, level: str, client_expected: str) -> str:
    return lines(
        f"BOSS后台-私有云上报记录新增一条{level}风险记录，上报内容包含：{REPORT_FIELDS}",
        f"上报记录中匹配类型为{match_type}，命中规则为{rule_name}，风险等级为{level}",
        client_expected,
    )


def copy_reviewed_sheet(src_wb, dst_wb: Workbook, sheet_name: str) -> None:
    src = src_wb[sheet_name]
    ws = dst_wb.create_sheet(sheet_name)
    for row in src.iter_rows(values_only=True):
        ws.append(list(row))
    style_sheet(ws)


def build_b_cases() -> list[list[str]]:
    return [
        case("B01 新增完全匹配IP-LOW", "P0", boss_rule_pre(), add_rule_steps("完全匹配", "203.0.113.25", "LOW-低", "100", "203.0.113.25"), risk_expected("完全匹配", "203.0.113.25", "LOW", LOW)),
        case("B02 新增完全匹配IP-HIGH", "P0", boss_rule_pre(), add_rule_steps("完全匹配", "10.250.10.10", "HIGH-高", "100", "10.250.10.10"), risk_expected("完全匹配", "10.250.10.10", "HIGH", HIGH)),
        case("B03 新增完全匹配域名-MEDIUM", "P0", boss_rule_pre(), add_rule_steps("完全匹配", "auto-risk-domain.test.local", "MEDIUM-中", "100", "auto-risk-domain.test.local"), risk_expected("完全匹配", "auto-risk-domain.test.local", "MEDIUM", MEDIUM)),
        case("B04 新增完全匹配IPv6-HIGH", "P0", boss_rule_pre(), add_rule_steps("完全匹配", "2001:db8::1", "HIGH-高", "100", "[2001:db8::1]"), risk_expected("完全匹配", "2001:db8::1", "HIGH", HIGH)),
        case("B05 新增正则IP段-HIGH", "P0", boss_rule_pre(), add_rule_steps("正则匹配", "^172\\.16\\.250\\.\\d+$", "HIGH-高", "100", "172.16.250.20"), risk_expected("正则匹配", "^172\\.16\\.250\\.\\d+$", "HIGH", HIGH)),
        case("B06 新增正则域名-MEDIUM", "P0", boss_rule_pre(), add_rule_steps("正则匹配", ".*\\.risk-demo\\.cn$", "MEDIUM-中", "100", "node01.risk-demo.cn"), risk_expected("正则匹配", ".*\\.risk-demo\\.cn$", "MEDIUM", MEDIUM)),
        case(
            "B07 新增正则priority覆盖",
            "P0",
            boss_rule_pre(),
            lines(
                "新增正则规则A：匹配模式 ^203\\.0\\.113\\.\\d+$，风险等级 HIGH-高，优先级100，状态启用",
                "新增正则规则B：匹配模式 ^203\\.0\\.113\\.25$，风险等级 CRITICAL-极高，优先级10，状态启用",
                "客户端/移动端设置私有云服务器地址 203.0.113.25、端口1089并入会",
                "分别使用账号登录和匿名入会方式验证命中结果",
                "BOSS后台-私有云上报记录按服务器地址查询",
            ),
            risk_expected("正则匹配", "规则B：^203\\.0\\.113\\.25$，优先级10", "CRITICAL", CRITICAL),
        ),
        case(
            "B08 完全匹配优先于正则",
            "P0",
            boss_rule_pre(),
            lines(
                "新增正则规则A：匹配模式 ^203\\.0\\.113\\.25$，风险等级 CRITICAL-极高，优先级10，状态启用",
                "新增完全匹配规则B：匹配模式 203.0.113.25，风险等级 LOW-低，优先级100，状态启用",
                "客户端/移动端设置私有云服务器地址 203.0.113.25、端口1089并入会",
                "入会后进行音视频和屏幕共享",
                "BOSS后台-私有云上报记录按服务器地址查询",
            ),
            risk_expected("完全匹配", "规则B：203.0.113.25", "LOW", LOW),
        ),
        case("B09 新增地域匹配单国家-HIGH", "P0", boss_rule_pre(), add_rule_steps("地域匹配", "日本", "HIGH-高", "100", "日本IP或解析到日本的域名"), risk_expected("地域匹配", "日本", "HIGH", HIGH)),
        case("B10 新增地域匹配多国家-MEDIUM", "P0", boss_rule_pre(), add_rule_steps("地域匹配", "日本,韩国", "MEDIUM-中", "100", "韩国IP或解析到韩国的域名"), risk_expected("地域匹配", "日本,韩国", "MEDIUM", MEDIUM)),
        case("B11 新增地域匹配中英文逗号兼容", "P1", boss_rule_pre(), add_rule_steps("地域匹配", "中国，内网IP,Reserved", "LOW-低", "100", "10.20.30.41"), risk_expected("地域匹配", "中国，内网IP,Reserved", "LOW", LOW)),
        case(
            "B12 新增规则默认priority=100",
            "P1",
            boss_rule_pre(),
            lines("点击新增风险规则，选择完全匹配，匹配模式填写 10.250.12.12，风险等级选择 LOW-低，状态选择启用，优先级保持默认不修改", "点击保存并查看列表优先级列", "客户端/移动端设置 10.250.12.12:1089 入会", "BOSS后台-私有云上报记录按服务器地址查询"),
            lines("风险规则列表中该规则优先级显示为100", "客户端/移动端入会后新增 LOW 风险上报记录", LOW),
        ),
        case(
            "B13 新增规则默认状态启用",
            "P1",
            boss_rule_pre(),
            lines("点击新增风险规则，选择完全匹配，匹配模式填写 10.250.13.13，风险等级选择 MEDIUM-中，状态使用默认值", "点击保存并查看列表状态列", "客户端/移动端设置 10.250.13.13:1089 入会并屏幕共享", "BOSS后台-私有云上报记录按服务器地址查询"),
            lines("风险规则列表中该规则状态显示启用", "客户端/移动端入会后命中新建规则，上报记录风险等级为 MEDIUM", MEDIUM),
        ),
        case(
            "B14 禁用新增规则后不参与匹配",
            "P0",
            boss_rule_pre(),
            lines("新增完全匹配规则：10.250.14.14，风险等级 HIGH-高，状态启用，优先级100", "在规则列表点击该规则操作列的禁用按钮，确认状态变为禁用", "客户端/移动端设置 10.250.14.14:1089 入会并尝试屏幕共享", "BOSS后台-私有云上报记录按服务器地址查询"),
            lines("本次上报不命中已禁用的 HIGH 规则", "上报记录命中后续可用规则或 DEFAULT，规则ID不是被禁用规则", "客户端/移动端按实际命中的风险等级处理，不因已禁用 HIGH 规则禁用屏幕共享"),
        ),
        case(
            "B15 删除新增规则后历史仍可查",
            "P1",
            boss_rule_pre(),
            lines("新增完全匹配规则：10.250.15.15，风险等级 HIGH-高，状态启用，优先级100", "客户端/移动端设置 10.250.15.15:1089 入会，确认 BOSS 上报记录生成 HIGH 历史记录", "回到私有云风险规则列表，删除该规则", "再次使用 10.250.15.15:1089 入会，并查询删除前后的上报记录"),
            lines("删除前的历史上报记录仍可在私有云上报记录页面查询到，风险等级和规则信息保持删除前结果", "删除后的新上报不再命中已删除规则", "客户端/移动端按删除后实际命中的规则执行对应处理"),
        ),
    ]


def build_c_cases() -> list[list[str]]:
    return [
        case("C01 IP完全匹配命中后不进入正则", "P0", boss_rule_pre(), lines("新增完全匹配规则A：172.16.1.10，LOW-低，优先级100，启用", "新增正则规则B：^172\\.16\\.1\\.\\d+$，HIGH-高，优先级10，启用", "客户端/移动端设置 172.16.1.10:1089 入会并屏幕共享", "BOSS后台-私有云上报记录查询"), risk_expected("完全匹配", "规则A：172.16.1.10", "LOW", LOW)),
        case("C02 正则命中后不进入国家匹配", "P0", boss_rule_pre(), lines("新增正则规则A：^10\\.20\\.30\\.\\d+$，HIGH-高，优先级100，启用", "确认默认中国/内网地域规则为 LOW", "客户端/移动端设置 10.20.30.40:1089 入会并屏幕共享", "BOSS后台-私有云上报记录查询"), risk_expected("正则匹配", "规则A：^10\\.20\\.30\\.\\d+$", "HIGH", HIGH)),
        case("C03 国家命中后不进入DEFAULT", "P0", boss_rule_pre(), lines("确认地域匹配 中国,内网IP,Reserved 为 LOW 且启用", "确认 DEFAULT 规则存在且启用", "客户端/移动端设置 114.114.114.114:1089 入会并屏幕共享", "BOSS后台-私有云上报记录查询"), risk_expected("地域匹配", "中国,内网IP,Reserved", "LOW", LOW)),
        case("C04 域名原值完全匹配优先", "P0", boss_rule_pre(), lines("新增完全匹配规则A：auto-origin.test.local，MEDIUM-中，启用", "新增解析后IP对应规则B：HIGH-高，启用", "客户端/移动端设置 auto-origin.test.local:1089 入会", "BOSS后台-私有云上报记录查询"), risk_expected("完全匹配", "规则A：auto-origin.test.local", "MEDIUM", MEDIUM)),
        case("C05 域名解析IP完全匹配", "P0", boss_rule_pre(), lines("新增完全匹配规则A：10.250.10.20，HIGH-高，启用", "配置或确认 auto-risk-ip.test.local 解析到 10.250.10.20", "客户端/移动端设置 auto-risk-ip.test.local:1089 入会并屏幕共享", "BOSS后台-私有云上报记录查询"), risk_expected("完全匹配", "规则A：10.250.10.20", "HIGH", HIGH)),
        case("C06 域名原值正则匹配", "P0", boss_rule_pre(), lines("新增正则规则A：.*\\.risk-demo\\.cn$，MEDIUM-中，启用", "客户端/移动端设置 node01.risk-demo.cn:1089 入会", "BOSS后台-私有云上报记录查询"), risk_expected("正则匹配", "规则A：.*\\.risk-demo\\.cn$", "MEDIUM", MEDIUM)),
        case("C07 域名解析IP正则匹配", "P0", boss_rule_pre(), lines("新增正则规则A：^203\\.0\\.113\\.25$，CRITICAL-极高，启用", "配置或确认 regex-ip.demo.cn 解析到 203.0.113.25", "客户端/移动端设置 regex-ip.demo.cn:1089 入会", "BOSS后台-私有云上报记录查询"), risk_expected("正则匹配", "规则A：^203\\.0\\.113\\.25$", "CRITICAL", CRITICAL)),
        case("C08 IPv6完全匹配", "P0", boss_rule_pre(), lines("新增完全匹配规则A：2001:db8::10，HIGH-高，启用", "客户端/移动端设置 [2001:db8::10]:1089 入会并屏幕共享", "BOSS后台-私有云上报记录查询"), risk_expected("完全匹配", "规则A：2001:db8::10", "HIGH", HIGH)),
        case("C09 IPv6国家匹配", "P1", boss_rule_pre(), lines("确认 IPv6_CN_TEST 在平台侧解析国家为中国", "确认地域匹配 中国,内网IP,Reserved 为 LOW 且启用", "客户端/移动端设置 IPv6_CN_TEST:1089 入会并屏幕共享", "BOSS后台-私有云上报记录查询"), risk_expected("地域匹配", "中国,内网IP,Reserved", "LOW", LOW)),
        case("C10 客户端IP地域不参与风险匹配", "P0", boss_rule_pre(), lines("客户端外网IP准备为海外IP，服务器地址使用 114.114.114.114", "确认服务器IP命中中国 LOW 规则", "客户端/移动端设置 114.114.114.114:1089 入会", "BOSS后台-私有云上报记录查看客户端地域和服务器地域"), lines("风险匹配结果按服务器地址判定为 LOW，不因客户端外网IP是海外而变为高风险", "上报记录中客户端地域显示客户端IP实际地域，服务器地域显示服务器IP地域", LOW)),
    ]


def build_d_cases() -> list[list[str]]:
    data = [
        ("D01 风险库不存在中国公网IP", "114.114.114.114", "中国", "LOW", LOW),
        ("D02 风险库不存在香港IP", "香港IP", "中国", "LOW", LOW),
        ("D03 风险库不存在新加坡IP", "13.250.0.1", "新加坡", "HIGH", HIGH),
        ("D04 风险库不存在泰国IP", "泰国IP", "泰国", "HIGH", HIGH),
        ("D05 风险库不存在越南IP", "越南IP", "越南", "HIGH", HIGH),
        ("D06 风险库不存在内网IP", "10.20.30.40", "内网IP", "LOW", LOW),
        ("D07 风险库不存在ReservedIP", "198.51.100.200", "Reserved", "LOW", LOW),
        ("D08 风险库不存在美国IP", "8.8.8.8", "美国", "LOW", LOW),
        ("D09 风险库不存在未知国家IP", "UNKNOWN_REGION_IP", "未知国家", "LOW", LOW),
        ("D10 首次上报域名解析为中国IP", "cn-risk.demo.cn", "中国", "LOW", LOW),
        ("D11 首次上报域名解析为东南亚IP", "auto-sg.test.local", "新加坡", "HIGH", HIGH),
        ("D12 首次上报域名解析失败", "dns-fail.test.local", "DNS失败", "DEFAULT", "客户端/移动端不崩溃不卡死；若服务端按 DEFAULT 返回，则按 DEFAULT 当前等级处理；若返回地址解析失败，客户端提示服务器地址异常。"),
        ("D13 首次自动判定不生成CRITICAL", "13.250.0.1", "新加坡", "HIGH", HIGH),
    ]
    rows = []
    for name, address, region, level, client_exp in data:
        rows.append(case(
            name,
            "P0" if level in {"HIGH", "DEFAULT"} else "P1",
            boss_rule_pre("已获取有效 BOSS 登录账号和客户端/移动端测试账号；确认该服务器地址在平台风险库中不存在人工新增规则"),
            lines(f"客户端/移动端进入服务器设置，选择私有云服务器，填写服务器地址 {address}、端口1089并保存", "客户端/移动端使用邀请码入会，入会后尝试音视频和屏幕共享", "BOSS后台-私有云上报记录按服务器地址查询"),
            lines(f"平台首次上报按 IP 所属国家级别范围自动判定，服务器地域识别为{region}", f"BOSS后台-私有云上报记录新增记录，上报内容包含：{REPORT_FIELDS}", f"风险等级为{level}，匹配类型显示为地域匹配或默认规则，符合系统初始三条 IP 判定规则", client_exp),
        ))
    return rows


def build_e_cases() -> list[list[str]]:
    data = [
        ("E01 中国地域规则 LOW 改 MEDIUM", "中国,内网IP,Reserved", "MEDIUM-中", "114.114.114.114", "MEDIUM", MEDIUM, "用例结束后可继续执行后续等级修改"),
        ("E02 中国地域规则 MEDIUM 改 HIGH", "中国,内网IP,Reserved", "HIGH-高", "114.114.114.114", "HIGH", HIGH, "验证从中风险提升为高风险后的客户端功能限制"),
        ("E03 中国地域规则 HIGH 改 CRITICAL", "中国,内网IP,Reserved", "CRITICAL-极高", "114.114.114.114", "CRITICAL", CRITICAL, "分别验证账号登录入会和匿名入会都会被拦截"),
        ("E04 中国地域规则恢复 LOW", "中国,内网IP,Reserved", "LOW-低", "114.114.114.114", "LOW", LOW, "恢复默认中国低风险规则"),
        ("E05 东南亚规则 HIGH 改 MEDIUM", "新加坡,马来西亚,泰国,越南,印度尼西亚,菲律宾,缅甸,柬埔寨,老挝,文莱,东帝汶", "MEDIUM-中", "13.250.0.1", "MEDIUM", MEDIUM, "验证东南亚规则降低为中风险"),
        ("E06 东南亚规则 MEDIUM 改 CRITICAL", "新加坡,马来西亚,泰国,越南,印度尼西亚,菲律宾,缅甸,柬埔寨,老挝,文莱,东帝汶", "CRITICAL-极高", "13.250.0.1", "CRITICAL", CRITICAL, "验证东南亚规则提升为极高风险"),
        ("E07 东南亚规则恢复 HIGH", "新加坡,马来西亚,泰国,越南,印度尼西亚,菲律宾,缅甸,柬埔寨,老挝,文莱,东帝汶", "HIGH-高", "13.250.0.1", "HIGH", HIGH, "恢复默认东南亚高风险规则"),
        ("E08 DEFAULT LOW 改 MEDIUM", "DEFAULT", "MEDIUM-中", "8.8.8.8", "MEDIUM", MEDIUM, "验证默认规则等级可配置"),
        ("E09 DEFAULT MEDIUM 改 CRITICAL", "DEFAULT", "CRITICAL-极高", "8.8.8.8", "CRITICAL", CRITICAL, "验证 DEFAULT 不写死低风险"),
        ("E10 修改规则后旧历史快照不变", "10.250.10.10", "HIGH-高", "10.250.10.10", "HIGH", HIGH, "修改前后分别查询历史记录"),
    ]
    rows = []
    for name, pattern, level_label, address, level, client_exp, note in data:
        rows.append(case(
            name,
            "P0",
            boss_rule_pre(),
            lines(f"在私有云风险规则列表搜索匹配模式 {pattern}，点击编辑", f"将风险等级修改为 {level_label}，状态保持启用，点击保存", f"客户端/移动端设置服务器地址 {address}、端口1089并保存", "客户端/移动端使用邀请码入会并进行屏幕共享", "BOSS后台-私有云上报记录按服务器地址查询", note),
            lines(f"BOSS后台-私有云上报记录新增一条 {level} 风险记录，上报内容包含：{REPORT_FIELDS}", f"记录中命中的规则为 {pattern}，风险等级为 {level}", client_exp, "若用例修改了系统默认规则，用例结束后按后续恢复用例恢复默认配置"),
        ))
    return rows


def build_f_cases() -> list[list[str]]:
    return [
        case("F01 单地址server数组", "P1", boss_rule_pre(), lines("客户端/移动端配置单个私有云服务器地址 114.114.114.114:1089", "使用邀请码入会并进行屏幕共享", "BOSS后台-私有云上报记录按房间号查询"), lines("BOSS后台-私有云上报记录新增1条记录，上报内容包含："+REPORT_FIELDS, "风险等级为 LOW", LOW)),
        case("F02 多地址LOW+HIGH", "P0", boss_rule_pre(), lines("客户端/移动端配置两个私有云服务器地址：114.114.114.114:1089、13.250.0.1:1089", "使用邀请码入会并进行屏幕共享", "BOSS后台-私有云上报记录按房间号查询两条记录"), lines("BOSS后台新增2条上报记录，分别对应两个服务器地址", "最终客户端按最高风险 HIGH 处理", HIGH)),
        case("F03 多地址LOW+MEDIUM+HIGH", "P0", boss_rule_pre(), lines("配置三个私有云服务器地址：中国LOW地址、中风险域名、高风险东南亚地址", "客户端/移动端入会并尝试屏幕共享", "BOSS后台-私有云上报记录按房间号查询"), lines("三个有效地址分别生成上报记录，上报内容字段完整", "最终客户端按最高风险 HIGH 处理", HIGH)),
        case("F04 多地址包含CRITICAL", "P0", boss_rule_pre(), lines("配置多个私有云服务器地址，其中至少包含一个命中 CRITICAL 的地址", "分别使用账号登录入会和匿名入会", "BOSS后台-私有云上报记录按房间号查询"), lines("有效地址分别生成上报记录，包含 CRITICAL 风险记录", "最终客户端按最高风险 CRITICAL 处理", CRITICAL)),
        case("F05 多地址部分地址DNS失败", "P1", boss_rule_pre(), lines("配置一个正常私有云地址和一个 DNS 解析失败域名 dns-fail.test.local:1089", "客户端/移动端入会", "BOSS后台-私有云上报记录查询正常地址记录和失败地址处理结果"), lines("正常地址能生成上报记录，字段完整", "DNS失败地址按设计提示或跳过，不影响客户端稳定性", "客户端/移动端不崩溃不卡死，最终处置按成功匹配地址和失败策略综合处理")),
        case("F06 多地址部分格式非法", "P1", boss_rule_pre(), lines("配置一个正常私有云地址 114.114.114.114:1089 和一个非法地址 bad-address", "客户端/移动端入会", "BOSS后台-私有云上报记录按房间号查询"), lines("非法地址不生成有效上报记录", "正常地址仍可生成上报记录或客户端按参数错误策略提示", "客户端/移动端不崩溃不卡死，不出现脏上报数据")),
    ]


def build_ui_rule_cases() -> list[list[str]]:
    pre = boss_rule_pre("已获取有权限的 BOSS 登录账号")
    return [
        case("G01 菜单入口与页面结构", "P1", pre, lines("点击 系统数据管理 -> 私有云安全管理 -> 私有云风险规则", "查看查询区、列表区、操作按钮、分页和横向滚动条"), lines("页面展示关键字、匹配类型、风险等级、状态查询条件", "展示新增、搜索、重置按钮", "列表字段包含匹配类型、匹配模式、等级、禁用功能、强制退出、状态、优先级、更新时间、操作")),
        case("G02 查询条件-关键字搜索", "P1", pre, lines("关键字输入 5uw.haoshitong.com 后点击搜索", "关键字输入 192.168.6.250 后点击搜索", "点击重置"), lines("搜索结果只展示匹配模式包含关键字的规则", "重置后关键字清空，列表恢复默认")),
        case("G03 查询条件-匹配类型下拉", "P1", pre, lines("打开匹配类型下拉", "依次选择全部、默认规则、完全匹配、正则匹配、地域匹配并搜索"), lines("下拉选项完整", "列表中匹配类型与筛选条件一致")),
        case("G04 查询条件-风险等级下拉", "P1", pre, lines("打开风险等级下拉", "依次选择全部、LOW、MEDIUM、HIGH、CRITICAL并搜索"), lines("下拉选项完整", "列表中等级与筛选条件一致")),
        case("G05 查询条件-状态下拉", "P1", pre, lines("打开状态下拉", "依次选择全部、启用、禁用并搜索"), lines("下拉选项完整", "列表状态与筛选条件一致")),
        case("G06 多条件组合搜索与重置", "P1", pre, lines("同时输入关键字、选择匹配类型、风险等级和状态后点击搜索", "点击重置"), lines("搜索结果为多条件交集", "重置后所有条件恢复默认，列表恢复默认查询")),
        case("G07 风险规则列表字段与操作列", "P1", pre, lines("查看风险规则列表", "拖动横向滚动条到操作列"), lines("普通规则显示编辑、禁用或启用、删除", "DEFAULT 默认规则只显示编辑", "HIGH 规则禁用功能显示屏幕共享相关编码，CRITICAL 强制退出显示是")),
        case("G08 默认规则操作限制", "P0", pre, lines("在列表中找到 DEFAULT 默认规则", "查看操作列并尝试禁用或删除"), lines("DEFAULT 行不显示禁用和删除按钮，仅允许编辑", "默认兜底规则不会被 UI 删除或禁用")),
        case("G09 新增规则弹窗-基础控件", "P1", pre, lines("点击新增按钮", "查看新增风险规则弹窗", "点击取消"), lines("弹窗包含匹配类型、匹配模式、风险等级、状态、优先级、备注、保存、取消", "状态默认启用，优先级默认100", "点击取消不新增记录")),
        case("G10 新增规则-匹配类型切换", "P1", pre, lines("点击新增", "打开匹配类型下拉并切换完全匹配、正则匹配、地域匹配"), lines("匹配类型选项完整", "切换后匹配模式输入提示符合当前类型", "地域匹配提示使用逗号分隔国家名")),
        case("G11 新增规则-风险等级选择", "P1", pre, lines("点击新增", "打开风险等级下拉", "分别选择 LOW-低、MEDIUM-中、HIGH-高、CRITICAL-极高保存测试规则"), lines("风险等级选项完整", "保存后列表等级、禁用功能、强制退出与所选等级一致")),
        case("G12 新增完全匹配规则", "P0", pre, add_rule_steps("完全匹配", "192.168.6.250", "CRITICAL-极高", "100", "192.168.6.250"), risk_expected("完全匹配", "192.168.6.250", "CRITICAL", CRITICAL)),
        case("G13 新增正则匹配规则", "P0", pre, lines("点击新增，匹配类型选择正则匹配", "输入合法正则 ^172\\.16\\.6\\.\\d+$ 保存", "再次新增输入非法正则 [172 保存", "客户端/移动端设置 172.16.6.20:1089 入会"), lines("合法正则保存成功并可被客户端命中", "非法正则保存失败并提示格式错误，不新增规则", "命中合法正则后 BOSS 上报记录新增，匹配类型为正则匹配")),
        case("G14 新增地域匹配规则", "P0", pre, lines("点击新增，匹配类型选择地域匹配", "匹配模式填写 新加坡,马来西亚,泰国，风险等级选择 HIGH-高，保存", "客户端/移动端设置泰国IP或域名入会"), risk_expected("地域匹配", "新加坡,马来西亚,泰国", "HIGH", HIGH)),
        case("G15 编辑风险规则", "P0", pre, lines("搜索已存在完全匹配规则，点击编辑", "修改风险等级、优先级和备注后保存", "客户端/移动端使用该规则匹配的地址入会", "BOSS后台-私有云上报记录查询"), lines("编辑弹窗正确回显原值", "保存后列表展示新等级、新优先级和新备注", "客户端/移动端按编辑后的等级处理，上报记录展示编辑后的风险等级")),
        case("G16 禁用、启用、删除规则", "P0", pre, lines("新增一条完全匹配测试规则", "在列表点击禁用，使用客户端入会验证不命中", "再点击启用，使用客户端入会验证可命中", "点击删除，再次入会验证不再命中"), lines("禁用后规则状态为禁用且不参与新匹配", "启用后规则可重新参与匹配", "删除后列表不再展示该规则，新上报不再命中该规则", "删除前历史上报记录仍可在私有云上报记录中查询")),
        case("G17 分页、每页条数、跳页、横向滚动", "P2", pre, lines("切换分页页码", "修改每页条数为15条", "输入页码跳转", "拖动横向滚动条查看右侧操作列"), lines("分页、每页条数、跳页功能正常", "横向滚动后字段和操作按钮可见可点", "翻页后查询条件保持正确")),
    ]


def build_ui_level_cases() -> list[list[str]]:
    pre = boss_level_pre()
    return [
        case("H01 风险等级列表结构", "P1", pre, lines("进入私有云风险等级页面", "查看刷新按钮和等级列表"), lines("列表展示 LOW、MEDIUM、HIGH、CRITICAL 四个等级", "字段包含等级编码、等级名称、消息键、禁用功能、强制退出、状态、排序、操作")),
        case("H02 刷新等级列表", "P2", pre, lines("点击刷新按钮"), lines("等级列表重新加载，四个等级数据不丢失，筛选和分页状态符合页面设计")),
        case("H03 编辑风险等级弹窗字段", "P1", pre, lines("点击任一等级的编辑按钮", "查看编辑弹窗字段"), lines("等级编码和等级名称不可修改", "消息键、禁用功能、强制退出、状态可按权限修改", "点击取消不保存修改")),
        case("H04 修改 MEDIUM 消息键", "P0", pre, lines("点击 MEDIUM 行编辑", "修改消息键为 private_cloud.risk.medium 并保存", "进入私有云风险规则页面，使用 MEDIUM 规则触发客户端入会"), lines("保存成功后 MEDIUM 列表消息键更新", "客户端/移动端命中 MEDIUM 后弹窗提示：当前配置的私有云服务器存在安全风险，请确认服务器来源可靠后继续使用。", "客户端确认后可继续入会，屏幕共享可用")),
        case("H05 修改 HIGH 禁用功能", "P0", pre, lines("点击 HIGH 行编辑", "打开禁用功能选择弹窗，选择屏幕共享功能 appshare/create_appshare 并保存", "客户端/移动端命中 HIGH 规则后入会并点击屏幕共享"), lines("HIGH 列表禁用功能显示屏幕共享相关功能码", "客户端/移动端命中 HIGH 后屏幕共享不可用", "弹窗提示：当前私有云服务器安全风险较高，屏幕共享功能已禁用。")),
        case("H06 禁用功能选择弹窗", "P1", pre, lines("编辑 HIGH 等级并打开禁用功能选择弹窗", "使用功能名称或功能编码搜索", "勾选功能后点击确定", "再次打开弹窗点击取消"), lines("弹窗支持搜索、重置、勾选、分页、确定、取消", "列表字段包含功能名称、功能编码、父级编码", "点击确定后功能回填，点击取消不改变原选择")),
        case("H07 多禁用功能联动", "P0", pre, lines("编辑 HIGH 等级，选择屏幕共享和文件发送等多个禁用功能", "保存后使用 HIGH 规则触发客户端入会", "分别点击屏幕共享、文件发送和未禁用功能"), lines("命中 HIGH 后所有已选择功能均不可用", "未选择的功能仍可正常使用", "高风险文案正确展示")),
        case("H08 修改 CRITICAL 强制退出", "P0", pre, lines("编辑 CRITICAL 等级，确认强制退出为是并保存", "使用 CRITICAL 规则分别进行账号登录入会和匿名入会"), lines("命中 CRITICAL 后禁止登录和入会", "弹窗提示：当前私有云服务器存在极高安全风险，为保障账号和数据安全，客户端/移动端 将退出。", "倒计时5S后退出到登录/入会界面")),
        case("H09 禁用等级后的规则保存限制", "P0", pre, lines("编辑某一风险等级，将状态改为禁用并保存", "进入私有云风险规则页面点击新增或编辑规则", "尝试选择已禁用等级保存"), lines("已禁用等级不可选，或保存时提示等级不可用", "规则不会保存为已禁用等级", "页面提示清晰且不影响其他等级规则配置")),
        case("H10 等级编辑历史快照", "P1", pre, lines("使用 HIGH 规则入会生成一条历史上报记录", "编辑 HIGH 等级禁用功能或消息键并保存", "再次使用同一规则入会生成新记录", "在私有云上报记录页面查询两条记录"), lines("旧历史记录展示修改前的等级文案和禁用功能", "新历史记录展示修改后的等级文案和禁用功能", "客户端/移动端分别按当次命中的等级配置处理")),
    ]


def build_ui_record_cases() -> list[list[str]]:
    pre = boss_record_pre()
    return [
        case("I01 上报记录页面结构", "P1", pre, lines("进入私有云上报记录页面", "查看查询区、列表区、导出按钮、分页和横向滚动条"), lines("页面展示关键字、客户端IP、产品ID、客户端地域、客户端版本、风险等级、规则ID、服务器地域、上报时间等筛选项", "列表字段包含 "+REPORT_FIELDS)),
        case("I02 关键字/服务器地址搜索", "P1", pre, lines("关键字输入 5uw.haoshitong.com 点击搜索", "关键字输入 192.168.6.250 点击搜索", "点击重置"), lines("列表只展示服务器地址匹配关键字的记录", "重置后搜索条件清空，列表恢复默认")),
        case("I03 客户端IP搜索", "P1", pre, lines("客户端IP输入 127.0.0.1 或测试公网IP后点击搜索"), lines("列表中客户端IP与搜索条件一致", "服务器地址和客户端IP字段不混淆")),
        case("I04 产品ID搜索", "P1", pre, lines("产品ID输入 FMM003 后点击搜索", "再输入 FMS003 搜索"), lines("列表只展示对应产品ID记录", "产品ID为空时恢复全部产品记录")),
        case("I05 客户端地域搜索", "P1", pre, lines("客户端地域输入 Reserved、中国、北京 等关键字点击搜索"), lines("列表按客户端地域模糊筛选", "客户端地域筛选不影响服务器地域字段展示")),
        case("I06 客户端版本搜索", "P1", pre, lines("客户端版本输入 03.45.02.03 或 3.41.1.0 点击搜索"), lines("列表中客户端版本与条件一致", "同一服务器地址不同版本记录可区分")),
        case("I07 风险等级筛选", "P1", pre, lines("风险等级依次选择 LOW、MEDIUM、HIGH、CRITICAL 并搜索"), lines("列表风险等级与筛选条件一致", "选择全部时展示所有风险等级")),
        case("I08 规则ID搜索", "P1", pre, lines("输入已知命中规则ID并点击搜索"), lines("列表只展示该规则ID命中的历史记录", "规则ID列与搜索条件一致")),
        case("I09 服务器地域搜索", "P1", pre, lines("服务器地域输入 中国、新加坡、Reserved 等关键字点击搜索"), lines("列表按服务器地域筛选", "服务器地域与客户端地域不混淆")),
        case("I10 上报时间范围", "P1", pre, lines("选择当天开始和结束时间搜索", "选择跨天时间范围搜索", "输入开始时间晚于结束时间后搜索"), lines("合法时间范围返回对应时间内记录", "非法时间范围给出提示或无结果，不出现页面异常")),
        case("I11 重置查询条件", "P1", pre, lines("设置多个筛选条件并点击搜索", "点击重置按钮"), lines("所有输入框和下拉框恢复默认", "列表恢复默认查询结果")),
        case("I12 导出上报记录", "P1", pre, lines("设置服务器地址、风险等级、时间范围等筛选条件", "点击导出按钮", "打开导出的 Excel 文件"), lines("导出文件内容与当前筛选条件一致", "导出字段包含 "+REPORT_FIELDS, "导出不受当前分页页码限制")),
        case("I13 分页、跳页、每页条数、横向滚动", "P2", pre, lines("切换分页页码", "修改每页条数", "输入页码跳转", "拖动横向滚动条查看右侧字段"), lines("分页、跳页、每页条数功能正常", "横向滚动后宽表字段完整展示")),
    ]


def build_j_cases() -> list[list[str]]:
    pre = lines("已准备测试环境 appKey/appSecret 和接口调用工具", "正常请求体包含 productId、客户端版本、serverAddress/serverPort、meetingRooms、安装时间/第一次打开app的时间", "已登录 BOSS 后台并记录私有云上报记录当前数量")
    error_exp = lines("接口返回鉴权失败或签名错误，不进入业务规则匹配", "BOSS后台-私有云上报记录不新增对应记录", "客户端/移动端收到失败结果后不崩溃不卡死")
    rows = []
    for idx, title in enumerate(["缺少X-App-Key", "缺少X-Timestamp", "缺少X-Nonce", "缺少X-Signature", "时间戳超过±300秒", "nonce十分钟内重复", "appKey不存在", "appKey已禁用", "签名错误"], 1):
        rows.append(case(f"J{idx:02d} {title}", "P0", pre, lines(f"按标题构造请求：{title}", "调用 POST /api/v1/private/server/report", "查看接口响应并到 BOSS 私有云上报记录查询"), error_exp))
    rows.append(case("J10 签名错误且参数缺失优先返回签名错误", "P0", pre, lines("请求同时构造错误签名和缺失 productId", "调用上报接口", "查看接口响应和 BOSS 上报记录"), lines("接口优先返回签名错误，不返回参数缺失错误", "BOSS后台-私有云上报记录不新增对应记录")))
    for no, title, missing in [("J11", "productId缺失", "productId"), ("J12", "clientVersion缺失", "客户端版本"), ("J13", "server缺失或空数组", "server"), ("J14", "server元素格式非法", "serverAddress/serverPort")]:
        rows.append(case(f"{no} {title}", "P0", pre, lines(f"使用正确签名，删除或设置非法字段：{missing}", "调用上报接口", "查看接口响应并查询 BOSS 上报记录"), lines("接口返回参数错误", "BOSS后台-私有云上报记录不新增有效记录", "客户端/移动端提示服务器地址或参数异常，不崩溃不卡死")))
    rows.append(case("J15 Accept-Language不支持时回退中文", "P1", pre, lines("使用正确签名，Accept-Language 设置为不支持语言", "构造可命中 MEDIUM、HIGH、CRITICAL 的上报请求", "查看接口返回文案并验证客户端展示"), lines("接口返回中文风险文案", "MEDIUM/HIGH/CRITICAL 客户端弹窗文案分别与中文需求一致", "BOSS后台-私有云上报记录可查询到对应风险等级记录")))
    return rows


def build_k_cases() -> list[list[str]]:
    return [
        case("K01 超级管理员可见私有云安全管理", "P1", lines("使用超级管理员账号登录 BOSS"), lines("查看系统数据管理菜单", "进入私有云安全管理三个子菜单"), lines("可见私有云风险规则、私有云风险等级、私有云上报记录", "可执行查询、新增、编辑、禁用、删除、导出等权限内操作")),
        case("K02 系统管理员可见私有云安全管理", "P1", lines("使用系统管理员账号登录 BOSS"), lines("查看系统数据管理菜单", "进入私有云安全管理三个子菜单"), lines("可见私有云安全管理及三个子菜单", "可执行角色授权范围内的操作")),
        case("K03 无权限角色不可见菜单", "P0", lines("使用无私有云安全管理权限的角色登录 BOSS"), lines("查看系统数据管理菜单", "尝试直接访问私有云风险规则、风险等级、上报记录页面地址"), lines("菜单不可见或操作按钮不可用", "直接访问页面或接口被拒绝", "不泄露规则、等级和上报记录数据")),
        case("K04 规则编辑后旧历史快照不变", "P1", boss_rule_pre(), lines("新增并命中一条 LOW 规则，生成历史上报记录", "编辑该规则为 HIGH", "再次入会生成新上报记录", "在私有云上报记录页面查询两条记录"), lines("旧记录仍展示 LOW 风险和低风险客户端处置结果", "新记录展示 HIGH 风险和屏幕共享禁用结果")),
        case("K05 等级编辑后旧历史快照不变", "P1", boss_level_pre(), lines("使用 HIGH 等级生成一条历史上报记录", "编辑 HIGH 等级禁用功能或消息键", "再次入会生成新记录", "查询两条历史记录"), lines("旧记录展示修改前文案和禁用功能", "新记录展示修改后文案和禁用功能", "客户端/移动端当次行为与当时配置一致")),
        case("K06 规则删除后旧历史仍可查", "P1", boss_rule_pre(), lines("新增规则并触发一次上报", "删除该规则", "在私有云上报记录页面查询删除前记录", "再次使用相同地址入会"), lines("删除前历史记录仍可查询", "新上报不再命中已删除规则", "客户端/移动端按删除后实际规则处理")),
        case("K07 规则启停不生成版本", "P1", boss_rule_pre(), lines("新增一条完全匹配 HIGH 规则", "点击禁用后客户端再次入会", "点击启用后客户端再次入会", "查询两次上报记录"), lines("禁用期间不命中该规则", "启用后可重新命中该规则", "上报记录中风险等级随启停状态正确变化")),
        case("K08 appSecret不在BOSS前端展示", "P0", lines("已存在应用密钥配置，使用有权限账号登录 BOSS"), lines("查看私有云安全管理相关页面", "打开浏览器网络响应查看页面数据"), lines("页面和网络响应不展示 appSecret 明文", "只展示必要的 appKey 或脱敏信息", "前端不泄露敏感密钥")),
        case("K09 操作人和更新时间正确记录", "P1", boss_rule_pre(), lines("使用用户A新增规则", "使用用户B编辑、禁用、启用或删除规则", "查看列表更新时间和操作记录展示"), lines("规则列表更新时间随操作变化", "操作人信息可追溯", "页面展示与实际操作账号和操作时间一致")),
    ]


def build_report_cases() -> list[list[str]]:
    pre = lines("已获取客户端/移动端测试账号和 BOSS 登录账号", "登录 BOSS 后台，进入 系统数据管理 -> 私有云安全管理 -> 私有云上报记录")
    return [
        case("RC01 上报内容-完整字段落库和页面展示", "P0", pre, lines("客户端/移动端设置 192.168.6.250:1089 入会", "BOSS后台-私有云上报记录按服务器地址查询"), lines("新增上报记录展示字段完整："+REPORT_FIELDS, "客户端/移动端按命中风险等级执行对应处理")),
        case("RC02 产品Id-不同客户端标识分别记录", "P1", pre, lines("分别使用 PC、Android、iOS 客户端入会", "按产品ID筛选上报记录"), lines("不同客户端产品ID分别正确展示", "筛选结果只包含对应产品ID")),
        case("RC03 客户端Version-版本号准确记录和筛选", "P1", pre, lines("使用不同客户端版本分别入会", "按客户端版本筛选上报记录"), lines("客户端版本展示与实际客户端一致", "版本筛选结果准确")),
        case("RC04 serverAddress-IP/域名原值记录", "P0", pre, lines("分别使用 IP 地址和域名作为私有云服务器入会", "按服务器地址搜索上报记录"), lines("serverAddress 展示用户配置的原始 IP 或域名", "搜索结果准确")),
        case("RC05 serverPort-端口1089记录与非法端口拦截", "P0", pre, lines("使用 1089 端口入会", "再使用非法端口尝试保存或入会", "查询上报记录"), lines("合法端口 1089 正确展示", "非法端口无法保存或无法生成有效上报记录", "客户端提示地址或端口异常")),
        case("RC06 meetingRooms-会议室号和邀请码记录", "P1", pre, lines("分别使用会议室号和邀请码入会", "按房间号或邀请码查询上报记录"), lines("meetingRooms 字段展示会议室号或邀请码", "同一服务器地址下不同房间号可区分")),
        case("RC07 安装时间-非iOS按UTC安装时间上报", "P1", pre, lines("Windows/Android 客户端记录安装时间", "入会触发上报", "查看上报记录安装时间"), lines("安装时间按 UTC 标准上报和展示", "服务端新老用户判断不受本地时区影响")),
        case("RC08 第一次打开app时间-iOS替代安装时间", "P1", pre, lines("iOS 客户端首次打开 app 后记录时间", "入会触发上报", "查看上报记录"), lines("iOS 展示第一次打开app的时间", "该字段用于替代无法获取的安装时间")),
        case("RC09 新老用户判断-UTC边界", "P1", pre, lines("构造 UTC 日期边界前后的安装时间或第一次打开app时间", "分别入会触发上报", "查看上报记录和新老用户判断结果"), lines("系统按 UTC 时间判断新老用户", "不会因本地时区导致判断错误")),
        case("RC10 多地址server[]-上报内容逐条一致", "P0", pre, lines("客户端/移动端配置多个私有云服务器地址并入会", "按房间号查询上报记录"), lines("每个有效服务器地址各新增一条上报记录", "多条记录的产品ID、客户端版本、房间号、安装时间/第一次打开app时间一致，服务器地址和端口分别对应各自地址", "客户端/移动端按最高风险等级执行处理")),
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
    widths = [42, 16, 70, 85, 95]
    for idx, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def add_sheet(wb: Workbook, name: str, rows: list[list[str]]) -> None:
    ws = wb.create_sheet(name)
    ws.append(HEADERS)
    for row in rows:
        ws.append(row)
    style_sheet(ws)


def build_workbook() -> Workbook:
    reviewed = load_workbook(REVIEWED_PATH, read_only=True, data_only=True)
    wb = Workbook()
    wb.remove(wb.active)

    ws = wb.create_sheet("00_说明与处置模板")
    ws.append(["项目", "内容"])
    ws.append(["生成基准", "T_上报触发时机专项 和 A_默认规则与默认优先级 直接保留人工评审版，其余模块按标题逐条重写。"])
    ws.append(["写法原则", "标题测什么，步骤就操作什么，预期就验证什么；预期结果不检查数据库信息。"])
    ws.append(["风险处置", f"LOW：{LOW}\nMEDIUM：{MEDIUM}\nHIGH：{HIGH}\nCRITICAL：{CRITICAL}"])
    ws.append(["上报内容字段", REPORT_FIELDS])
    style_sheet(ws)
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 130

    copy_reviewed_sheet(reviewed, wb, "T_上报触发时机专项")
    copy_reviewed_sheet(reviewed, wb, "A_默认规则与默认优先级")
    add_sheet(wb, "B_新增规则与新增优先级", build_b_cases())
    add_sheet(wb, "C_平台侧IP判定规则", build_c_cases())
    add_sheet(wb, "D_首次上报IP自动判定", build_d_cases())
    add_sheet(wb, "E_修改规则等级业务流", build_e_cases())
    add_sheet(wb, "F_多地址server上报", build_f_cases())
    add_sheet(wb, "私有云风险规则", build_ui_rule_cases())
    add_sheet(wb, "私有云风险等级", build_ui_level_cases())
    add_sheet(wb, "私有云上报记录", build_ui_record_cases())
    add_sheet(wb, "J_上报接口签名参数", build_j_cases())
    add_sheet(wb, "K_权限安全历史快照", build_k_cases())
    add_sheet(wb, "上报内容字段校验", build_report_cases())
    return wb


def validate_workbook() -> None:
    wb = load_workbook(OUTPUT_PATH, read_only=True, data_only=True)
    assert wb.sheetnames == SHEET_ORDER, wb.sheetnames
    expected_counts = {
        "T_上报触发时机专项": 7,
        "A_默认规则与默认优先级": 12,
        "B_新增规则与新增优先级": 15,
        "C_平台侧IP判定规则": 10,
        "D_首次上报IP自动判定": 13,
        "E_修改规则等级业务流": 10,
        "F_多地址server上报": 6,
        "私有云风险规则": 17,
        "私有云风险等级": 10,
        "私有云上报记录": 13,
        "J_上报接口签名参数": 15,
        "K_权限安全历史快照": 9,
        "上报内容字段校验": 10,
    }
    reviewed = load_workbook(REVIEWED_PATH, read_only=True, data_only=True)
    for sheet_name in ["T_上报触发时机专项", "A_默认规则与默认优先级"]:
        ws = wb[sheet_name]
        rw = reviewed[sheet_name]
        assert ws.max_row == rw.max_row, sheet_name
        for row in range(1, ws.max_row + 1):
            for col in range(1, 6):
                assert ws.cell(row, col).value == rw.cell(row, col).value, (sheet_name, row, col)

    total = 0
    expected_texts: list[str] = []
    for sheet_name, count in expected_counts.items():
        ws = wb[sheet_name]
        assert ws.max_row - 1 == count, (sheet_name, ws.max_row - 1)
        total += count
        assert [ws.cell(1, col).value for col in range(1, 6)] == HEADERS
        for row in range(2, ws.max_row + 1):
            expected_texts.append(str(ws.cell(row, 5).value or ""))
    assert total == 147, total

    forbidden = ["DB", "数据库", "t_risk_rule", "t_risk_rule_version", "t_report_record", "version_id", "current_version_id"]
    for text in expected_texts:
        for token in forbidden:
            assert token not in text, token

    all_text = "\n".join(
        "" if value is None else str(value)
        for ws in wb.worksheets
        for row in ws.iter_rows(values_only=True)
        for value in row
    )
    required = [
        "当前配置的私有云服务器存在安全风险，请确认服务器来源可靠后继续使用",
        "当前私有云服务器安全风险较高，屏幕共享功能已禁用",
        "当前私有云服务器存在极高安全风险，为保障账号和数据安全，客户端/移动端 将退出",
        "产品ID",
        "客户端版本",
        "服务器地址",
        "服务器地域",
        "房间号",
        "安装时间/第一次打开app的时间",
        "导出",
        "新增",
        "编辑",
        "删除",
        "禁用",
        "分页",
    ]
    for token in required:
        assert token in all_text, token
    print("validated sheets:", wb.sheetnames)
    print("validated total:", total)


def main() -> None:
    wb = build_workbook()
    wb.save(OUTPUT_PATH)
    print(f"generated: {OUTPUT_PATH}")
    validate_workbook()


if __name__ == "__main__":
    main()
