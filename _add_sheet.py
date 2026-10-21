import pandas as pd
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

src = r"D:\航大\！质控现场检查回复\2-1 中天航科\采购统计表-0821（简约版-细化2级分类）(补充净额法+供应商分类).xlsx"
out = r"D:\航大\！质控现场检查回复\2-1 中天航科\采购统计表-供应商明细提取（中天航科·斯维特·行至科技）.xlsx"

df = pd.read_excel(src, sheet_name="采购统计表", header=0)
sups = ["中天航科（天津）电子科技有限公司", "斯维特（天津）航空科技有限公司", "天津行至科技有限公司"]
years = ["2024年", "2025年", "2026年1-3月"]
amt_ex = "采购金额\n（本位币不含税）"
amt_in = "采购金额\n（本位币含税）"

label_map = {
    "原材料": "原材料",
    "贸易货物": "贸易航材",
    "固定资产/无形资产/工具设备": "固定资产工具设备",
    "外委费用": "外委费用",
    "其他": "其他",
    "委外研发": "委外研发",
    "其他-代理服务": "其他-代理服务",
}

# 构建权威汇总长表
rows = []
for sup in sups:
    s = df[df["名称"] == sup]
    for y in years:
        sy = s[s["年份"] == y]
        # 按采购1级分类
        for cat1, lab in label_map.items():
            c = sy[sy["采购1级分类"] == cat1]
            if c.empty:
                continue
            rows.append([sup, y, lab, round(c[amt_ex].sum() / 10000, 2),
                         round(c[amt_in].sum() / 10000, 2), len(c)])
        rows.append([sup, y, "小计", round(sy[amt_ex].sum() / 10000, 2),
                     round(sy[amt_in].sum() / 10000, 2), len(sy)])
    rows.append([sup, "合计", "", round(s[amt_ex].sum() / 10000, 2),
                 round(s[amt_in].sum() / 10000, 2), len(s)])

sumtab = pd.DataFrame(rows, columns=["供应商", "年份", "采购1级分类", "不含税金额(万元)", "含税金额(万元)", "记录数"])

# 加载现有 Excel，新增 sheet
wb = openpyxl.load_workbook(out)
if "源表权威汇总" in wb.sheetnames:
    del wb["源表权威汇总"]
if "数据核对说明" in wb.sheetnames:
    del wb["数据核对说明"]

note = wb.create_sheet("数据核对说明")
hdr_font = Font(name="Arial", bold=True, size=11, color="1F4E78")
body_font = Font(name="Arial", size=10)
lines = [
    "数据核对说明（以源文件《采购统计表-0821》主表为准）",
    "",
    "1. 本工作簿『采购明细』『汇总』以及各供应商分表，均直接取自源文件『采购统计表』主表，",
    "   未改动任何金额，为源表全量明细（共 2465 行）。",
    "2. 本工作簿『源表权威汇总』为源表主表按『供应商×年份×采购1级分类』的权威统计，",
    "   口径：采购金额（本位币不含税/含税），单位万元。请以此表与《质控现场检查回复》汇总表逐项核对。",
    "3. 说明：AI 模型无法读取图片，故图片中的具体数字需由您自行与『源表权威汇总』比对；",
    "   若以源表主表为准，则一切以本工作簿数据为准，图片差异请在质控回复中标注核实。",
    "4. 分类映射：源表『贸易货物』=图片『贸易航材』；『固定资产/无形资产/工具设备』=『固定资产工具设备』；",
    "   『外委费用』『原材料』『其他』口径一致。",
]
for i, t in enumerate(lines, 1):
    c = note.cell(i, 1, t)
    c.font = hdr_font if i == 1 else body_font
note.column_dimensions["A"].width = 100

sh = wb.create_sheet("源表权威汇总")
sh.append(list(sumtab.columns))
for _, r in sumtab.iterrows():
    sh.append(list(r.values))
fill = PatternFill("solid", fgColor="1F4E78")
hf = Font(name="Arial", bold=True, color="FFFFFF", size=10)
bf = Font(name="Arial", size=10)
thin = Side(style="thin", color="BFBFBF")
border = Border(left=thin, right=thin, top=thin, bottom=thin)
for c in range(1, sh.max_column + 1):
    cell = sh.cell(1, c)
    cell.font = hf; cell.fill = fill
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    cell.border = border
for r in range(2, sh.max_row + 1):
    for c in range(1, sh.max_column + 1):
        cell = sh.cell(r, c)
        cell.font = bf; cell.border = border
        if c in (4, 5):
            cell.number_format = "#,##0.00"
sh.freeze_panes = "A2"
sh.column_dimensions["A"].width = 32
sh.column_dimensions["B"].width = 14
sh.column_dimensions["C"].width = 18
sh.column_dimensions["D"].width = 16
sh.column_dimensions["E"].width = 16
sh.column_dimensions["F"].width = 10

# 把说明 sheet 放到最前
wb.move_sheet("数据核对说明", -(wb.sheetnames.index("数据核对说明")))
wb.save(out)
print("已更新:", out)
print("工作表:", wb.sheetnames)
print("\n源表权威汇总预览(万元):")
print(sumtab.to_string(index=False))
