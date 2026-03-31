import json
import jsonpath as jp
import openpyxl

wb = openpyxl.load_workbook("data/test_data_v2.xlsx")
ws = wb["用户管理"]
failing = ["U01_002","U03_006","U03_007","U04_002","U04_003","U06_009","U07_001","U07_003","U07_006","U07_007","U07_010","U07_011","U07_014","U08_010","U08_011","U08_017"]
for row in ws.iter_rows(min_row=2, values_only=True):
    cid = str(row[0] or "").strip()
    if cid in failing:
        title = str(row[1] or "").strip()
        extract_col = str(row[6] or "")[:120]
        assert_col = str(row[7] or "")[:200]
        print(f"--- {cid}: {title}")
        print(f"  extract: {extract_col}")
        print(f"  assert: {assert_col}")
        print()
wb.close()
