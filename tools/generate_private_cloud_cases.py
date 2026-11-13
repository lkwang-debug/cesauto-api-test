from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


OUTPUT = Path(r"E:\VSCode_Project\公有云用例设计\私有云服务器地址上报_新版用例设计与测试用例.xlsx")


LEVELS = [
    ("LOW", "低", "msgKey=null", "disabled=[]", "exit=false", "客户端正常入会，不提示、不禁用功能"),
    ("MEDIUM", "中", "private_cloud.risk.medium", "disabled=[]", "exit=false", "客户端弹窗提示，确认后继续入会"),
    ("HIGH", "高", "private_cloud.risk.high", 'disabled=["create_appshare"]', "exit=false", "客户端允许入会，禁用屏幕共享/create_appshare"),
    ("CRITICAL", "极高", "private_cloud.risk.critical", "disabled=[]", "exit=true", "客户端禁止登录/入会，并退出到登录/入会界面"),
]


DNS_MOCK_ROWS = [
    ("auto-risk-ip.test.local", "10.250.10.20", "内网IP", "用于域名解析后 IP 完全匹配 FLOW-003"),
    ("auto-sg.test.local", "13.250.0.1", "新加坡", "用于东南亚国家匹配 FLOW-009，建议固定 ip2region 或 mock"),
    ("auto-default.test.local", "8.8.4.4", "美国", "用于 DEFAULT 规则，不能命中任何完全/正则/国家规则"),
    ("auto-cn.test.local", "114.114.114.114", "中国", "用于中国国家匹配，可用 mock 保证稳定"),
]


def add_sheet(wb: Workbook, title: str, headers: list[str], rows: Iterable[Iterable[str]]) -> None:
    ws = wb.create_sheet(title)
    ws.append(headers)
    for row in rows:
        ws.append(list(row))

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

    widths: dict[int, int] = {}
    for row in ws.iter_rows():
        for cell in row:
            value = "" if cell.value is None else str(cell.value)
            lines = value.splitlines() or [""]
            width = min(max(len(line) for line in lines) + 2, 72)
            widths[cell.column] = max(widths.get(cell.column, 0), width)

    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = max(width, 12)


def design_rows() -> list[list[str]]:
    return [
        ["总体链路", "真实业务链路", "客户端入会触发上报 -> 签名校验 -> 参数校验 -> 获取客户端 IP -> 解析语言 -> DNS -> 风险规则匹配 -> 风险等级快照 -> 写上报记录 -> 客户端处置。用例必须能按该链路执行。", "P0"],
        ["用例组织", "BOSS接口建规则", "规则准备必须通过 BOSS 接口：risk-level/list 获取 levelId，risk-rule/save 新增/编辑规则，update-status 启停，delete 逻辑删除；不使用文档未定义的测试环境开关。", "P0"],
        ["DB验收", "五张核心表", "围绕 t_app_credential、t_risk_level、t_risk_rule、t_risk_rule_version、t_report_record 验收。每条端到端用例要说明规则表、版本表、上报记录表的校验字段。", "P0"],
        ["签名优先", "鉴权错误优先", "上报接口先校验 X-App-Key/X-Timestamp/X-Nonce/X-Signature；签名失败不进入参数校验、DNS、规则匹配和上报记录写入。", "P0"],
        ["参数校验", "签名后校验", "只有签名成功后才校验 productId、server.addr、server.port、roomId 等业务参数；参数错误返回 40001。", "P0"],
        ["规则顺序", "固定优先级链", "只查询 status=1 且 deleted=0 的 t_risk_rule。匹配顺序：完全匹配 match_type=1 -> 正则 match_type=2 按 priority 最小优先 -> 国家 match_type=3 -> 默认规则 match_type=0 DEFAULT。", "P0"],
        ["完全匹配", "原值和解析 IP", "server.addr 为 IP 时直接匹配 pattern；为域名时，先用域名原值匹配，再使用 DNS 解析后的服务器 IP 匹配。命中完全匹配后停止后续规则。", "P0"],
        ["正则匹配", "多规则 priority", "用 server.addr 原值和解析后 IP 匹配正则。多条正则命中时按 priority 数值最小生效；完全匹配与正则同时命中时完全匹配优先。", "P0"],
        ["国家匹配", "服务器 IP 国家", "国家匹配使用服务器 IP 的 ip2region 结果，不使用 client_ip_region。pattern 支持中文/英文逗号分隔国家名，如 中国,内网IP,Reserved。", "P0"],
        ["默认规则", "DEFAULT 是真实规则", "完全、正则、国家都未命中时查询 match_type=0 且 pattern=DEFAULT 的规则。DEFAULT 返回等级取该规则当前 level_id，不写死 LOW。", "P0"],
        ["版本快照", "历史不变", "新增/编辑规则生成 t_risk_rule_version 并更新 current_version_id；启停不生成版本；删除仅逻辑删除；历史记录通过 version_id 展示命中时快照。", "P0"],
        ["等级编辑", "关联规则新版本", "编辑 t_risk_level 的 msgKey/disabled/exit/status 后，关联该等级的规则需要重新生成版本，保证新上报使用新快照、旧历史仍展示旧快照。", "P0"],
        ["UI验收", "UI图仅参考", "UI截图仅用于 BOSS 后台入口和操作参考，不强验布局、颜色；重点验收字段、流程、状态和历史快照。", "P1"],
        ["测试数据", "可清理可追踪", "所有新增规则 remark 使用 AUTO_CASE_<用例ID>_<日期>；用例结束通过 delete 逻辑删除测试规则，DEFAULT 被修改必须恢复 LOW。", "P0"],
    ]


