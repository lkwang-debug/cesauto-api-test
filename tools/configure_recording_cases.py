"""Emit targeted R01/R02 recording-room workbook patches; never write XLSX."""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.excel_reader import ExcelReader, CASE_ID, REQ_DATA, RESP_ASSERT


def build_patches():
    reader = ExcelReader(str(ROOT / 'data/test_data_v2.xlsx'))
    try:
        cases = {row[CASE_ID]: (sheet, row) for sheet in reader.workbook.sheetnames
                 for row in reader.get_sheet_data(sheet)}
    finally:
        reader.close()
    patches = []
    for cid in ('R01_001', 'R01_006', 'R02_001'):
        sheet, row = cases[cid]
        request = copy.deepcopy(row[REQ_DATA])
        request['roomId'] = '${record_room_id}'
        patches.append({'case_id': cid, 'sheet': sheet, 'column': 'F',
                        'before': row[REQ_DATA], 'after': request})
        if cid != 'R01_006':
            rules = copy.deepcopy(row[RESP_ASSERT])
            rules['$.data.data[0].roomId'] = '${record_room_id}'
            patches.append({'case_id': cid, 'sheet': sheet, 'column': 'H',
                            'before': row[RESP_ASSERT], 'after': rules})
    return {'patches': patches, 'append_sheet': '录制管理', 'rows': []}


if __name__ == '__main__':
    output = ROOT / '.codex-temp/recording-room-patches.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(build_patches(), ensure_ascii=False, indent=2), encoding='utf-8')
    print(output)
