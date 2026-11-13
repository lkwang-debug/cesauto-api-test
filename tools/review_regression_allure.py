"""Freeze user-selected assertions from recorded Allure evidence.

Emits a workbook edit payload and an evidence review; never calls the live API
or writes XLSX. Apply the payload with the Artifact Tool workbook editor.
"""
import argparse
import ast
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ('S20_013', 'S20_010', 'S20_011', 'S20_024', 'S20_023',
           'S20_026', 'S27_015', 'S26_013', 'S24_018')
ADDITIONAL_TARGETS = ('dept_042', 'U08_012', 'U08_013', 'U08_014', 'U08_015', 'R05_017')
WEB_CONTROL_URL_PATTERN = (
    r'^https?://(?:\[[0-9A-Fa-f:]+\]|[A-Za-z0-9.-]+)(?::[0-9]+)?/'
    r'(?:webControl/?)?\?aa=[A-Za-z0-9+/]+={0,2}$'
)


def nodes(node):
    yield node
    for child in node.get('steps', []):
        yield from nodes(child)


def load_cases(folder):
    cases = {}
    for file in folder.glob('*-result.json'):
        result = json.loads(file.read_text(encoding='utf-8'))
        parameter = next((p for p in result.get('parameters', []) if p['name'] == 'test_case'), None)
        if not parameter:
            continue
        parsed = ast.literal_eval(parameter['value'])
        case = parsed['case_data']
        item = {'result': result, 'case': case, 'sheet': parsed['sheet_name'], 'file': file.name}
        responses = []
        for node in nodes(result):
            for attachment in node.get('attachments', []):
                if attachment['name'] != 'response':
                    continue
                source = folder / attachment['source']
                raw = source.read_text(encoding='utf-8')
                match = re.fullmatch(r'status:\s*(\d+)\s*body:\s*([\s\S]*)', raw)
                if match:
                    try:
                        responses.append({'http_status': int(match[1]), 'body': json.loads(match[2]),
                                          'source': source.name,
                                          'sha256': hashlib.sha256(source.read_bytes()).hexdigest()})
                    except ValueError:
                        pass
        item['responses'] = responses
        case_id = case['用例ID']
        if case_id not in cases or result.get('start', 0) > cases[case_id]['result'].get('start', 0):
            cases[case_id] = item
    return cases


def sanitize(value):
    if isinstance(value, dict):
        return {key: '[redacted]' if key.lower() in ('password', 'authorization', 'token', 'secret')
                else sanitize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, str):
        return re.sub(r'([?&]aa=)[^\s\"]+', r'\1[redacted]', value)
    return value


def proposed_assertions(case_id, body):
    if not all(key in body for key in ('code', 'msg', 'data')):
        raise ValueError(f'{case_id}: response has no complete code/msg/data')
    if case_id == 'S24_018':
        url = urlsplit(body['data'])
        if (body['code'] != '0' or body['msg'] != 'SUCCESS' or
                url.scheme not in ('http', 'https') or not url.hostname or
                url.path not in ('/', '/webControl', '/webControl/') or not url.query.startswith('aa=')):
            raise ValueError('S24_018 evidence is not a supported web-control URL shape')
        pattern = WEB_CONTROL_URL_PATTERN
        if not re.fullmatch(pattern, body['data']):
            raise ValueError('S24_018 aa value does not match the recorded base64 URL shape')
        return {'$.code': '0', '$.msg': 'SUCCESS', '$.data': 'regex:' + pattern}
    expected_code = ('1013' if case_id == 'dept_042' else
                     '1027' if case_id.startswith('U08_') else
                     '4021' if case_id == 'S27_015' else '9003')
    if body['code'] != expected_code:
        raise ValueError(f'{case_id}: unexpected source code {body["code"]}')
    return {f'$.{key}': body[key] for key in ('code', 'msg', 'data')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', default='reports/regression-allure-results')
    parser.add_argument('--output', default='reports/regression-review-20261010')
    parser.add_argument('--case-ids', nargs='+', choices=TARGETS + ADDITIONAL_TARGETS, default=TARGETS)
    args = parser.parse_args()
    folder = ROOT / args.results
    output = ROOT / args.output
    output.mkdir(parents=True, exist_ok=True)
    cases = load_cases(folder)
    from common.excel_reader import ExcelReader
    reader = ExcelReader(str(ROOT / 'data/test_data_v2.xlsx'))
    try:
        current = {row['用例ID']: (sheet, row) for sheet in reader.workbook.sheetnames
                   for row in reader.get_sheet_data(sheet)}
    finally:
        reader.close()
    patches = []
    targets = tuple(args.case_ids)
    if len(set(targets)) != len(targets):
        raise ValueError('duplicate requested case IDs')
    for cid in targets:
        item = cases[cid]
        if len(item['responses']) != 1:
            raise ValueError(f'{cid}: main response is ambiguous ({len(item["responses"])})')
        response = item['responses'][0]
        sheet, row = current[cid]
        if row['请求数据'] != item['case']['请求数据'] or row['接口路径'] != item['case']['接口路径']:
            raise ValueError(f'{cid}: workbook request differs from source run')
        patches.append({'case_id': cid, 'sheet': sheet, 'title': row['用例标题'],
                        'before': row['响应断言'], 'after': proposed_assertions(cid, response['body']),
                        'evidence': {**{key: response[key] for key in ('http_status', 'source', 'sha256')},
                                     'result': item['file'], 'start_ms': item['result']['start']}})
    payload = {'source_results': str(folder.relative_to(ROOT)), 'patches': patches}
    (output / 'assertion-patches.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    failures = []
    for cid, item in cases.items():
        if item['result']['status'] in ('failed', 'broken'):
            failures.append({'case_id': cid, 'sheet': item['sheet'], 'title': item['case']['用例标题'],
                             'status': item['result']['status'], 'selected_for_update': cid in targets,
                             'result': item['file'], 'request': sanitize(item['case']['请求数据']),
                             'responses': [sanitize(response) for response in item['responses']],
                             'failure': sanitize(item['result'].get('statusDetails', {}).get('message', ''))})
    (output / 'failure-evidence.json').write_text(json.dumps(failures, ensure_ascii=False, indent=2), encoding='utf-8')
    count = Counter(item['result']['status'] for item in cases.values())
    last = max(item['result']['stop'] for item in cases.values())
    time = datetime.fromtimestamp(last / 1000, timezone(timedelta(hours=8))).isoformat()
    print(json.dumps({'cases': len(cases), 'status': dict(count), 'last_stop_china': time,
                      'assertion_patches': len(patches), 'output': str(output)}, ensure_ascii=False))


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(ROOT))
    main()
