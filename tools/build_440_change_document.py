from pathlib import Path
import re

from bs4 import BeautifulSoup, NavigableString


ROOT = Path(__file__).resolve().parents[1]


def sections(path):
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    result = {}
    for heading in soup.find_all("h2"):
        nodes = []
        for node in heading.next_siblings:
            if getattr(node, "name", None) in ("h1", "h2"):
                break
            if not isinstance(node, NavigableString):
                nodes.append(node)
        text = "\n".join(n.get_text(" ", strip=True) for n in nodes)
        route = re.search(r"Path\W+(/\S*)", text)
        method = re.search(r"Method\W+([A-Z]+)", text)
        if route and method:
            result[(method[1], route[1])] = (heading.get_text(" ", strip=True), nodes, " ".join(text.split()))
    return result


def markdown(node):
    if node.name == "table":
        rows = []
        for tr in node.find_all("tr"):
            cells = [c.get_text(" ", strip=True).replace("|", "\\|").replace("\n", " ") for c in tr.find_all(["th", "td"], recursive=False)]
            if cells:
                rows.append(cells)
        if not rows:
            return ""
        width = max(map(len, rows))
        rows = [r + [""] * (width - len(r)) for r in rows]
        rows.insert(1, ["---"] * width)
        return "\n".join("| " + " | ".join(r) + " |" for r in rows)
    if node.name == "pre":
        return "```text\n" + node.get_text().strip() + "\n```"
    if node.name in ("h3", "h4", "h5"):
        return "#### " + node.get_text(" ", strip=True)
    if node.find(["table", "pre"]):
        return "\n\n".join(markdown(c) if not isinstance(c, NavigableString) else str(c).strip() for c in node.children)
    return node.get_text(" ", strip=True)


def main():
    old = sections(ROOT / "CES4.39.8_新.html")
    new = sections(ROOT / "4.40.0api.html")
    added = [k for k in new if k not in old]
    changed = [k for k in new if k in old and new[k][2] != old[k][2]]
    regression = [("POST", "/api/v1/department/list"), ("POST", "/api/v1/room/authUser")]
    comparison = (ROOT / "docs/CES-4.40.0-api-comparison.md").read_text(encoding="utf-8")
    # Include the audited change register before the full protocol definitions.
    overview = comparison[comparison.index("## 新增接口"):comparison.index("## 当前自动化")]
    title = "CES 4.40.0 对外接口变更文档"
    intro = (
        f"# {title}\n\n"
        "整理日期：2026-09-14。范围：本次版本变更及改动清单指定回归接口。\n\n"
        "依据：4.40.0api.html（新版协议）、4.40.0-对外接口改动内容.xlsx（改动范围）、CES4.39.8_新.html（旧版对照）。"
        "文档冲突保持原文并列入待确认项，不将推测作为接口约定。以下定义来自本地导出文件，未连接环境验证。\n\n"
        f"共 {len(added)} 个新增接口、{len(changed)} 个既有接口定义变化、2 个清单指定且协议未变的回归接口。"
        "会控路径包含 CLOSE 和 USER_REMOVE 两项变更；完整会控定义附后，其他 operate 不代表本次新增。\n\n"
    )
    md = [intro, overview, "## 完整接口定义\n\n以下保留新版请求位置、类型、必填、默认值、备注和返回结构。通用鉴权沿用现有 Token 机制；不得因为新增条目未重复列出 Authorization 就认定无需鉴权。"]
    fragments = []
    for index, key in enumerate(added + changed + regression, 1):
        name, nodes, _ = new[key]
        kind = "新增" if key in added else "变更" if key in changed else "回归"
        md.append(f"### {index}. [{kind}] {name}\n\n`{key[0]} {key[1]}`")
        md.extend(filter(None, (markdown(n) for n in nodes)))
        fragment = BeautifulSoup("".join(str(n) for n in nodes), "html.parser")
        for tag in fragment.find_all(True):
            for attr in list(tag.attrs):
                if attr not in ("colspan", "rowspan"):
                    del tag[attr]
        fragments.append(f'<section id="api-{index}"><h2>{index}. [{kind}] {name}</h2>{fragment}</section>')
    md.append("## 使用说明\n\n错误码与返回字段以明确协议和环境验证为依据。文档未给出的错误码、默认行为、批量事务策略不得自行补成确定值。用例设计需覆盖入参边界、权限结果和返回一致性，详见前文待确认项。")
    dest = ROOT / "docs/CES-4.40.0-interface-changes.md"
    dest.write_text("\n\n".join(md) + "\n", encoding="utf-8")
    # A self-contained HTML copy preserves all source tables for convenient review.
    import html
    toc = "".join(f'<li><a href="#api-{i}">{new[k][0]} — {k[0]} {k[1]}</a></li>' for i, k in enumerate(added + changed + regression, 1))
    page = f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{title}</title>
<style>body{{font:15px/1.7 "Microsoft YaHei",sans-serif;max-width:1200px;margin:32px auto;padding:0 24px;color:#222}}table{{border-collapse:collapse;width:100%;margin:16px 0}}td,th{{border:1px solid #ccc;padding:8px;overflow-wrap:anywhere;text-align:left}}th{{background:#eef3f5}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f5f6;padding:16px}}section{{border-top:2px solid #ddd;margin-top:40px}}a{{color:#006c8a}}h2{{font-size:22px}}</style>
<h1>{title}</h1><p>整理日期：2026-09-14；依据新版 HTML、版本改动 Excel 与旧版 HTML。本地文档核对，未实测。</p>
<h2>变更清单与待确认事项</h2><pre>{html.escape(overview)}</pre><h2>接口目录</h2><ol>{toc}</ol>{''.join(fragments)}</html>'''
    dest.with_suffix(".html").write_text(page, encoding="utf-8")
    assert len(fragments) == len(set(added + changed + regression))
    print(f"added={len(added)}, changed={len(changed)}, regression={len(regression)}, definitions={len(fragments)}")
    print(dest)


if __name__ == "__main__":
    main()
