"""Read-only document/workbook/runtime comparison for the 4.40.1 review."""
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.excel_reader import ExcelReader, CASE_ID, CASE_TITLE, REQ_DATA, RESP_ASSERT, RUN_FLAG
from common.case_version import select_version_cases
from tools.build_440_change_document import sections, markdown
from tools.build_case_versions import route_pattern

OUTPUT = ROOT / 'reports/api-4401-coverage-20261111'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def method(value):
    return {'GET2': 'GET', 'POST2': 'POST', 'POST_MULTIPART': 'POST'}.get(value, value)


def fields(value):
    found = set()
    if isinstance(value, dict):
        for key, child in value.items():
            found.add(key)
            found.update(fields(child))
    elif isinstance(value, list):
        for child in value:
            found.update(fields(child))
    return found


def calls(value):
    if isinstance(value, dict):
        if value.get('method') and value.get('path'):
            yield method(value['method']), value['path']
        for child in value.values():
            yield from calls(child)
    elif isinstance(value, list):
        for child in value:
            yield from calls(child)


def route_for(m, path, doc):
    path = re.sub(r'\$\{[^}]+\}', 'VALUE', path or '').split('?', 1)[0]
    matches = [route for route in doc if route[0] == m and re.fullmatch(route_pattern(route[1]), path)]
    # A literal route wins over a parameter route.
    return sorted(matches, key=lambda route: ('{' in route[1], route[1]))[:1]


def tables(section):
    result = {'request': [], 'response': []}
    phase, location = None, None
    for node in section[1]:
        text = node.get_text(' ', strip=True)
        if node.name in ('h3', 'h4') and text in ('请求参数', '返回数据'):
            phase = 'request' if text == '请求参数' else 'response'
            continue
        if node.name == 'p' and text in ('Headers', 'Query', 'Body', '路径参数'):
            location = text
        for table in ([node] if node.name == 'table' else node.find_all('table')):
            for row in table.find_all('tr')[1:]:
                cells = [c.get_text(' ', strip=True) for c in row.find_all(['td', 'th'], recursive=False)]
                if phase and cells:
                    result[phase].append({'location': location if phase == 'request' else None,
                                          'cells': cells})
    return result


