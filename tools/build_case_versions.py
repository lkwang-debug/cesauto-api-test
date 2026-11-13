"""Audit workbook compatibility against the three local API documents.

Generates execution metadata; does not rewrite Excel or call the live API.
"""
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.excel_reader import ExcelReader
from tools.build_440_change_document import sections
from common.protocol_versions import bindings, introduced_440, payload as protocol_payload, PROFILES, SOURCE
from common.api_versions import normalize

DOCUMENTS = {'4.39.7': '4.39.7api.html', '4.39.8': 'CES4.39.8_新.html', '4.40.0': '4.40.0api.html', '4.40.1': 'api-4.40.1.html'}
VERSIONS = tuple(DOCUMENTS)
NATIVE_440 = ('dept_440_', 'U09_', 'U10_', 'R05_', 'MC09_', 'S28_', 'S29_')


def route_pattern(route):
    return '^' + re.sub(r'\\\{[^}]+\\\}', '[^/]+', re.escape(route)) + '$'


def request_fields(section):
    fields, active = set(), False
    for node in section[1]:
        if node.name in ('h3', 'h4'):
            title = node.get_text(' ', strip=True)
            if title == '请求参数':
                active = True
            elif title == '返回数据':
                active = False
        if not active:
            continue
        tables = [node] if node.name == 'table' else node.find_all('table')
        for table in tables:
            for row in table.find_all('tr')[1:]:
                cells = row.find_all(['td', 'th'], recursive=False)
                if not cells:
                    continue
                name = cells[0].get_text(' ', strip=True)
                if re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', name):
                    fields.add(name)
    return fields - {'Content', 'Authorization'}


def latest(left, right):
    left, right = normalize(left), normalize(right)
    return left if VERSIONS.index(left) >= VERSIONS.index(right) else right