def environment_rows() -> list[list[str]]:
    rows: list[list[str]] = [
        ["基础凭据", "t_app_credential", "预置有效 appKey/appSecret", "app_key=test-app；app_secret=test-secret；status=1", "用于客户端上报签名。禁用/无效 appKey 用例需另建或修改独立测试凭据，避免影响其他用例。"],
        ["BOSS登录", "BOSS 后台登录态", "已获取有效 BOSS 登录态", "Authorization/Cookie 按测试环境实际填写", "所有 /api/v1/private-cloud/* 接口依赖该登录态。"],
        ["风险等级", "GET /api/v1/private-cloud/risk-level/list", "获取真实 levelId", "LOW/MEDIUM/HIGH/CRITICAL 均 status=1", "用例中不硬编码 levelId，统一从接口响应取得。"],
    ]
    for code, name, msg_key, disabled, exit_flag, action in LEVELS:
        rows.append(["风险等级", "t_risk_level", code, f"levelName={name}; {msg_key}; {disabled}; {exit_flag}; status=1", action])
    for domain, ip, region, remark in DNS_MOCK_ROWS:
        rows.append(["DNS/ip2region mock", "测试环境解析", domain, f"{domain} -> {ip}; ip2region={region}", remark])
    rows.extend([
        ["测试数据命名", "t_risk_rule.remark", "AUTO_CASE_<用例ID>_<日期>", "例如 AUTO_CASE_FLOW-001_20260515", "列表查询或清理时用 remark/pattern 定位测试数据。"],
        ["清理规则", "DELETE /api/v1/private-cloud/risk-rule/delete/{id}", "逻辑删除测试规则", "t_risk_rule.deleted=1；t_risk_rule_version 保留", "不物理删除版本，历史快照可查。"],
        ["恢复 DEFAULT", "POST /api/v1/private-cloud/risk-rule/save", "若修改 DEFAULT，结束时恢复 LOW", 'matchType=0; pattern=DEFAULT; levelId=LOW; status=1; priority=10000', "DEFAULT 是共享配置，必须恢复，避免污染后续用例。"],
    ])
    return rows


