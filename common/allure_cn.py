"""Chinese presentation of CES Allure results without changing raw evidence."""
import ast
import copy
import json
import re
import shutil
import uuid
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit


def normalize_behavior_features(folder):
    """Remove the legacy catch-all feature in a report copy, keeping modules.

    Allure counts each feature membership in Behaviors. Historical Excel
    results carry both their module and CES API Test, doubling that view.
    Keep all other labels and all execution evidence intact.
    """
    changed = 0
    for file in Path(folder).glob('*-result.json'):
        result = json.loads(file.read_text(encoding='utf-8'))
        labels = result.get('labels', [])
        if not any(label.get('name') == 'feature' and label.get('value') != 'CES API Test'
                   for label in labels):
            continue
        normalized = [label for label in labels
                      if not (label.get('name') == 'feature' and label.get('value') == 'CES API Test')]
        if normalized != labels:
            result['labels'] = normalized
            file.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
            changed += 1
    return changed


def attachment(folder, name, value, kind='json'):
    source = f'{uuid.uuid4()}-attachment.{kind}'
    text = json.dumps(value, ensure_ascii=False, indent=2) if kind == 'json' else str(value)
    (folder / source).write_text(text, encoding='utf-8')
    return {'name': name, 'source': source, 'type': 'application/json' if kind == 'json' else 'text/plain'}


def read_attachment(folder, item):
    target = (folder / item['source']).resolve()
    if target.parent != folder.resolve():
        raise ValueError('attachment outside result folder')
    return target.read_text(encoding='utf-8')


def stage(name, children=None, attachments=None):
    children = children or []
    statuses = [c.get('status', 'passed') for c in children]
    status = next((s for s in ('failed', 'broken', 'skipped') if s in statuses), 'passed')
    node = {'name': name, 'status': status, 'steps': children, 'attachments': attachments or []}
    starts = [c['start'] for c in children if 'start' in c]
    stops = [c['stop'] for c in children if 'stop' in c]
    if starts:node['start'] = min(starts)
    if stops:node['stop'] = max(stops)
    return node


def translate(name):
    if name.startswith('business verification: '):
        return '结果验证：' + name.split(': ', 1)[1]
    if name.startswith('业务反查：'):
        return '结果验证：' + name.split('：', 1)[1]
    if name == 'always restore root and verify relationships':
        return '恢复根组织并核对关系'
    return {'response assertions': '响应断言', 'request_util': '请求会话初始化',
            'assert_util': '断言工具初始化', 'ces440_runtime': '4.40.0执行环境',
            'callback_server': '回调服务', 'client_event_server': '客户端事件服务',
            'reset_case_runtime': '用例变量清理', 'test_case': '用例数据准备',
            '_session_faker': '测试数据初始化'}.get(name, name)


def assertion_rows(node):
    rows = []
    if node.get('name', '').startswith('$'):
        label = node['name']
        # Full original rule and status are preserved here, not in the tree label.
        rows.append({'断言': label, '结果': node.get('status', 'unknown'),
                     '失败原因': node.get('statusDetails', {}).get('message', '')})
    for child in node.get('steps', []):
        rows.extend(assertion_rows(child))
    return rows


def compact_assertion(node, folder):
    result = copy.deepcopy(node)
    rows = assertion_rows(node)
    field = node['name'].split(':', 1)[0]
    label = node['name'].split(':', 1)[-1].strip()
    try:
        rule = ast.literal_eval(label)
    except (ValueError, SyntaxError):
        rule = label
    if isinstance(rule, dict):
        short = {'all': '逐条校验记录', 'includes': '包含目标记录', 'excludes': '不包含目标记录',
                 'set_equals': '完整集合一致', 'record_fields': '录制字段及业务关系', 'type': '字段类型',
                 'key_set_equals': '关键字段无序精确一致', 'time_range': '时间范围',
                 'gt': '数值范围', 'equals': '值一致'}.get(rule.get('op'), '规则校验')
        if rule.get('op') == 'type':
            short += '为' + {'array': '数组', 'object': '对象', 'integer': '整数', 'string': '字符串', 'boolean': '布尔值'}.get(rule.get('value'), str(rule.get('value')))
        elif rule.get('op') == 'gt':
            short = '大于 ' + str(rule.get('value'))
    else:
        short = label if len(label) <= 65 else '值校验'
        if short.startswith('contains:'):
            short = '包含 ' + short[len('contains:'):]
        elif short == 'not_null':
            short = '非空'
    result['name'] = f'{field}：{short}'
    result['steps'] = []
    result['attachments'] = list(node.get('attachments', []))
    result['attachments'].append(attachment(folder, '断言明细', rows))
    nested = []
    def preserve(items):
        for child in items:
            nested.extend(child.get('attachments', []))
            preserve(child.get('steps', []))
    preserve(node.get('steps', []))
    result['attachments'].extend(nested)
    return result


