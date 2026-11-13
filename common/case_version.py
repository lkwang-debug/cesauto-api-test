"""Version-aware case selection shared by run_tests and pytest collection."""
import copy
import json
import os
import re
from collections import Counter
from pathlib import Path

from common.excel_reader import CASE_ID, REQ_DATA, RESP_ASSERT
from common.protocol_versions import (payload as protocol_payload, profile as protocol_profile,
                                      introduced_440, retired_reason, adapt_record_paths, protocol_minimum)
from common.api_versions import normalize, VERSIONS, rank

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / 'data/case_versions.json'
VERSION_ORDER = {v: i for i, v in enumerate(VERSIONS)}
VERSION_ORDER['4.40'] = VERSION_ORDER['4.40.0']
NATIVE_440 = ('dept_440_', 'U09_', 'U10_', 'R05_', 'MC09_', 'S28_', 'S29_')


def version_family(value):
    return normalize(value)


def execution_version(config):
    raw = os.environ.get('CES_TEST_VERSION') or config.get('test', 'execute_version', '4.40')
    return str(raw).strip(), version_family(raw)


def catalog():
    return json.loads(CATALOG_PATH.read_text(encoding='utf-8'))


def legacy_single_stream(case):
    """Use the 4.39.8 single-stream wire format without rewriting Excel."""
    def private(value):
        if isinstance(value, dict) and 'streams' in value:
            streams = value['streams']
            if not isinstance(streams, list) or len(streams) != 1:
                raise ValueError('旧版本单流格式只能转换恰好一路streams，不能丢弃多流数据')
            return {**{key: item for key, item in value.items() if key != 'streams'}, 'stream': streams[0]}
        return value

    def convert(value):
        if isinstance(value, list):
            return [convert(item) for item in value]
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                converted_key = key.replace('.privateData.streams[0]', '.privateData.stream')
                if key == 'privateData' or key.endswith('.privateData'):
                    item = private(item)
                result[converted_key] = convert(item)
            return result
        return value
    return convert(copy.deepcopy(case))


def select_version_cases(test_cases, target, metadata=None):
    metadata = metadata or catalog()
    family = version_family(target)
    chosen, excluded = [], []
    definitions = metadata['cases']
    for item in test_cases:
        case = item['case_data']
        cid = str(case[CASE_ID])
        if cid not in definitions:
            raise ValueError(f'用例{cid}缺少版本标识；请先运行python tools/build_case_versions.py')
        definition = definitions[cid]
        minimum = normalize(definition['min_version'])
        override = definition.get('version_overrides', {}).get(family)
        if override:
            if set(override) - {'用例标题', REQ_DATA, RESP_ASSERT, '提取规则'}:
                raise ValueError(f'用例{cid}含未支持的版本覆盖字段')
            case = {**copy.deepcopy(case), **copy.deepcopy(override)}
        # Recheck introduced top-level fields even if a row was edited after the
        # catalog was generated. Never send new fields to an older server.
        method = {'GET2': 'GET', 'POST2': 'POST', 'POST_MULTIPART': 'POST'}.get(case['请求方法'], case['请求方法'])
        data = protocol_payload(case, method)
        path = case['接口路径'] or ''
        resolved_path = re.sub(r'\$\{[^}]+\}', 'VALUE', path)
        retired = definition.get('retired') or retired_reason(method, resolved_path, data, family)
        if definition.get('max_version') and rank(family) > rank(definition['max_version']):
            retired = '超出接口适用上限' + definition['max_version']
        if definition.get('retired_from') and rank(family) >= rank(definition['retired_from']):
            retired = definition.get('retired_reason', '此版本已退役')
        if retired:
            excluded.append({'case_id': cid, 'min_version': minimum, 'reason': retired})
            continue
        if method not in ('CALLBACK_CLEAR', 'CALLBACK_WAIT', 'CLIENT_EVENT_CLEAR', 'CLIENT_EVENT_WAIT'):
            routes = []
            for route in metadata.get('endpoints', []):
                template = '^' + re.sub(r'\\\{[^}]+\\\}', '[^/]+', re.escape(route['path'])) + '$'
                if route['method'] == method and re.fullmatch(template, resolved_path):
                    routes.append(route)
            if not routes:
                raise ValueError(f'用例{cid}的接口尚未审计: {method} {path}；请重新生成版本清单')
            endpoint_minimum = min(VERSION_ORDER[route['min_version']] for route in routes)
            if endpoint_minimum > VERSION_ORDER[minimum]:
                minimum = next(version for version, rank in VERSION_ORDER.items() if rank == endpoint_minimum)
        for feature in metadata.get('request_features', []):
            template = '^' + re.sub(r'\\\{[^}]+\\\}', '[^/]+', re.escape(feature['path'])) + '$'
            if (feature['method'] == method and re.fullmatch(template, resolved_path) and isinstance(data, dict)
                    and feature['field'] in data
                    and ('equals' not in feature or str(data[feature['field']]) == str(feature['equals']))
                    and VERSION_ORDER[feature['min_version']] > VERSION_ORDER[minimum]):
                minimum = feature['min_version']
        adaptation_rule = definition.get('adaptation')
        floor = protocol_minimum(method, resolved_path, data, case[RESP_ASSERT])
        minimum = max((minimum, floor), key=rank)
        if 'streams' in json.dumps({'request': data, 'assertions': case[RESP_ASSERT]}, ensure_ascii=False):
            if adaptation_rule != 'single_stream_4398':
                minimum = max((minimum, '4.40.0'), key=rank)
            else:
                try:
                    legacy_single_stream(case)
                except ValueError:
                    minimum = max((minimum, '4.40.0'), key=rank)
        if VERSION_ORDER[minimum] > VERSION_ORDER[family]:
            excluded.append({'case_id': cid, 'min_version': minimum, 'reason': '功能/字段尚未支持'})
            continue
        current = copy.deepcopy(item)
        current['case_data'] = copy.deepcopy(case)
        if family == '4.40.1' and method == 'PUT' and resolved_path == '/api/v1/departments/third/root':
            current['case_data']['接口路径']='/api/v1/departments/third'
            current['case_data'][REQ_DATA]={'$request':True,'query':{'code':data['code']},'body':{'departName':data['departName']}}
        adaptation = adaptation_rule if family == '4.39.8' else None
        if adaptation == 'single_stream_4398':
            current['case_data'] = legacy_single_stream(case)
        selected_protocol = protocol_profile(method, resolved_path, data, family)
        if family == '4.40.1' and method=='PUT' and resolved_path=='/api/v1/departments/third/root':
            selected_protocol='department_update_440'
        if selected_protocol == 'tasks_4401' and isinstance(data,dict):
            desired = {1:3,2:4}.get(data.get('status'),data.get('status'))
            if desired in (3,4,6):
                current['case_data'][REQ_DATA] = {**copy.deepcopy(case[REQ_DATA]),'status':desired}
                current['case_data'][RESP_ASSERT] = {'$.code':'0','$.msg':'contains:SUCCESS',
                    '$.data.records':{'op':'all','rules':{'$.status':desired}}}
        response_paths_adapted = False
        if selected_protocol == 'records_440' and VERSION_ORDER[minimum] < VERSION_ORDER['4.40.0']:
            current['case_data'] = adapt_record_paths(current['case_data'])
            response_paths_adapted = current['case_data'] != case
        current['version_info'] = {'execution_version': str(target), 'version_family': family,
                                   'protocol_version': family,
                                   'min_version': minimum, 'adaptation': adaptation,
                                   'basis': definition['basis'], 'protocol_profile': selected_protocol,
                                   'response_paths_adapted': response_paths_adapted,
                                   'case_variant': bool(override)}
        chosen.append(current)
    return chosen, excluded