def workflow_rows() -> list[list[str]]:
    return [
        ["FLOW-001", "完全匹配 IP-HIGH", "1. risk-level/list 获取 HIGH levelId\n2. risk-rule/save 新增 matchType=1, pattern=10.250.10.10, levelId=HIGH, status=1, priority=100, remark=AUTO_CASE_FLOW-001_<日期>", "t_risk_rule 新增；match_type=1；pattern=10.250.10.10；level_id=HIGH；status=1；deleted=0；current_version_id 非空", 't_risk_rule_version.level_code=HIGH；msg_key=private_cloud.risk.high；disabled=["create_appshare"]；exit=false；pattern=10.250.10.10', "10.250.10.10", "完全匹配 server.addr 原值命中；不进入正则/国家/DEFAULT", "code=0；data.level=HIGH；disabled 包含 create_appshare；exit=false。客户端允许入会但禁用屏幕共享", "report-record/list 按 roomId/keyword 查询；rule.id=新增规则ID；version.id=上报时 current_version_id；t_report_record.server_address=10.250.10.10；version.levelCode=HIGH", "delete 逻辑删除新增规则", "P0"],
        ["FLOW-002", "完全匹配域名-MEDIUM", "1. 获取 MEDIUM levelId\n2. risk-rule/save 新增 matchType=1, pattern=auto-risk-domain.test.local, levelId=MEDIUM, status=1, priority=100", "规则表 pattern 为域名原值，current_version_id 非空", "版本表 level_code=MEDIUM；msg_key=private_cloud.risk.medium；disabled=[]；exit=false", "auto-risk-domain.test.local", "完全匹配 server.addr 原始域名命中；DNS 结果不影响该命中", "level=MEDIUM；disabled=[]；exit=false。客户端弹窗提示，确认后继续入会", "历史 server.addr 保留域名；rule.pattern=auto-risk-domain.test.local；version.levelCode=MEDIUM", "delete 逻辑删除新增规则", "P0"],
        ["FLOW-003", "域名解析 IP 后完全匹配-HIGH", "1. 获取 HIGH levelId\n2. risk-rule/save 新增 matchType=1, pattern=10.250.10.20, levelId=HIGH\n3. DNS/mock: auto-risk-ip.test.local -> 10.250.10.20", "规则 pattern 是解析后的 IP，不是域名；status=1；deleted=0", '版本表 level_code=HIGH；disabled=["create_appshare"]；exit=false', "auto-risk-ip.test.local", "域名原值未命中完全匹配；DNS 解析后 IP=10.250.10.20 命中完全匹配", "level=HIGH；禁用 create_appshare；exit=false。客户端入会后屏幕共享不可用", "t_report_record.server_address=auto-risk-ip.test.local；version.pattern=10.250.10.20；rule.id=新增规则ID", "delete 逻辑删除新增规则；撤销 DNS/mock", "P0"],
        ["FLOW-004", "正则匹配-CRITICAL", "1. 获取 CRITICAL levelId\n2. risk-rule/save 新增 matchType=2, pattern=^172\\.16\\.250\\.\\d+$, levelId=CRITICAL, status=1, priority=100", "t_risk_rule.match_type=2；pattern 为合法正则；priority=100；status=1", "版本表 level_code=CRITICAL；msg_key=private_cloud.risk.critical；exit=true", "172.16.250.20", "完全匹配未命中；正则 ^172\\.16\\.250\\.\\d+$ 命中；不进入国家/DEFAULT", "level=CRITICAL；disabled=[]；exit=true。客户端禁止入会并退出", "历史 version.exit=true；version.levelCode=CRITICAL；t_report_record.version_id 非空", "delete 逻辑删除新增规则", "P0"],
        ["FLOW-005", "正则 priority 最小优先", "1. 新增正则 A: ^203\\.0\\.113\\.\\d+$ -> HIGH, priority=100\n2. 新增正则 B: ^203\\.0\\.113\\.25$ -> CRITICAL, priority=10\n3. 两条均 status=1", "两条 t_risk_rule 均存在且启用；priority 分别为 100 和 10", "两条规则各生成版本；A.level_code=HIGH；B.level_code=CRITICAL", "203.0.113.25", "完全匹配未命中；两条正则均命中；priority=10 的 CRITICAL 生效", "level=CRITICAL；exit=true。客户端禁止入会", "历史 rule.id=正则 B 的规则ID；version.priority=10；不能记录为 priority=100 的规则", "delete 逻辑删除两条正则", "P0"],
        ["FLOW-006", "完全匹配优先于正则", "1. 保留 FLOW-005 两条正则启用\n2. risk-rule/save 新增完全匹配 matchType=1, pattern=203.0.113.25, levelId=LOW, priority=100", "完全匹配规则 status=1；两条正则也 status=1", "完全匹配 LOW 规则有独立版本；正则版本不变", "203.0.113.25", "完全匹配先命中 pattern=203.0.113.25；即使正则 CRITICAL priority=10 也不生效", "level=LOW；disabled=[]；exit=false。客户端正常入会，不弹窗不禁用功能", "历史 rule.id=完全匹配 LOW 规则ID；version.levelCode=LOW；不能是 CRITICAL 正则版本", "delete 逻辑删除三条测试规则", "P0"],
        ["FLOW-007", "启停规则不生成版本且禁用不参与匹配", "1. 新增完全匹配 10.250.10.30 -> CRITICAL\n2. 记录 current_version_id\n3. update-status {id, status=0}\n4. 确认 DEFAULT 或国家规则存在", "t_risk_rule.status 从 1 改 0；current_version_id 不变；deleted=0", "不新增 t_risk_rule_version；版本数量不变", "10.250.10.30", "只查询启用规则，跳过 status=0 的完全匹配；继续走国家或 DEFAULT", "不得返回该 CRITICAL 规则。实际 level 取后续命中国家/DEFAULT，如 LOW 或 DEFAULT 当前等级", "历史 rule.id 不能等于禁用规则ID；t_report_record.version_id 指向实际命中规则版本", "delete 逻辑删除禁用规则", "P0"],
        ["FLOW-008", "国家匹配-中国/内网 LOW", "1. 查询是否已有 matchType=3 pattern 包含 中国,内网IP,Reserved 且 LOW 启用\n2. 若无，通过 risk-rule/save 新增该国家规则", "国家规则 status=1；pattern 支持中文/英文逗号分隔；level_id=LOW", "版本表 level_code=LOW；disabled=[]；exit=false", "10.20.30.40", "完全/正则未命中；服务器 IP ip2region=内网IP；命中国家规则", "level=LOW；客户端正常入会", "历史 version.matchType=3；version.pattern 包含 内网IP；client_ip_region 仍记录客户端公网 IP 地域，不等于服务器 IP 国家", "若本用例新增国家规则则 delete；若使用系统默认则不清理", "P0"],
        ["FLOW-009", "国家匹配-东南亚 MEDIUM", "1. 查询或新增 matchType=3 pattern=新加坡,马来西亚,泰国,越南,印度尼西亚,菲律宾,缅甸,柬埔寨,老挝,文莱,东帝汶，levelId=MEDIUM\n2. DNS/mock auto-sg.test.local -> 13.250.0.1，ip2region=新加坡", "国家规则 status=1；level_id=MEDIUM；priority 按配置保存", "版本表 level_code=MEDIUM；msg_key=private_cloud.risk.medium；exit=false", "auto-sg.test.local", "域名原值和解析 IP 完全/正则未命中；服务器 IP 国家=新加坡；命中东南亚国家规则", "level=MEDIUM；客户端弹窗提示后继续入会；不得返回 HIGH", "历史 version.matchType=3；version.levelCode=MEDIUM；server_address=auto-sg.test.local", "若新增国家规则则 delete；撤销 DNS/mock", "P0"],
        ["FLOW-010", "DEFAULT 规则命中", "1. risk-rule/list 查询 matchType=0, pattern=DEFAULT, status=1\n2. 确认 auto-default.test.local -> 8.8.4.4，ip2region=美国，且无完全/正则/国家规则可命中", "DEFAULT 规则存在；status=1；deleted=0；current_version_id 非空", "DEFAULT 当前版本 level_code 与 t_risk_rule.level_id 对应", "auto-default.test.local", "完全未命中 -> 正则未命中 -> 国家未命中 -> DEFAULT", "返回等级取 DEFAULT 当前 level_id。默认若为 LOW，则客户端正常入会", "历史 rule.pattern=DEFAULT；version.matchType=0；t_report_record.version_id=DEFAULT.current_version_id", "不删除 DEFAULT", "P0"],
        ["FLOW-011", "DEFAULT 等级可配置", "1. 定位 DEFAULT 规则 ID\n2. risk-rule/save 编辑该 ID，将 levelId 改为 MEDIUM，pattern=DEFAULT, matchType=0, status=1, priority=10000\n3. 用例结束恢复 DEFAULT 为 LOW", "t_risk_rule.id 不变；level_id 更新为 MEDIUM；current_version_id 指向新版本", "新增版本 level_code=MEDIUM；旧版本保留；恢复 LOW 时再生成一个 LOW 新版本", "auto-default.test.local", "完全/正则/国家均未命中；命中 DEFAULT 新版本", "level=MEDIUM；客户端弹窗后继续入会。证明 DEFAULT 不写死 LOW", "本次历史 version.levelCode=MEDIUM；恢复后新请求返回 LOW；旧 MEDIUM 历史不变", "必须恢复 DEFAULT 为 LOW，并记录恢复后的 version_id", "P0"],
        ["FLOW-012", "删除规则后历史快照仍可查", "1. 执行 FLOW-001 完成一次 HIGH 上报并记录 ruleId/versionId\n2. DELETE /risk-rule/delete/{ruleId}\n3. 查询历史", "t_risk_rule.deleted=1；status 可保持原值；不物理删除规则定义", "t_risk_rule_version 旧 versionId 仍存在", "10.250.10.10", "删除后新上报不再命中该规则；旧历史仍关联旧 versionId", "旧历史仍展示 HIGH、create_appshare、exit=false；新上报按后续规则/DEFAULT 返回", "report-record/list 能查到旧记录；version.id=删除前 versionId；version.levelCode=HIGH", "无需物理清理；确认测试规则 deleted=1", "P0"],
        ["FLOW-013", "编辑风险等级触发关联规则新版本", "1. 新增 HIGH 完全匹配规则并完成一次上报\n2. risk-level/update 编辑 HIGH disabled=[\"create_appshare\",\"file_share\"], exit=false\n3. 再次使用同一 server.addr 上报\n4. 用例结束恢复 HIGH disabled=[\"create_appshare\"]", "t_risk_level.HIGH disabled 更新；关联 HIGH 规则 current_version_id 更新为新版本", "旧版本 disabled=[\"create_appshare\"]；新版本 disabled=[\"create_appshare\",\"file_share\"]；恢复时再生成恢复版本", "10.250.10.40", "两次均命中同一规则定义 ID，但 version_id 不同", "第一次 HIGH 仅禁用 create_appshare；第二次 HIGH 禁用 create_appshare 和 file_share", "旧历史展示旧 disabled；新历史展示新 disabled；证明历史不受等级修改影响", "恢复 HIGH 等级配置；delete 逻辑删除测试规则", "P0"],
    ]