def convert_attachments(items, folder):
    calls, extras, active = [], [], None
    for item in items:
        if item['name'] == 'actual_request':
            value = json.loads(read_attachment(folder, item))
            url = value['url']
            path = urlsplit(url)
            method = value['method']
            shown = [attachment(folder, '请求路径', {'请求方法': method, '请求路径': url}),
                     attachment(folder, '请求头', value.get('headers', {}))]
            if path.query:
                shown.append(attachment(folder, '查询参数', [{'名称': k, '值': v} for k, v in parse_qsl(path.query, keep_blank_values=True)]))
            body = value.get('body')
            present = value.get('body_present', body is not None)
            if 'body_present' not in value and isinstance(body, str):
                try:body = json.loads(body)
                except ValueError:pass
            if present:shown.append(attachment(folder, '请求体', body))
            active = stage(f'请求路径：{method} {path.path}', attachments=shown)
            calls.append(active)
        elif item['name'] == 'response':
            raw = read_attachment(folder, item)
            match = re.match(r'status:\s*(\d+)\s*body:\s*([\s\S]*)', raw)
            if match:
                try:
                    value = json.loads(match[2])
                    shown = attachment(folder, f'响应（HTTP {match[1]}）', value)
                except ValueError:
                    shown = attachment(folder, f'响应（HTTP {match[1]}）', match[2], 'txt')
            else:
                shown = {**item, 'name': '响应'}
            (active['attachments'] if active is not None else extras).append(shown)
            active = None
        else:
            extras.append({**item, 'name': {'log': '日志', 'stdout': '标准输出', 'stderr': '错误输出',
                                           'assertion_failure': '断言失败详情', 'extract': '提取值'}.get(item['name'], item['name'])})
    return calls, extras


def format_node(node, folder, root=False):
    if node.get('name', '').startswith('$'):
        return compact_assertion(node, folder)
    result = copy.deepcopy(node)
    result['name'] = translate(node.get('name', ''))
    calls, extras = convert_attachments(node.get('attachments', []), folder)
    children = [format_node(child, folder) for child in node.get('steps', [])]
    groups, pending = [], []
    def flush():
        if pending:
            groups.append(stage(f'断言（{len(pending)}项）', list(pending)))
            pending.clear()
    for child in children:
        if child.get('name', '').startswith('$'):
            pending.append(child)
        else:
            flush()
            groups.append(child)
    flush()
    if result['name'].startswith('请求路径：') and len(calls) == 1:
        # New runtime already groups every send in its own timed step.
        result['name'] = calls[0]['name']
        result['attachments'] = calls[0]['attachments'] + extras
        result['steps'] = groups
        return result
    if root:
        front = []
        if calls:
            # Old attachments have no timestamps: preserve their source order,
            # but do not invent a before/main classification for ambiguous calls.
            title = '主接口请求' if len(calls) == 1 else '请求与响应（含前置查询，按原记录顺序）'
            front.append(stage(title, calls))
        ordered, checks = [], []
        for group in groups:
            if group['name'].startswith('结果验证：'):
                checks.append(group)
            else:
                if checks:
                    ordered.append(stage('结果验证', checks))
                    checks = []
                ordered.append(group)
        if checks:
            ordered.append(stage('结果验证', checks))
        result['steps'] = front + ordered
        if extras:
            result['steps'].append(stage('日志与补充信息', attachments=extras))
        result['attachments'] = []
    else:
        result['steps'] = calls + groups
        result['attachments'] = extras
    return result