def order_runtime_cases(test_cases, metadata=None):
    """Sort only the 4.40 execution chains and their actual producers."""
    metadata = metadata or catalog()
    available = {item['case_data'][CASE_ID]: item for item in test_cases}
    managed = set()

    def include(cid):
        if cid in managed:
            return
        if cid not in available:
            raise ValueError(f'4.40执行链缺少或禁用了前置用例{cid}；不会自动启用或越版本执行')
        managed.add(cid)
        for dep in metadata['cases'][cid].get('runtime_depends', []):
            include(dep)
    for cid in available:
        definition = metadata['cases'][cid]
        active = not definition.get('runtime_from') or rank(available[cid]['version_info']['version_family']) >= rank(definition['runtime_from'])
        if active and (cid.startswith(NATIVE_440) or definition.get('runtime_kind')):
            include(cid)
    ordered, visiting, done = [], set(), set()

    def visit(cid):
        if cid in done:
            return
        if cid in visiting:
            raise ValueError(f'版本执行依赖循环: {cid}')
        visiting.add(cid)
        if cid in managed:
            for dependency in metadata['cases'][cid].get('runtime_depends', []):
                visit(dependency)
        visiting.remove(cid)
        done.add(cid)
        item = available[cid]
        if cid in managed:
            item['version_runtime'] = True
            item['version_info']['runtime_depends'] = metadata['cases'][cid].get('runtime_depends', [])
        ordered.append(item)
    for cid in available:
        visit(cid)
    from common.config_util import config_util
    from common.online_sequence import order_once, rejoin_enabled
    return ordered if rejoin_enabled(config_util) else order_once(ordered)


def selection_summary(chosen, excluded):
    gated=sum('默认关闭' in e.get('reason','') for e in excluded)
    high=sum(e.get('reason')=='功能/字段尚未支持' for e in excluded)
    return {'selected': len(chosen), 'excluded_by_version': high,
            'excluded_by_gate':gated,'excluded_retired_or_inapplicable':len(excluded)-gated-high,
            'selected_by_min_version': dict(Counter(item['version_info']['min_version'] for item in chosen)),
            'adapted_single_stream': sum(bool(item['version_info']['adaptation']) for item in chosen)}