def detailed_points() -> list[list[str]]:
    rows = [
        ["TP-001", "客户端入会", "触发条件", "场景法", "已配置私有云服务器地址、网络可用、地址格式合法时入会/登录触发上报。", "调用 POST /api/v1/private/server/report；成功后生成 t_report_record。", "P0"],
        ["TP-002", "客户端入会", "未触发条件", "等价类", "未配置私有云地址、网络不可用、地址格式非法。", "未配置不调用；网络不可用不阻塞入会；非法地址前置提示或服务端 40001 后按异常策略处理。", "P0"],
        ["TP-003", "签名校验", "错误优先级", "错误推测", "签名错误且 body 缺少 productId/server.port。", "返回 40105，不返回 40001；不写 t_report_record。", "P0"],
        ["TP-004", "签名校验", "nonce 幂等", "边界值", "同一 appKey+nonce 在 10 分钟内重复请求。", "第一次按业务处理；第二次返回 40103，不新增上报记录。", "P0"],
        ["TP-005", "参数校验", "签名后校验", "等价类", "正确签名下分别缺少 productId、server.addr、server.port。", "返回 40001；不进入规则匹配；不写上报记录。", "P0"],
        ["TP-006", "客户端 IP", "X-Forwarded-For 优先", "场景法", "请求头带 X-Forwarded-For=8.8.8.8, 1.1.1.1，RemoteAddr 为代理 IP。", "client_ip 取首个有效公网 IP；client_ip_region 按客户端 IP 落库。", "P1"],
        ["TP-007", "语言", "Accept-Language", "等价类", "缺省、zh-CN、en-US、fr-FR 不支持语言。", "缺省和不支持语言回退 zh-CN；支持语言返回对应 i18n 文案。", "P1"],
        ["TP-008", "规则匹配", "只查启用规则", "状态迁移", "启用规则命中后通过 update-status 禁用，再次上报相同地址。", "禁用规则不参与新匹配；启停不生成版本。", "P0"],
        ["TP-009", "规则匹配", "完全匹配 IP", "判定表", "BOSS 新增 matchType=1 pattern=10.250.10.10 HIGH。", "客户端上报 10.250.10.10 返回 HIGH；历史记录 rule.id 和 version.id 正确。", "P0"],
        ["TP-010", "规则匹配", "完全匹配域名", "判定表", "BOSS 新增 matchType=1 pattern=auto-risk-domain.test.local MEDIUM。", "域名原值命中 MEDIUM，DNS 不影响该命中。", "P0"],
        ["TP-011", "规则匹配", "域名解析 IP 完全匹配", "判定表", "BOSS 新增 IP 规则 10.250.10.20 HIGH；域名解析到该 IP。", "server.addr 原值不匹配时，解析后 IP 命中 HIGH。", "P0"],
        ["TP-012", "规则匹配", "正则匹配", "判定表", "BOSS 新增 ^172\\.16\\.250\\.\\d+$ CRITICAL。", "172.16.250.20 命中 CRITICAL，客户端禁止入会。", "P0"],
        ["TP-013", "规则匹配", "正则 priority", "判定表", "两条正则同时命中 203.0.113.25，priority=10 和 100。", "priority=10 的规则生效。", "P0"],
        ["TP-014", "规则匹配", "完全优先于正则", "判定表", "203.0.113.25 同时命中完全匹配 LOW 和正则 CRITICAL。", "返回 LOW，证明完全匹配优先。", "P0"],
        ["TP-015", "规则匹配", "国家中国/内网", "判定表", "server.addr=10.20.30.40，ip2region=内网IP。", "命中 中国,内网IP,Reserved 国家规则 LOW。", "P0"],
        ["TP-016", "规则匹配", "东南亚国家", "判定表", "auto-sg.test.local -> 13.250.0.1，ip2region=新加坡。", "命中东南亚国家规则 MEDIUM，不返回 HIGH。", "P0"],
        ["TP-017", "规则匹配", "DEFAULT 命中", "判定表", "完全/正则/国家均未命中。", "命中 DEFAULT；返回等级取 DEFAULT 当前 level_id。", "P0"],
        ["TP-018", "规则版本", "新增/编辑生成版本", "状态迁移", "risk-rule/save 新增规则、编辑规则 levelId/pattern/priority。", "每次保存生成 t_risk_rule_version，并更新 current_version_id。", "P0"],
        ["TP-019", "规则版本", "启停不生成版本", "状态迁移", "update-status 启用/禁用规则。", "只改 t_risk_rule.status；版本表不新增记录。", "P0"],
        ["TP-020", "规则版本", "删除历史保留", "状态迁移", "delete 逻辑删除已被历史命中的规则。", "deleted=1；历史仍通过 version_id 展示旧快照。", "P0"],
        ["TP-021", "风险等级", "等级编辑", "状态迁移", "risk-level/update 修改 HIGH disabled 为 create_appshare,file_share。", "关联 HIGH 规则生成新版本；旧历史不变；新上报返回新 disabled。", "P0"],
        ["TP-022", "历史明细", "筛选查询", "等价类", "keyword、clientIp、clientIpRegion、clientType、clientVersion、levelCode、matchedRuleId、时间范围。", "返回符合条件记录；字段来自 t_report_record + t_risk_rule_version 快照。", "P1"],
        ["TP-023", "导出", "导出一致性", "场景法", "使用与历史列表相同筛选条件导出。", "导出 Excel 内容与列表筛选一致，不受分页参数限制。", "P1"],
        ["TP-024", "BOSS列表", "当前配置展示", "场景法", "规则编辑后查询 risk-rule/list。", "列表通过 current_version_id 展示当前生效 pattern/levelCode/msgKey/disabled/exit/status/priority。", "P0"],
        ["TP-025", "数据污染", "测试清理", "场景法", "所有 AUTO_CASE_* 测试规则执行后清理；DEFAULT/HIGH 配置恢复。", "不会影响后续用例和线上默认配置；清理后历史仍可查。", "P0"],
    ]
    for row in workflow_rows():
        rows.append([row[0].replace("FLOW", "TP-FLOW"), "端到端业务流", row[1], "业务流程法", f"BOSS准备：{row[2]}\n客户端 server.addr={row[5]}\n匹配路径：{row[6]}", f"响应/客户端：{row[7]}\n历史/DB：{row[8]}", row[10]])
    return rows


