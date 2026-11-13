"""Reformat legacy request attachments only; never rerun business requests."""
import argparse
import json
from pathlib import Path


def attachments(node):
    yield from node.get('attachments', [])
    for step in node.get('steps', []):
        yield from attachments(step)
    for group in ('befores', 'afters'):
        for step in node.get(group, []):
            yield from attachments(step)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results_dir', type=Path)
    args = parser.parse_args()
    root = args.results_dir.resolve()
    visited, changed = set(), 0
    for metadata in list(root.glob('*-result.json')) + list(root.glob('*-container.json')):
        document = json.loads(metadata.read_text(encoding='utf-8'))
        for attachment in attachments(document):
            if attachment['name'] != 'actual_request':
                continue
            target = (root / attachment['source']).resolve()
            if target.parent != root or target in visited:
                continue
            visited.add(target)
            record = json.loads(target.read_text(encoding='utf-8'))
            if 'body_present' in record:
                continue
            body = record.get('body')
            if body is not None and not isinstance(body, str):
                continue
            if isinstance(body, str):
                try:
                    parsed = json.loads(body)
                except ValueError:
                    continue
            else:
                parsed = None
            record['body'] = parsed
            record['body_present'] = body is not None
            target.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
            changed += 1
    print(f'Reformatted {changed} request attachments; results and responses unchanged.')


if __name__ == '__main__':
    main()
