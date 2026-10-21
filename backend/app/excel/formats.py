"""Excel 格式规范(专业投行/PE 风格)。

色彩约定(见 TECHNICAL_DESIGN §7.4):
    蓝色  = Hardcoded Input(可人工修改的输入假设)
    黑色  = Formula(公式计算结果)
    绿色  = External Link / External Data(外部数据)
    灰色  = Historical Data(历史数据)
"""
from __future__ import annotations

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


# ---- 字体颜色 ----
COLOR_INPUT = "0000FF"        # 蓝色:Hardcoded Input
COLOR_FORMULA = "000000"      # 黑色:Formula
COLOR_EXTERNAL = "008000"     # 绿色:External Data / Link
COLOR_HISTORICAL = "808080"   # 灰色:Historical Data
COLOR_HEADER = "FFFFFF"       # 表头白字
COLOR_TITLE = "1F4E78"        # 深蓝标题
COLOR_NOTE = "C00000"         # 红色注记(审计警告)


# ---- 字号 ----
FONT_INPUT = Font(color=COLOR_INPUT, size=11)
FONT_FORMULA = Font(color=COLOR_FORMULA, size=11)
FONT_EXTERNAL = Font(color=COLOR_EXTERNAL, size=11, italic=True)
FONT_HISTORICAL = Font(color=COLOR_HISTORICAL, size=11)

FONT_TITLE = Font(color=COLOR_TITLE, size=16, bold=True)
FONT_SUBTITLE = Font(color="404040", size=11)
FONT_HEADER = Font(color=COLOR_HEADER, size=11, bold=True)
FONT_BOLD = Font(color=COLOR_FORMULA, size=11, bold=True)
FONT_NOTE = Font(color=COLOR_NOTE, size=10, italic=True)
FONT_SECTION = Font(color="1F4E78", size=12, bold=True)

# ---- 边框 ----
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

# ---- 填充 ----
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
SECTION_FILL = PatternFill("solid", fgColor="D9E2F3")
HISTORICAL_FILL = PatternFill("solid", fgColor="F2F2F2")
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")      # 浅黄提示可编辑
RESULT_FILL = PatternFill("solid", fgColor="E2EFDA")     # 浅绿关键结果

# ---- 对齐 ----
ALIGN_LEFT = Alignment(horizontal="left", vertical="center")
ALIGN_RIGHT = Alignment(horizontal="right", vertical="center")
ALIGN_CENTER = Alignment(horizontal="center", vertical="center")
ALIGN_HEADER = Alignment(horizontal="center", vertical="center", wrap_text=True)


def cell_style_for(kind: str):
    """根据数据类别返回 (Font, Fill, Alignment)。kind ∈ input/formula/external/historical/result。"""
    if kind == "input":
        return FONT_INPUT, INPUT_FILL, ALIGN_RIGHT
    if kind == "external":
        return FONT_EXTERNAL, None, ALIGN_RIGHT
    if kind == "historical":
        return FONT_HISTORICAL, HISTORICAL_FILL, ALIGN_RIGHT
    if kind == "result":
        return FONT_BOLD, RESULT_FILL, ALIGN_RIGHT
    if kind == "formula":
        return FONT_FORMULA, None, ALIGN_RIGHT
    # 默认
    return FONT_FORMULA, None, ALIGN_RIGHT


def write_cell(ws, row, col, value, kind="formula", border=True, number_format=None):
    """写入单元格并应用格式。kind ∈ input/formula/external/historical/result/header/text/section。"""
    c = ws.cell(row=row, column=col, value=value)
    if kind == "header":
        c.font = FONT_HEADER
        c.fill = HEADER_FILL
        c.alignment = ALIGN_HEADER
        if border:
            c.border = BORDER
        return c
    if kind == "title":
        c.font = FONT_TITLE
        return c
    if kind == "subtitle":
        c.font = FONT_SUBTITLE
        return c
    if kind == "section":
        c.font = FONT_SECTION
        c.fill = SECTION_FILL
        if border:
            c.border = BORDER
        return c
    if kind == "note":
        c.font = FONT_NOTE
        c.alignment = ALIGN_LEFT
        return c
    if kind == "label":
        c.font = FONT_FORMULA
        c.alignment = ALIGN_LEFT
        if border:
            c.border = BORDER
        return c
    if kind == "text":
        c.font = FONT_FORMULA
        c.alignment = ALIGN_LEFT
        return c

    font, fill, align = cell_style_for(kind)
    c.font = font
    if fill:
        c.fill = fill
    c.alignment = align
    if border:
        c.border = BORDER
    if number_format:
        c.number_format = number_format
    return c


def set_widths(ws, widths):
    """设置列宽。widths: {col_index: width}"""
    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = width


def freeze(ws, row):
    """冻结窗格。"""
    ws.freeze_panes = ws.cell(row=row, column=1)


def set_row_height(ws, row, height):
    ws.row_dimensions[row].height = height