def functional_cases() -> list[list[str]]:
    cases = [
        ["客户端入会-未配置私有云地址不触发上报", "P1", "客户端未配置私有云服务器地址。", "1. 启动客户端\n2. 加入会议\n3. 观察网络请求和后台记录", "不调用 /api/v1/private/server/report；客户端正常入会。"],
        ["客户端入会-网络不可用不阻塞", "P0", "客户端配置合法私有云地址；断开外网或 mock 上报接口超时。", "1. 加入会议触发上报\n2. 模拟上报超时/网络失败\n3. 观察入会、提示和日志", "客户端不崩溃不卡死；不因上报失败错误触发 CRITICAL；按产品定义降级或重试。"],
        ["客户端入会-非法地址前置处理", "P0", "客户端配置空串、含空格、非法域名或非法端口。", "1. 保存配置或加入会议\n2. 观察客户端校验和上报请求", "优先客户端提示用户检查地址；若仍上报，服务端签名成功后返回 40001；不写 t_report_record。"],
    ]

    for row in workflow_rows():
        cases.append([
            f"端到端-{row[1]}",
            row[10],
            f"已获取有效 BOSS 登录态；t_app_credential 中 test-app 有效；通过 risk-level/list 获取真实 levelId。\nBOSS准备：{row[2]}\nDNS/ip2region 按用例需要固定；客户端可配置私有云 server.addr={row[5]}。",
            f"1. 按前置调用 BOSS 接口创建/编辑/启停/删除规则\n2. 查询 risk-rule/list 或 DB 校验规则表和版本表\n3. 客户端使用 server.addr={row[5]} 入会并上报\n4. 观察客户端处置\n5. 调 report-record/list 查询本次 roomId/keyword 记录\n6. 按清理方式处理：{row[9]}",
            f"规则表：{row[3]}\n版本表：{row[4]}\n匹配路径：{row[6]}\n响应与客户端：{row[7]}\n历史/DB：{row[8]}",
        ])

    cases.extend([
        ["BOSS规则管理-分页列表和筛选", "P0", "已存在不同 matchType、levelCode、status 的 AUTO_CASE 测试规则。", "1. 调 /risk-rule/list?pageNum=1&pageSize=20\n2. 分别按 keyword、matchType、levelCode、status 查询\n3. 对照 DB 和版本快照", "列表 total/pageNum/pageSize 正确；list 字段来自 t_risk_rule.current_version_id 关联版本与 t_risk_level；筛选条件准确。"],
        ["BOSS规则管理-新增/编辑参数校验", "P0", "已获取 BOSS 登录态。", "1. 保存非法正则 pattern\n2. 保存 DEFAULT 但 pattern 非 DEFAULT\n3. 保存不存在或禁用的 levelId\n4. 保存国家规则空 pattern\n5. 保存 priority/status 缺省", "非法参数被拒绝且不写版本；priority 缺省为 100、status 缺省为 1；成功保存时生成版本。"],
        ["BOSS规则管理-启用禁用规则", "P0", "已有 AUTO_CASE 测试规则 status=1，且记录 current_version_id 和版本数。", "1. 调 update-status 禁用\n2. 查询 DB 和列表\n3. 客户端再次入会上报\n4. 调 update-status 启用", "禁用/启用只改 t_risk_rule.status，不新增版本；禁用期间不参与匹配；重新启用后可再次命中原 current_version_id。"],
        ["BOSS规则管理-删除规则", "P0", "已有被上报记录命中的 AUTO_CASE 规则。", "1. DELETE /risk-rule/delete/{id}\n2. 查询列表和 DB\n3. 查询历史明细\n4. 使用相同 server.addr 再次上报", "规则逻辑删除 deleted=1，不在新匹配和默认列表展示；版本保留；旧历史仍展示命中时快照。"],
        ["BOSS风险等级-查询和编辑", "P0", "LOW/MEDIUM/HIGH/CRITICAL 存在。", "1. 查询 risk-level/list\n2. 编辑 HIGH disabled=[\"create_appshare\",\"file_share\"]\n3. 执行命中 HIGH 的上报\n4. 恢复 HIGH disabled=[\"create_appshare\"]", "level_code/level_name/sort_order 不可修改；disabled/exit/msgKey/status 可按设计修改；关联规则生成新版本；历史快照正确。"],
        ["历史明细-多条件查询", "P1", "已产生多条不同 level、clientIp、clientVersion、roomId 的上报记录。", "1. 按 keyword/server.addr 模糊查询\n2. 按 clientIp/clientIpRegion 查询\n3. 按 clientType/clientVersion/levelCode/matchedRuleId/时间范围查询", "筛选结果准确；响应中的 rule 为规则定义信息，version 为命中时快照；clientIpRegion 是客户端 IP 地域。"],
        ["导出上报记录", "P1", "历史明细中存在符合筛选条件的数据。", "1. 调 /report-record/export，传入与列表相同筛选条件\n2. 打开导出 Excel 核对内容", "返回文件流；导出内容与筛选条件一致；不受 pageNum/pageSize 限制；包含 server、client、rule、version 关键字段。"],
    ])
    return cases


