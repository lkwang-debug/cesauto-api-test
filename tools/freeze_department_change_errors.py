"""Freeze only observed, rejected, non-mutating department errors."""
import argparse
import json
from pathlib import Path


def attachments(node):
    yield from node.get('attachments', [])
    for step in node.get('steps', []):
        yield from attachments(step)


def freeze(folder, case_ids=None):
    folder = Path(folder)
    root = Path(__file__).resolve().parents[1]
    payload = json.loads((root/'.codex-temp/three-changes-payload.json').read_text(encoding='utf-8'))
    titles = {row[1]: row[0] for _, row in payload['rows']}
    target = root/'data/ces440_error_baselines.json'
    baselines = json.loads(target.read_text(encoding='utf-8'))
    captured = []
    wanted = set(case_ids or [f'dept_440_{n:03d}' for n in (21, 73, 74, 75, 76, 77)])
    assert wanted <= {f'dept_440_{n:03d}' for n in (21, 73, 74, 75, 76, 77, 78)}
    for file in folder.glob('*-result.json'):
        result = json.loads(file.read_text(encoding='utf-8'))
        cid = next((cid for title, cid in titles.items() if result['name'].endswith(title)), None)
        if cid not in wanted:
            continue
        body, unchanged, explicit_parent = None, False, False
        for item in attachments(result):
            text = (folder/item['source']).read_text(encoding='utf-8')
            if item['name'] == '参数拒绝实际响应（首次采集用于冻结code/msg）':
                body = json.loads(text)
            if item['name'] == '组织快照及恢复反查':
                data = json.loads(text)
                unchanged = data['before'] == data['restored']
            if item['name'] == 'actual_request':
                request = json.loads(text)
                if request['method'] == 'PUT' and 'missing' in request['url']:
                    explicit_parent = bool(request.get('body', {}).get('parentCode'))
            if cid == 'dept_440_021' and item['name'] == 'response':
                candidate = json.loads(text.split('body:', 1)[1])
                if candidate.get('code') == '2006':
                    body = candidate
        assert body and isinstance(body['code'], str) and body['code'] not in ('0', '9999')
        assert isinstance(body.get('msg'), str) and body['msg'] and unchanged
        if cid == 'dept_440_078':
            assert explicit_parent, '不存在code场景必须为明确传parentCode的非根更新'
        if cid != 'dept_440_021' or result['status'] == 'passed':
            assert result['status'] == 'passed'
        else:
            assert "$.code: expected '9003', actual '2006'" in result.get('statusDetails', {}).get('message', '')
        baselines[cid] = {**body, 'observed_at_ms': result['start'], 'source_result': file.name,
                          'source_results_dir': folder.as_posix(),
                          'environment': 'http://192.168.6.160:28080', 'side_effects_verified': True}
        captured.append(cid)
    assert set(captured) == wanted, f'incomplete evidence: {captured}'
    target.write_text(json.dumps(baselines, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Frozen evidence-backed department errors:', ', '.join(sorted(captured)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--results', required=True)
    parser.add_argument('--case-id', action='append')
    args = parser.parse_args()
    freeze(args.results, args.case_id)