def main():
    docs = {version: sections(ROOT / filename) for version, filename in DOCUMENTS.items()}
    routes = {}
    features = []
    for version in VERSIONS:
        for (method, path), section in docs[version].items():
            key = method + ' ' + path
            routes.setdefault(key, {'method': method, 'path': path, 'min_version': version,
                                    'source': DOCUMENTS[version]})
            if version == '4.39.7':
                continue
            previous = docs[VERSIONS[VERSIONS.index(version) - 1]].get((method, path))
            if previous:
                for field in sorted(request_fields(section) - request_fields(previous)):
                    features.append({'method': method, 'path': path, 'field': field,
                                     'min_version': version, 'source': DOCUMENTS[version]})
    # Both are explicitly established by repository documents/user instructions,
    # but missing from the three exported HTML catalogs.
    supplements = [
        {'method': 'POST', 'path': '/api/v1/room/authUserBatch', 'min_version': '4.40.1',
         'source': '已批准S29方案及实际执行记录'},
        *[{'method': method, 'path': '/api/v1/room/watermark/{roomId}', 'min_version': '4.39.8',
           'source': 'room-watermark-api-v1.md'} for method in ('GET', 'POST')],
    ]
    for route in supplements:
        routes[route['method'] + ' ' + route['path']] = route
    features.extend([
        {'method': 'POST', 'path': '/api/v1/room/editRoomRecordSettings', 'field': 'recordMode',
         'equals': 8, 'min_version': '4.39.8', 'source': 'CES4.39.8_新.html'},
        {'method': 'GET', 'path': '/api/v1/room/record-summaries/room', 'field': 'type',
         'equals': 4, 'min_version': '4.40.0', 'source': '4.40.0api.html'},
    ])
    reader = ExcelReader(str(ROOT / 'data/test_data_v2.xlsx'))
    try:
        workbook_cases = [(sheet, case) for sheet in reader.workbook.sheetnames for case in reader.get_sheet_data(sheet)]
    finally:
        reader.close()
    cases = {}
    variant_file = ROOT / 'data/case_assertion_variants.json'
    variants = json.loads(variant_file.read_text(encoding='utf-8')).get('cases', {}) if variant_file.exists() else {}
    for sheet, case in workbook_cases:
        cid = case['用例ID']
        method = {'GET2': 'GET', 'POST2': 'POST', 'POST_MULTIPART': 'POST'}.get(case['请求方法'], case['请求方法'])
        path = re.sub(r'\$\{[^}]+\}', 'VALUE', case['接口路径'] or '')
        minimum, reasons = '4.39.7', []
        if method in ('CALLBACK_CLEAR', 'CALLBACK_WAIT', 'CLIENT_EVENT_CLEAR', 'CLIENT_EVENT_WAIT'):
            reasons.append('本地回调/事件辅助步骤，版本由所属场景确定')
        else:
            matched = [route for route in routes.values() if route['method'] == method
                       and re.fullmatch(route_pattern(route['path']), path)]
            if not matched:
                raise ValueError(f'{cid}: endpoint not audited: {method} {path}')
            route = min(matched, key=lambda item: VERSIONS.index(item['min_version']))
            minimum = route['min_version']
            reasons.append(f"{route['source']}: {route['method']} {route['path']}")
        data = protocol_payload(case, method)
        for feature in features:
            if (isinstance(data, dict) and feature['method'] == method
                    and re.fullmatch(route_pattern(feature['path']), path) and feature['field'] in data
                    and ('equals' not in feature or str(data[feature['field']]) == str(feature['equals']))):
                minimum = latest(minimum, feature['min_version'])
                reasons.append(f"{feature['source']}: 新增请求字段 {feature['field']}")
        serialized = json.dumps({'data': data, 'assert': case['响应断言']}, ensure_ascii=False)
        if cid.startswith(('S27_', 'RW')):
            minimum = latest(minimum, '4.39.8')
            reasons.append('4.39.8新增创会人/独立录制水印完整场景（含前置）')
        if isinstance(data, dict) and path == '/api/v1/room/editRoomRecordSettings' and str(data.get('recordMode')) == '8':
            minimum = latest(minimum, '4.39.8')
            reasons.append('CES4.39.8_新.html: recordMode=8指定用户分流录制')
        if '/record-summaries/room' in path and isinstance(data, dict) and str(data.get('type')) == '4':
            minimum = latest(minimum, '4.40.0')
            reasons.append('4.40.0api.html: type=4会议纪要')
        adaptation = None
        if 'streams' in serialized:
            if cid.startswith(('U06_', 'U08_')):
                minimum = latest(minimum, '4.39.8')
                adaptation = 'single_stream_4398'
                reasons.append('4.39.8使用privateData.stream；4.40使用privateData.streams，执行时转换单流格式')
            else:
                minimum = latest(minimum, '4.40.0')
                reasons.append('4.40.0api.html: privateData.streams多流格式')
        if cid.startswith(NATIVE_440):
            minimum = '4.40.0'
            reasons.append('4.40新增测试/专属前置执行链')
        change = introduced_440(method, path, data, case['响应断言'])
        if change:
            minimum = '4.40.0'
            reasons.append(SOURCE + '；' + change)
        cases[cid] = {'sheet': sheet, 'title': case['用例标题'], 'min_version': minimum,
                      'basis': list(dict.fromkeys(reasons))}
        if adaptation:
            cases[cid]['adaptation'] = adaptation
        if cid in variants:
            cases[cid]['version_overrides'] = variants[cid]
        selected_bindings = bindings(method, path, data)
        if selected_bindings:
            cases[cid]['protocol_profiles'] = selected_bindings
    # Keep scenario preparation, mutations and assertions together. R04 is a
    # multi-endpoint catalog, so its individual cases retain separate minima.
    scenario_minima = {}
    for cid, entry in cases.items():
        group = cid.split('_', 1)[0]
        if re.fullmatch(r'[SU]\d\d', group):
            scenario_minima[group] = latest(scenario_minima.get(group, '4.39.7'), entry['min_version'])
    for cid, entry in cases.items():
        group = cid.split('_', 1)[0]
        if group in scenario_minima and entry['min_version'] != scenario_minima[group]:
            entry['min_version'] = scenario_minima[group]
            entry['basis'].append(f'所属{group}场景包含此版本新增字段，前置与验证保持同版本')
        if entry.get('protocol_profiles'):
            entry['protocol_profiles'] = {version: selected for version, selected in entry['protocol_profiles'].items()
                                          if VERSIONS.index(version) >= VERSIONS.index(entry['min_version'])}
    runtime_manifest = json.loads((ROOT / 'data/ces440_manifest.json').read_text(encoding='utf-8'))
    runtime_specs = runtime_manifest['cases']
    import copy
    by_id = {c['用例ID']:c for _,c in workbook_cases}
    for cid, entry in cases.items():
        spec = runtime_specs.get(cid, {})
        case = by_id[cid]
        method = {'GET2':'GET','POST2':'POST'}.get(case['请求方法'],case['请求方法'])
        path = re.sub(r'\$\{[^}]+\}', 'VALUE', case['接口路径'] or '')
        entry['min_version'] = normalize(entry['min_version'])
        revision_only = (cid.startswith(('S29_', 'R06_')) or
            cid.startswith('U10_') and int(cid.split('_')[1]) >= 69 or
            cid.startswith('dept_440_') and int(cid.split('_')[2]) >= 70 or
            cid.startswith('R05_') and int(cid.split('_')[1]) >= 41 or cid == 'MC09_007')
        if revision_only: entry['min_version'] = '4.40.1'
        if spec.get('coverage_action'):
            entry['min_version'] = spec['min_version']
            entry['runtime_kind'] = spec['runtime_kind']
            if spec.get('disabled_reason'):entry['disabled_reason']=spec['disabled_reason']
        elif cid.startswith(NATIVE_440):
            entry['runtime_kind'] = 'revision'
        elif cid in runtime_specs and cid.startswith('R04_'):
            entry.update(runtime_kind='revision', runtime_from='4.40.0')
        if cid in ('R05_002','R05_003','R05_004','R05_005','R05_008','R05_011','R05_013','R05_014'):
            legacy = copy.deepcopy(case['请求数据'])
            if legacy.get('status') in (3,4):legacy['status'] = {3:1,4:2}[legacy['status']]
            entry.setdefault('version_overrides', {})['4.40.0'] = {'请求数据':legacy,
                '响应断言':{'$.code':'0','$.msg':'contains:SUCCESS','$.data.records':{'op':'type','value':'array'}}}
        entry['protocol_profiles'] = {v:p for v,p in bindings(method,path,protocol_payload(case,method)).items()
                                       if VERSIONS.index(v) >= VERSIONS.index(entry['min_version'])}
        if not entry['protocol_profiles']:entry.pop('protocol_profiles',None)
        if cid=='dept_440_069':entry.setdefault('protocol_profiles',{})['4.40.1']='department_update_440'
    for cid, reason in runtime_manifest.get('retired', {}).items():
        if cid in cases:
            cases[cid]['retired'] = reason
    producers = {}
    for cid, spec in runtime_specs.items():
        for key in {**spec.get('seed', {}), **spec.get('extract', {}), **spec.get('extra_extract', {})}:
            producers.setdefault(key, set()).add(cid)
    for cid, spec in runtime_specs.items():
        if cid not in cases:
            continue
        if cid.startswith(NATIVE_440) or cases[cid].get('runtime_kind'):
            dependencies = list(spec.get('depends', []))
            references = set(re.findall(r'\$\{([^{}]+)\}', json.dumps(spec, ensure_ascii=False)))
            for key in sorted(references):
                owners = producers.get(key, set()) - {cid}
                if len(owners) == 1:
                    dependencies.extend(owners)
            cases[cid]['runtime_depends'] = list(dict.fromkeys(dependencies))
    for _ in range(len(cases)):
        changed = False
        for cid, entry in cases.items():
            for dep in entry.get('runtime_depends', []):
                if VERSIONS.index(cases[dep]['min_version']) > VERSIONS.index(entry['min_version']):
                    entry['min_version'] = cases[dep]['min_version']; changed=True
        if not changed:break
    for cid in ('MC09_008','MC09_012','MC09_013'):
        if cid in cases:
            cases[cid].pop('retired',None)
            cases[cid].update(retired_from='4.40.1',retired_reason='4.40.1已移除clearAuthUsers')
    # The reused room-list producer selects CES440 rooms and must run after a
    # dedicated room has been created when the 4.40 execution chain needs it.
    cases['S24_017']['runtime_depends'] = ['S28_001']
    documents = {version: {'file': filename, 'sha256': hashlib.sha256((ROOT / filename).read_bytes()).hexdigest(),
                           'endpoint_count': len(docs[version])} for version, filename in DOCUMENTS.items()}
    payload = {'schema': 1, 'documents': documents, 'endpoints': list(routes.values()),
               'request_features': features, 'cases': cases, 'protocol_profiles': PROFILES,
               'protocol_source': SOURCE}
    output = ROOT / 'data/case_versions.json'
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    counts = Counter(entry['min_version'] for entry in cases.values())
    print(json.dumps({'cases': len(cases), 'min_version_counts': dict(counts),
                      'request_features': features}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