def api_cases() -> list[list[str]]:
    sign_headers = (
        "Content-Type: application/json\n"
        "Accept-Language: zh-CN\n"
        "X-App-Key: test-app\n"
        "X-Timestamp: 当前 Unix 秒\n"
        "X-Nonce: 唯一随机串\n"
        "X-Signature: 使用 test-secret 按 body 原始字节 MD5 + HMAC-SHA256 生成"
    )
    boss_headers = "BOSS 后台有效登录态 Authorization/Cookie"
    body_tpl = '{{"productId":"fmmeeting","clientVersion":"4.39.5.1","server":{{"addr":"{}","port":"1089"}},"roomId":"{}"}}'

    cases = [
        ["API-001", "上报接口/签名", "签名头缺失", "POST /api/v1/private/server/report", "分别缺少 X-App-Key/X-Timestamp/X-Nonce/X-Signature", body_tpl.format("10.250.10.10", "API-001"), "t_app_credential 存在有效 test-app。", "200 或业务 HTTP 状态", "code=40101；data=null", "不写 nonce；不写 t_report_record；不进入规则匹配。", "P0"],
        ["API-002", "上报接口/签名", "时间戳过期", "POST /api/v1/private/server/report", sign_headers.replace("当前 Unix 秒", "当前 Unix 秒 - 301"), body_tpl.format("10.250.10.10", "API-002"), "按过期 timestamp 重新生成正确签名。", "200 或业务 HTTP 状态", "code=40102；data=null", "不进入参数校验和规则匹配。", "P0"],
        ["API-003", "上报接口/签名", "nonce 重复", "POST /api/v1/private/server/report", sign_headers, body_tpl.format("10.250.10.10", "API-003"), "第一次请求签名正确并成功写入 nonce。", "200 或业务 HTTP 状态", "第二次使用相同 nonce 返回 code=40103；data=null", "第二次不新增 t_report_record。", "P0"],
        ["API-004", "上报接口/签名", "appKey 无效或禁用", "POST /api/v1/private/server/report", sign_headers.replace("test-app", "disabled-or-invalid-app"), body_tpl.format("10.250.10.10", "API-004"), "t_app_credential 中该 appKey 不存在或 status=0。", "200 或业务 HTTP 状态", "code=40104；data=null", "不写 t_report_record。", "P0"],
        ["API-005", "上报接口/签名", "签名错误优先于参数错误", "POST /api/v1/private/server/report", sign_headers.replace("使用 test-secret 按 body 原始字节 MD5 + HMAC-SHA256 生成", "错误签名"), '{"clientVersion":"4.39.5.1","server":{"addr":"10.250.10.10"}}', "appKey 有效。", "200 或业务 HTTP 状态", "code=40105；不返回 40001", "证明参数校验在签名校验之后；不写上报记录。", "P0"],
        ["API-006", "上报接口/参数", "签名成功后必填参数缺失", "POST /api/v1/private/server/report", sign_headers, "分别缺少 productId、server.addr、server.port，且每个 body 都重新生成正确签名", "签名正确。", "200 或业务 HTTP 状态", "code=40001；data=null", "不写 t_report_record。", "P0"],
        ["API-007", "风险等级接口", "查询风险等级列表", "GET /api/v1/private-cloud/risk-level/list", boss_headers, "无", "已获取 BOSS 登录态。", "200", "返回 LOW/MEDIUM/HIGH/CRITICAL；HIGH.disabled 包含 create_appshare；exit 与设计一致", "用于后续规则保存的 levelId 来源；不硬编码 ID。", "P0"],
    ]

    for row in workflow_rows():
        cases.append([
            row[0].replace("FLOW", "API-FLOW"),
            "接口链路/BOSS建规则到客户端上报",
            row[1],
            "BOSS: GET /risk-level/list -> POST /risk-rule/save 或 update-status/delete -> POST /api/v1/private/server/report -> GET /report-record/list",
            f"BOSS: {boss_headers}\n客户端: {sign_headers}\nX-Forwarded-For: 8.8.8.8",
            f"BOSS准备：{row[2]}\n客户端 body：{body_tpl.format(row[5], row[0])}",
            "使用 BOSS 接口创建/编辑出的真实规则 ID；签名按最终 body 原始字节生成；DNS/ip2region 按用例 mock 固定。",
            "200",
            row[7],
            f"规则表：{row[3]}\n版本表：{row[4]}\n历史/DB：{row[8]}\nclient_ip=8.8.8.8；client_ip_region 按客户端 IP 解析；server_port=1089；room_id={row[0]}",
            row[10],
        ])

    cases.extend([
        ["API-021", "规则列表接口", "分页查询风险规则列表", "GET /api/v1/private-cloud/risk-rule/list", boss_headers, "keyword=AUTO_CASE&pageNum=1&pageSize=20", "已通过 save 创建多条 AUTO_CASE 规则。", "200", "data.total/pageNum/pageSize/list 正确；list 含 matchType/pattern/levelCode/msgKey/disabled/exit/status/priority/updateTime", "列表通过 t_risk_rule.current_version_id 关联版本和等级展示当前配置。", "P0"],
        ["API-022", "规则列表接口", "按 matchType/levelCode/status 筛选", "GET /api/v1/private-cloud/risk-rule/list", boss_headers, "matchType=2&levelCode=CRITICAL&status=1&pageNum=1&pageSize=20", "存在启用 CRITICAL 正则规则。", "200", "返回记录均满足 matchType=2、levelCode=CRITICAL、status=1", "与 DB 查询结果一致。", "P1"],
        ["API-023", "规则保存接口", "非法正则 pattern", "POST /api/v1/private-cloud/risk-rule/save", boss_headers, '{"matchType":2,"pattern":"^(203\\\\.0","levelId":"CRITICAL_ID","status":1,"priority":100,"remark":"AUTO_CASE_INVALID_REGEX"}', "CRITICAL_ID 来自 risk-level/list。", "200 或业务 HTTP 状态", "code 非 0；提示正则非法", "不新增 t_risk_rule；不新增 t_risk_rule_version。", "P0"],
        ["API-024", "规则保存接口", "DEFAULT pattern 非 DEFAULT", "POST /api/v1/private-cloud/risk-rule/save", boss_headers, '{"matchType":0,"pattern":"NOT_DEFAULT","levelId":"LOW_ID","status":1,"priority":10000}', "LOW_ID 来自 risk-level/list。", "200 或业务 HTTP 状态", "应拒绝保存或规范化为 DEFAULT；按产品/开发定义验收", "若拒绝，不新增规则/版本；若规范化，DB pattern 必须为 DEFAULT。", "P0"],
        ["API-025", "规则保存接口", "levelId 不存在或禁用", "POST /api/v1/private-cloud/risk-rule/save", boss_headers, '{"matchType":1,"pattern":"10.250.10.99","levelId":999999,"status":1,"priority":100}', "levelId=999999 不存在或对应等级 status=0。", "200 或业务 HTTP 状态", "code 非 0；提示风险等级不存在或不可用", "不写 t_risk_rule_version。", "P0"],
        ["API-026", "规则启停接口", "update-status 不生成版本", "POST /api/v1/private-cloud/risk-rule/update-status", boss_headers, '{"id":"AUTO_CASE_RULE_ID","status":0}', "规则已存在，记录 current_version_id 和版本数。", "200", "code=0", "t_risk_rule.status=0；current_version_id 不变；版本数不变。", "P0"],
        ["API-027", "规则删除接口", "逻辑删除规则", "DELETE /api/v1/private-cloud/risk-rule/delete/{id}", boss_headers, "path id=AUTO_CASE_RULE_ID", "规则已存在且可能有历史上报。", "200", "code=0", "t_risk_rule.deleted=1；版本表不删除；旧历史可查。", "P0"],
        ["API-028", "风险等级接口", "编辑 HIGH disabled 并生成关联规则版本", "POST /api/v1/private-cloud/risk-level/update", boss_headers, '{"id":"HIGH_ID","msgKey":"private_cloud.risk.high","disabled":["create_appshare","file_share"],"exit":false,"status":1}', "HIGH_ID 来自 risk-level/list；存在关联 HIGH 的测试规则。", "200", "code=0", "t_risk_level 更新；关联 HIGH 规则生成新 current_version_id；旧版本保留。", "P0"],
        ["API-029", "历史明细接口", "按 clientIpRegion 查询", "GET /api/v1/private-cloud/report-record/list", boss_headers, "clientIpRegion=美国&pageNum=1&pageSize=20", "已执行带 X-Forwarded-For=8.8.8.8 且地域 mock 为美国的上报。", "200", "list 中 clientIpRegion 包含 美国；version 快照字段完整", "验证 client_ip_region 来自客户端 IP，不等同于服务器风险匹配 IP。", "P1"],
        ["API-030", "历史明细接口", "按 matchedRuleId 查询", "GET /api/v1/private-cloud/report-record/list", boss_headers, "matchedRuleId=AUTO_CASE_RULE_ID&pageNum=1&pageSize=20", "该规则已被一次上报命中。", "200", "返回记录 rule.id=AUTO_CASE_RULE_ID；version.id 为命中时版本", "规则后续编辑/删除后，旧历史仍显示旧 version 快照。", "P0"],
        ["API-031", "导出接口", "导出上报记录", "GET /api/v1/private-cloud/report-record/export", boss_headers, "levelCode=HIGH&startTime=当天00:00:00&endTime=当天23:59:59", "当天存在 HIGH 上报记录。", "200", "返回 Excel 文件流", "导出内容与 report-record/list 同筛选条件一致，且不受分页参数限制。", "P1"],
    ])
    return cases


