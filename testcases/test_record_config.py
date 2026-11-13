import copy
import pytest

from common import request_util as module
from common.request_util import RequestUtil
from common.excel_reader import ExcelReader, CASE_ID, REQ_DATA, RESP_ASSERT


@pytest.mark.parametrize('raw', ['0', '-1', '', 'abc', '12.5'])
def test_record_room_rejects_invalid_config(monkeypatch, raw):
    monkeypatch.setattr(module.config_util, 'items', lambda name: {'room_id': raw} if name == 'record' else {})
    with pytest.raises(ValueError, match=r'\[record\] room_id'):
        RequestUtil()


def test_record_room_changes_both_request_and_assertion_without_affecting_control(monkeypatch):
    monkeypatch.setattr(module.config_util, 'items', lambda name:
                        {'room_id': '10235'} if name == 'record' else
                        {'room_id': '10001'} if name == 'control' else {})
    client = RequestUtil()
    assert client.extract_dict['record_room_id'] == 10235
    assert client.extract_dict['control_room_id'] == '10001'
    reader = ExcelReader('data/test_data_v2.xlsx')
    try:
        cases = {case[CASE_ID]: case for sheet in reader.workbook.sheetnames for case in reader.get_sheet_data(sheet)}
    finally:
        reader.close()
    for cid in ('R01_001', 'R01_006', 'R02_001'):
        original = copy.deepcopy(cases[cid])
        assert original[REQ_DATA]['roomId'] == '${record_room_id}'
        actual = client.replace_data(original[REQ_DATA])
        assert str(actual['roomId']) == '10235'
        assert original == cases[cid]
        if cid != 'R01_006':
            expected = client.replace_data(original[RESP_ASSERT]['$.data.data[0].roomId'])
            assert str(expected) == '10235'
    assert cases['R04_012'][REQ_DATA]['roomId'] == '${record_summary_room_id_type1}'
    assert cases['R04_016'][REQ_DATA].get('roomId') is None
    assert cases['R04_017'][REQ_DATA]['roomId'] == ''
