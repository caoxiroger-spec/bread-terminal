import pandas as pd
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

src = r"D:\航大\！质控现场检查回复\2-1 中天航科\采购统计表-0821（简约版-细化2级分类）(补充净额法+供应商分类).xlsx"
out = r"D:\航大\！质控现场检查回复\2-1 中天航科\采购统计表-供应商明细提取（中天航科·斯维特·行至科技）.xlsx"

df = pd.read_excel(src, sheet_name="采购统计表", header=0)
order = ["中天航科（天津）电子科技有限公司", "斯维特（天津）航空科技有限公司", "天津行至科技有限公司"]
sub = df[df["名称"].isin(order)].copy()
# 按供应商在 order 中的顺序 + 年份排序
sub["__o"] = sub["名称"].map({k: i for i, k in enumerate(order)})
sub = sub.sort_values(["__o", "年份"]).drop(columns="__o").reset_index(drop=True)

# 列字母定位
name_col = get_column_letter(df.columns.get_loc("名称") + 1)
year_col = get_column_letter(df.columns.get_loc("年份") + 1)
amt_ex = get_column_letter(df.columns.get_loc("采购金额\n（本位币不含税）") + 1)
amt_in = get_column_letter(df.columns.get_loc("采购金额\n（本位币含税）") + 1)
years = ["2024年", "2025年", "2026年1-3月"]

# 1) 写明细
with pd.ExcelWriter(out, engine="openpyxl") as w:
    sub.to_excel(w, sheet_name="采购明细", index=False)

wb = openpyxl.load_workbook(out)
ws = wb["采购明细"]

# 样式
thin = Side(style="thin", color="BFBFBF")
border = Border(left=thin, right=thin, top=thin, bottom=thin)
hdr_fill = PatternFill("solid", fgColor="1F4E78")
hdr_font = Font(name="Arial", bold=True, color="FFFFFF", size=10)
body_font = Font(name="Arial", size=10)
num_fmt = "#,##0.00"

# 表头
for c in range(1, ws.max_column + 1):
    cell = ws.cell(1, c)
    cell.font = hdr_font
    cell.fill = hdr_fill
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    cell.border = border
# 表体字体 + 边框
for r in range(2, ws.max_row + 1):
    for c in range(1, ws.max_column + 1):
        cell = ws.cell(r, c)
        cell.font = body_font
        cell.border = border
        if get_column_letter(c) in (amt_ex, amt_in):
            cell.number_format = num_fmt
# 冻结首行
ws.freeze_panes = "A2"
ws.auto_filter.ref = ws.dimensions
# 列宽
for c in range(1, ws.max_column + 1):
    L = get_column_letter(c)
    if L == name_col:
        ws.column_dimensions[L].width = 30
    elif L in (amt_ex, amt_in):
        ws.column_dimensions[L].width = 18
    else:
        ws.column_dimensions[L].width = 12

# 2) 汇总 sheet（公式）
sm = wb.create_sheet("汇总")
title_font = Font(name="Arial", bold=True, size=12, color="1F4E78")
sm["A1"] = "四家供应商采购金额汇总（按供应商 × 年份，公式引用采购明细）"
sm["A1"].font = title_font
sm.merge_cells("A1:F1")

def write_block(start_row, title, amt_letter):
    sm.cell(start_row, 1, title).font = Font(name="Arial", bold=True, size=11, color="1F4E78")
    sm.cell(start_row + 1, 1, "供应商").font = hdr_font
    sm.cell(start_row + 1, 1).fill = hdr_fill
    for j, y in enumerate(years):
        cell = sm.cell(start_row + 1, 2 + j, y)
        cell.font = hdr_font; cell.fill = hdr_fill
        cell.alignment = Alignment(horizontal="center")
    tot = sm.cell(start_row + 1, 2 + len(years), "合计")
    tot.font = hdr_font; tot.fill = hdr_fill
    for i, sup in enumerate(order):
        r = start_row + 2 + i
        sm.cell(r, 1, sup).font = body_font
        for j, y in enumerate(years):
            f = f'=SUMIFS(采购明细!{amt_letter}2:{amt_letter}{ws.max_row},采购明细!{name_col}2:{name_col}{ws.max_row},$A{r},采购明细!{year_col}2:{year_col}{ws.max_row},B${start_row+1})'
            cell = sm.cell(r, 2 + j, f)
            cell.number_format = num_fmt; cell.font = body_font
        ct = sm.cell(r, 2 + len(years), f'=SUM(B{r}:D{r})')
        ct.number_format = num_fmt; ct.font = Font(name="Arial", bold=True, size=10)
    # 年份合计行
    r = start_row + 2 + len(order)
    sm.cell(r, 1, "合计").font = Font(name="Arial", bold=True, size=10)
    for j in range(len(years)):
        L = get_column_letter(2 + j)
        cell = sm.cell(r, 2 + j, f'=SUM({L}{start_row+2}:{L}{start_row+1+len(order)})')
        cell.number_format = num_fmt; cell.font = Font(name="Arial", bold=True, size=10)
    cL = get_column_letter(2 + len(years))
    cell = sm.cell(r, 2 + len(years), f'=SUM({cL}{start_row+2}:{cL}{start_row+1+len(order)})')
    cell.number_format = num_fmt; cell.font = Font(name="Arial", bold=True, size=10)
    # 边框
    for rr in range(start_row + 1, r + 1):
        for cc in range(1, 2 + len(years) + 1):
            sm.cell(rr, cc).border = border

write_block(3, "一、采购金额（本位币不含税）", amt_ex)
write_block(3 + 2 + len(order) + 2, "二、采购金额（本位币含税）", amt_in)
for c in range(1, 7):
    sm.column_dimensions[get_column_letter(c)].width = 22

# 3) 各供应商明细分表
for sup in order:
    sdf = sub[sub["名称"] == sup]
    sname = sup[:min(20, len(sup))]
    sh = wb.create_sheet(sname)
    sh.append(list(sub.columns))
    for _, row in sdf.iterrows():
        sh.append(list(row.values))
    for c in range(1, sh.max_column + 1):
        cell = sh.cell(1, c)
        cell.font = hdr_font; cell.fill = hdr_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    for r in range(2, sh.max_row + 1):
        for c in range(1, sh.max_column + 1):
            cell = sh.cell(r, c)
            cell.font = body_font; cell.border = border
            if get_column_letter(c) in (amt_ex, amt_in):
                cell.number_format = num_fmt
    sh.freeze_panes = "A2"
    sh.auto_filter.ref = sh.dimensions
    if name_col:
        sh.column_dimensions[name_col].width = 30
    for c in range(1, sh.max_column + 1):
        L = get_column_letter(c)
        if L not in (name_col,):
            sh.column_dimensions[L].width = 12
    for L in (amt_ex, amt_in):
        sh.column_dimensions[L].width = 18

wb.save(out)
print("已生成:", out)
print("明细行数:", len(sub))
print(sub["名称"].value_counts().to_dict())