def review_rows() -> list[list[str]]:
    return [
        ["产品经理", "阻断", "原用例使用了文档未定义的测试环境开关，产品和接口没有提供该能力，测试不可执行。", "已改为通过 BOSS risk-rule/save、update-status、delete 创建真实规则状态，并在用例中写清清理/恢复方式。", "通过"],
        ["产品经理", "阻断", "客户端入会规则命中没有串起 BOSS 管理、DB 生效、客户端响应、历史快照，无法覆盖业务闭环。", "新增 13 条 FLOW 端到端矩阵，每条均包含 BOSS准备、规则表、版本表、客户端 server.addr、匹配路径、响应处置、历史校验。", "通过"],
        ["产品经理", "高", "HIGH 禁用能力原口径与设计/补充中的 create_appshare 不一致。", "全量统一为 create_appshare；等级编辑用例扩展 create_appshare + file_share。", "通过"],
        ["产品经理", "高", "DEFAULT 规则容易被误解为系统常量 LOW。", "新增 FLOW-010/FLOW-011，验证 DEFAULT 是真实规则且 level_id 可配置，修改后必须恢复 LOW。", "通过"],
        ["产品经理", "中", "UI 图只能作为参考，不能把颜色/布局写成硬验收。", "用例设计中明确 UI 图仅作为 BOSS 后台入口和操作参考，重点验字段与流程。", "通过"],
        ["资深测试", "阻断", "规则匹配优先级覆盖不足：完全、正则 priority、国家、默认、禁用/删除规则都需要链路验收。", "FLOW-001~FLOW-011 覆盖四类规则、完全优先正则、正则 priority、禁用跳过、国家/DEFAULT。", "通过"],
        ["资深测试", "高", "缺少 t_risk_rule_version 快照和 t_report_record.version_id 校验。", "每条 FLOW 和 API-FLOW 均写明 current_version_id、version.level_code/msg_key/disabled/exit、t_report_record.version_id。", "通过"],
        ["资深测试", "高", "等级编辑对历史快照影响是高风险点。", "新增 FLOW-013 和 API-028，验证 risk-level/update 后关联规则生成新版本，新旧历史分离。", "通过"],
        ["资深测试", "高", "client_ip_region 容易与服务器 IP 国家混淆。", "TP-006、TP-016、API-029、FLOW-008 明确：国家匹配用服务器 IP，client_ip_region 仅用于上报记录和历史筛选。", "通过"],
        ["资深测试", "中", "测试数据污染风险。", "环境准备 Sheet 定义 AUTO_CASE remark、delete 清理、DEFAULT/HIGH 恢复要求。", "通过"],
        ["二次评审结论", "结论", "用例已从“静态预置规则表”改成“真实后台接口驱动的可执行业务链路”。", "仍需执行前确认测试环境是否支持 DNS/ip2region mock，以及 BOSS save 返回规则 ID 的实际字段名。", "可执行评审通过"],
    ]