def build_presentation(source, destination):
    """Copy the evidence, then change only display labels/structure in the copy."""
    source, destination = Path(source), Path(destination)
    shutil.copytree(source, destination, dirs_exist_ok=True)
    files = sorted(destination.glob('*-result.json'), key=lambda f: (json.loads(f.read_text(encoding='utf-8')).get('start', 0), f.name))
    registry = {}
    manifest_path = Path(__file__).resolve().parents[1] / 'data/ces440_manifest.json'
    specs = json.loads(manifest_path.read_text(encoding='utf-8'))['cases'] if manifest_path.exists() else {}
    producers = {}
    for position, file in enumerate(files, 1):
        doc = json.loads(file.read_text(encoding='utf-8'))
        param = next((p for p in doc.get('parameters', []) if p['name'] == 'test_case'), None)
        if not param:continue
        try:case = ast.literal_eval(param['value'])['case_data']
        except (ValueError, SyntaxError, KeyError):continue
        cid = str(case['用例ID'])
        registry[cid] = {'序号': f'{position:03d}', '名称': doc['name'], '结果': doc.get('status'), '开始时间戳': doc.get('start')}
        spec = specs.get(cid, {})
        for variable in {**case.get('提取规则', {}), **spec.get('extract', {}), **spec.get('extra_extract', {}), **spec.get('seed', {})}:
            producers.setdefault(variable, []).append(cid)
    for position, file in enumerate(files, 1):
        original = json.loads(file.read_text(encoding='utf-8'))
        params = original.get('parameters', [])
        param = next((p for p in params if p['name'] == 'test_case'), None)
        result = format_node(original, destination, root=True)
        if param:
            try:
                parsed = ast.literal_eval(param['value'])
                case = parsed['case_data']
                result['parameters'] = [{'name': '用例编号', 'value': str(case['用例ID'])},
                                        {'name': '模块', 'value': parsed['sheet_name']},
                                        {'name': '主接口', 'value': case['请求方法'] + ' ' + case['接口路径']}]
                version_info = parsed.get('version_info')
                if version_info:
                    result['parameters'].extend([
                        {'name': '执行版本', 'value': version_info['execution_version']},
                        {'name': '功能最低版本', 'value': version_info['min_version']},
                    ])
                result['steps'].append(stage('用例原始配置', attachments=[attachment(destination, '原始配置（非实际请求）', parsed)]))
                cid = str(case['用例ID'])
                if cid in registry:
                    number = registry[cid]['序号']
                    result['name'] = f'[{number}] ' + original['name']
                    result['parameters'].insert(0, {'name': '执行顺序', 'value': f'{number} / {len(files)}'})
                    labels = result.get('labels', [])
                    result['labels'] = [l for l in labels if l['name'] not in ('parentSuite', 'suite', 'subSuite', 'story')]
                    result['labels'].extend([{'name': 'parentSuite', 'value': '按实际执行顺序'},
                                             {'name': 'suite', 'value': '执行用例'},
                                             {'name': 'story', 'value': f'[{number}] ' + case.get('用例标题', original['name'])}])
                    spec = specs.get(cid, {})
                    dependencies = [{'用例': dep, **registry.get(dep, {'说明': '本轮没有执行记录'})} for dep in spec.get('depends', [])]
                    variables = sorted(set(re.findall(r'\$\{([^{}]+)\}', json.dumps({'请求': spec.get('request', case.get('请求数据')), '路径': case['接口路径']}, ensure_ascii=False))))
                    mapping = []
                    for variable in variables:
                        candidates = [p for p in producers.get(variable, []) if int(registry[p]['序号']) <= position]
                        mapping.append({'变量': '${' + variable + '}', '声明来源': [f"[{registry[p]['序号']}] {p} {registry[p]['名称']}" for p in candidates] or ['配置或运行时变量'],
                                        '说明': '来源依据当前执行清单；实际传值见请求体/查询参数，声明不代表提取成功'})
                    detail = {'当前用例': cid, '执行序号': number, '前置依赖': dependencies, '请求变量关联': mapping}
                    name = '执行顺序与参数关联'
                    if dependencies:
                        name += '（前置：' + '、'.join('[' + str(d.get('序号', '?')) + '] ' + d['用例'] for d in dependencies) + '）'
                    result['steps'].insert(0, stage(name, attachments=[attachment(destination, '关联明细', detail)]))
            except (ValueError, SyntaxError, KeyError):
                pass
        file.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
    for file in destination.glob('*-container.json'):
        result = json.loads(file.read_text(encoding='utf-8'))
        for group in ('befores', 'afters'):
            fixtures = []
            for fixture in result.get(group, []):
                if fixture.get('status') == 'passed' and not fixture.get('steps') and not fixture.get('attachments'):
                    continue
                fixtures.append(format_node(fixture, destination))
            result[group] = fixtures
        file.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
