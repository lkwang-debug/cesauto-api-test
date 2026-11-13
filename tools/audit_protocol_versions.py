"""Read-only four-revision audit; never sends requests or changes Excel/config."""
import copy
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.excel_reader import ExcelReader, CASE_ID, REQ_DATA
from common.case_version import select_version_cases, catalog
from run_tests import version_plan


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    book, config = ROOT/'data/test_data_v2.xlsx', ROOT/'data/config.ini'
    before = (digest(book), digest(config))
    reader = ExcelReader(str(book))
    try:
        source = [{'sheet_name': sheet, 'case_data': case} for sheet, rows in reader.get_test_cases().items() for case in rows]
    finally:
        reader.close()
    originals = {item['case_data'][CASE_ID]: item for item in source}
    saved = copy.deepcopy(source)
    result = {'network_requests': 0, 'versions': {}, 'sources': {'workbook_sha256': before[0], 'config_sha256': before[1]}}
    latest_only = {f'U10_{n:03d}' for n in range(69,76)} | {f'dept_440_{n:03d}' for n in range(70,80)} | {f'R05_{n:03d}' for n in range(41,50)}
    fingerprints=json.loads((ROOT/'data/legacy_case_fingerprints.json').read_text(encoding='utf-8'))
    for version in ('4.39.7', '4.39.8', '4.40.0', '4.40.1'):
        chosen, excluded = select_version_cases(source, version)
        selected = {item['case_data'][CASE_ID]: item for item in chosen}
        if version != '4.40.1':
            assert not latest_only & selected.keys()
        if version in fingerprints:
            for cid,digest_value in fingerprints[version].items():
                value=json.dumps(selected[cid]['case_data'],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
                assert hashlib.sha256(value).hexdigest()==digest_value, f'old case changed: {cid}'
        close = selected['MC99_003']
        assert close['case_data'][REQ_DATA] == {'operate': 'CLOSE', 'param': {}}
        result['versions'][version] = {
            'suite_counts': {suite: len(version_plan(suite, version)[0]) for suite in ('all', 'regression', 'control')},
            'protocol_counts': dict(Counter(item['version_info'].get('protocol_profile') for item in chosen if item['version_info'].get('protocol_profile'))),
            'close_request': close['case_data'][REQ_DATA], 'close_protocol': close['version_info']['protocol_profile'],
            'old_shared_cases_unchanged': version in fingerprints,
            'new_scenarios_selected': sorted(latest_only & selected.keys()),
            'record_shared_profile': selected.get('R04_028', {}).get('version_info', {}).get('protocol_profile'),
            'retired_cases_selected': [cid for cid in ('MC09_008', 'MC09_012', 'MC09_013') if cid in selected]}
        assert not result['versions'][version]['retired_cases_selected']
    assert source == saved and before == (digest(book), digest(config))
    output = ROOT/'reports/implementation-4401-20261111/version-audit'
    output.mkdir(parents=True, exist_ok=True)
    (output/'audit.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result['versions'], ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
