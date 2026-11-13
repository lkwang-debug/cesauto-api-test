"""Freeze successful rejection checks only, keyed by verified protocol revision."""
import argparse
import ast
import json
import re
from pathlib import Path


def normalized(value):
    if isinstance(value,dict):return {k:normalized(v) for k,v in value.items()}
    if isinstance(value,list):return [normalized(v) for v in value]
    if isinstance(value,str):
        value=re.sub(r'missing-[a-f0-9]{32}', '${cov_invalid_group}', value)
        return re.sub(r'missing[a-f0-9]{12}', '${cov_missing_user}', value)
    return value


def main():
    p=argparse.ArgumentParser();p.add_argument('results');p.add_argument('--version',required=True,choices=['4.39.7','4.39.8','4.40.0','4.40.1']);args=p.parse_args()
    root=Path(args.results);output=Path('data/api_coverage_error_baselines.json')
    baselines=json.loads(output.read_text(encoding='utf-8')) if output.exists() else {}
    current=baselines.setdefault(args.version,{})
    for file in root.glob('*-result.json'):
        result=json.loads(file.read_text(encoding='utf-8'))
        if result.get('status')!='passed':continue
        def walk(node):
            for a in node.get('attachments',[]):yield a
            for c in node.get('steps',[]):yield from walk(c)
        for a in walk(result):
            if a['name']!='参数拒绝实际响应及版本':continue
            evidence=json.loads((root/a['source']).read_text(encoding='utf-8'))
            assert evidence['protocol_version']==args.version
            response=evidence['response']
            assert str(response.get('code')) not in ('0','9999','500')
            current[evidence['case_id']]=normalized(response)
    output.write_text(json.dumps(baselines,ensure_ascii=False,indent=2),encoding='utf-8')
    print(args.version,'frozen rejection baselines:',len(current))


if __name__=='__main__':main()
