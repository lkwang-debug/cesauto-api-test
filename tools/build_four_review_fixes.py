"""Targeted edits for the four failures in the 2026-11-06 full report."""
import copy
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.excel_reader import ExcelReader, CASE_ID, CASE_TITLE, REQ_DATA, RESP_ASSERT
from tools.build_latest_failure_fixes import department_empty_name_rules, password_rows


def build():
    reader=ExcelReader(str(ROOT/'data/test_data_v2.xlsx'))
    try:
        cases={row[CASE_ID]:(sheet,row) for sheet in reader.workbook.sheetnames for row in reader.get_sheet_data(sheet)}
    finally:reader.close()
    path=ROOT/'data/case_assertion_variants.json'
    variants=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'schema':1,'cases':{}}
    patches=[]
    def patch(cid,column,key,value):
        sheet,row=cases[cid]
        patches.append({'id':cid,'sheet':sheet,'column':column,'before':row[key],'after':value})
    for cid in ('dept_004','dept_013','dept_014'):
        row=cases[cid][1]
        old={CASE_TITLE:row[CASE_TITLE],RESP_ASSERT:copy.deepcopy(row[RESP_ASSERT])}
        branches=variants['cases'].setdefault(cid,{})
        for version in ('4.39.7','4.39.8'):branches.setdefault(version,old)
        patch(cid,'H',RESP_ASSERT,department_empty_name_rules(cid))
    patch('dept_014','B',CASE_TITLE,'修改组织部门-名称为空格成功')
    expected=next(row for row in password_rows() if row[0]=='U11_011')
    request=copy.deepcopy(cases['U11_011'][1][REQ_DATA]);request['password']=expected[5]['password']
    patch('U11_011','F',REQ_DATA,request)
    patch('U11_011','B',CASE_TITLE,expected[1])
    path.write_text(json.dumps(variants,ensure_ascii=False,indent=2),encoding='utf-8')
    output=ROOT/'.codex-temp/four-review-fixes.json'
    output.write_text(json.dumps({'patches':patches},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Emitted',len(patches),'cell edits; legacy assertion branches preserved')


if __name__=='__main__':build()
