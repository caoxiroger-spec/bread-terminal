import pandas as pd
import openpyxl

out = r"D:\航大\！质控现场检查回复\2-1 中天航科\采购统计表-供应商明细提取（中天航科·斯维特·行至科技）.xlsx"
wb = openpyxl.load_workbook(out)
sm = wb["汇总"]
print("含税块公式样例(行12-14):")
for r in range(12, 15):
    print(f"  ({r},2): {sm.cell(r,2).value}")

df = pd.read_excel(out, sheet_name="采购明细", header=0)
order = ["中天航科（天津）电子科技有限公司", "斯维特（天津）航空科技有限公司", "天津行至科技有限公司"]
print("\n三家供应商 总合计:")
for sup in order:
    s = df[df["名称"] == sup]
    ex = s["采购金额\n（本位币不含税）"].sum()
    inc = s["采购金额\n（本位币含税）"].sum()
    print(f"  {sup}\n    不含税合计: {ex:,.2f}\n    含税合计:   {inc:,.2f}")