def main():
    book, config = ROOT / 'data/test_data_v2.xlsx', ROOT / 'data/config.ini'
    protected = {str(p.relative_to(ROOT)): digest(p) for p in (book, config)}
    latest, old = sections(ROOT / 'api-4.40.1.html'), sections(ROOT / '4.40.0api.html')
    specs = json.loads((ROOT / 'data/ces440_manifest.json').read_text(encoding='utf-8'))['cases']
    versions = json.loads((ROOT / 'data/case_versions.json').read_text(encoding='utf-8'))['cases']
    reader = ExcelReader(str(book))
    try:
        source = [{'sheet_name': sheet, 'case_data': case}
                  for sheet in reader.workbook.sheetnames for case in reader.get_sheet_data(sheet)]
    finally:
        reader.close()
    enabled = [item for item in source if str(item['case_data'].get(RUN_FLAG, '')).upper() in ExcelReader.RUN_FLAG_VALUES]
    chosen, _ = select_version_cases(enabled, '4.40.1')
    selected = {item['case_data'][CASE_ID] for item in chosen}
    entries, not_documented = [], []
    for item in source:
        c = item['case_data']
        cid, m, path = c[CASE_ID], method(c['请求方法']), c['接口路径'] or ''
        spec = specs.get(cid, {})
        routes = route_for(m, path, latest)
        entry = {'id': cid, 'sheet': item['sheet_name'], 'title': c[CASE_TITLE], 'method': m,
                 'path': path, 'enabled_in_excel': item in enabled, 'selected_440': cid in selected,
                 'minimum_version': versions.get(cid, {}).get('min_version'),
                 'request_fields': sorted(fields(c[REQ_DATA])),
                 'response_assertion_fields': list(spec.get('assertions', c[RESP_ASSERT])),
                 'depends': spec.get('depends', []), 'pending': spec.get('pending'),
                 'department_action': spec.get('department_action'),
                 'initialize_missing_root_code': spec.get('initialize_missing_root_code', False),
                 'setup_count': len(spec.get('setup', [])), 'after_count': len(spec.get('after', [])),
                 'route': list(routes[0]) if routes else None}
        entries.append(entry)
        if not routes and m in ('GET', 'POST', 'PUT', 'DELETE', 'HEAD'):
            not_documented.append(entry)
    inventory = []
    for route, section in latest.items():
        matching = [e for e in entries if e['route'] == list(route)]
        helpers = sorted({cid for cid, spec in specs.items()
                          if any(route in route_for(m, p, latest) for m, p in calls(spec))})
        selected_helpers = [cid for cid in helpers if cid in selected]
        inventory.append({'method': route[0], 'path': route[1], 'title': section[0],
                          'reference_only': not route[1].startswith('/api/'),
                          'cases': [e['id'] for e in matching],
                          'selected_cases': [e['id'] for e in matching if e['selected_440']],
                          'disabled_cases': [e['id'] for e in matching if not e['enabled_in_excel']],
                          'pending_cases': [e['id'] for e in matching if e['pending']],
                          'helper_cases': helpers, 'selected_helper_cases': selected_helpers,
                          'request_fields_exercised': sorted(set().union(*(set(e['request_fields']) for e in matching))),
                          'tables': tables(section)})
    changed = [r for r in latest if r in old and latest[r][2] != old[r][2]]
    result = {'source': 'api-4.40.1.html', 'execution_version':'4.40.1', 'source_sha256': digest(ROOT / 'api-4.40.1.html'),
              'protected_sha256': protected,
              'summary': {'document_routes': len(latest),
                          'business_routes': sum(not r['reference_only'] for r in inventory),
                          'workbook_cases': len(entries), 'selected_440': len(selected),
                          'business_routes_without_cases': sum(not r['reference_only'] and not r['cases'] for r in inventory),
                          'business_routes_without_selected_cases': sum(not r['reference_only'] and not r['selected_cases'] for r in inventory),
                          'business_routes_without_any_coverage': sum(not r['reference_only'] and not r['cases'] and not r['helper_cases'] for r in inventory),
                          'business_routes_with_selected_main_or_helper': sum(not r['reference_only'] and bool(r['selected_cases'] or r['selected_helper_cases']) for r in inventory),
                          'added_routes': [list(r) for r in sorted(set(latest) - set(old))],
                          'routes_absent_from_latest': [list(r) for r in sorted(set(old) - set(latest))],
                          'changed_routes': [list(r) for r in changed]},
              'routes': inventory, 'cases': entries, 'workbook_routes_absent_from_document': not_documented}
    assert protected == {str(p.relative_to(ROOT)): digest(p) for p in (book, config)}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / 'coverage.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    matrix = ['# 4.40.1业务接口用例映射', '',
              '主请求和manifest前后置分开计数；有调用不等于全部场景已覆盖或本轮实测通过。', '',
              '| 方法与路径 | 接口名称 | Excel主请求数 | 4.40启用主请求数 | 4.40辅助调用场景数 | 说明 |',
              '|---|---|---:|---:|---:|---|']
    for r in inventory:
        if r['reference_only']:
            continue
        note = ('有启用主请求' if r['selected_cases'] else
                '仅辅助验证调用，缺独立用例' if r['selected_helper_cases'] else
                '历史用例全部停用' if r['cases'] else '未找到覆盖')
        if r['pending_cases']:
            note += '；含pending：' + ', '.join(r['pending_cases'])
        matrix.append(f"| {r['method']} {r['path']} | {r['title']} | {len(r['cases'])} | "
                      f"{len(r['selected_cases'])} | {len(r['selected_helper_cases'])} | {note} |")
    (OUTPUT / 'endpoint-coverage.md').write_text('\n'.join(matrix)+'\n', encoding='utf-8')
    details = ['# 4.40.1与4.40.0接口定义对照', '', '仅比较本地文档，不把未出现在新版文档等同于服务端一定删除。', '']
    for route in sorted(set(latest) | set(old)):
        if route in latest and route in old and route not in changed:
            continue
        details += [f'## {route[0]} {route[1]}', '']
        for label, doc in [('旧4.40.0', old), ('新4.40.1', latest)]:
            details += [f'### {label}', '']
            if route in doc:
                details.extend(filter(None, (markdown(n) for n in doc[route][1])))
            else:
                details.append('此文档未列出该接口。')
            details.append('')
    (OUTPUT / 'document-diff.md').write_text('\n\n'.join(details), encoding='utf-8')
    print(json.dumps(result['summary'], ensure_ascii=False, indent=2))
    print('UNCOVERED', json.dumps([{k:r[k] for k in ('method','path','title','cases','selected_helper_cases')}
                                  for r in inventory if not r['reference_only'] and not r['selected_cases']], ensure_ascii=False))
    print('ABSENT_IN_DOC', json.dumps(dict(Counter(e['method']+' '+re.sub(r'\$\{[^}]+\}', 'VALUE', e['path'])
                                              for e in not_documented if e['selected_440'])), ensure_ascii=False))


if __name__ == '__main__':
    main()