def build_workbook(output: Path) -> None:
    wb = Workbook()
    wb.remove(wb.active)

    add_sheet(wb, "用例设计", ["分类", "主题", "设计说明", "优先级"], design_rows())
    add_sheet(wb, "环境与基础数据", ["数据类别", "来源/接口/表", "数据项", "具体要求", "用途/说明"], environment_rows())
    add_sheet(wb, "业务流用例矩阵", ["用例ID", "场景", "BOSS接口准备", "规则表预期", "版本表预期", "客户端入会server.addr", "预期匹配路径", "预期响应/客户端处置", "上报记录/历史校验", "清理方式", "优先级"], workflow_rows())
    add_sheet(wb, "详细测试点", ["测试点ID", "模块", "功能点", "设计方法", "测试点", "预期结果", "优先级"], detailed_points())
    add_sheet(wb, "功能测试用例", ["CaseName（用例名称）", "Importance（用例级别）", "Preconditions（前置条件）", "StepActions（步骤）", "ExpectedResults（期望结果）"], functional_cases())
    add_sheet(wb, "接口测试用例", ["用例ID", "模块", "接口名称", "方法URL", "请求头", "请求参数/体", "前置条件", "预期响应码", "预期响应体/数据", "后置校验（DB等）", "优先级"], api_cases())
    add_sheet(wb, "评审记录", ["评审角色", "严重级别", "评审意见", "修改结果", "二次评审状态"], review_rows())

    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = False

    output.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(OUTPUT))
    args = parser.parse_args()
    build_workbook(Path(args.output))
    print(f"generated: {args.output}")


if __name__ == "__main__":
    main()
