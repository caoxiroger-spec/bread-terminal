"""Ratios from recalculated original statements, preserving missing values."""
def calculate_ratios(source, values):
    from app.services.workbook_workspace import role  # 延迟导入,避免与 workspace 循环引用

    statements = {sheet["name"] for sheet in source["sheets"] if sheet["name"] in ("利润表", "资产负债表", "现金流量表")}
    labels = {}
    for cell in source["cells"].values():
        if cell["sheet"] in statements and cell["column"] == 1 and not cell["formula"]:
            labels.setdefault(str(cell["raw"]).strip(), cell)
    def number(label, column):
        row = labels.get(label)
        if row is None:
            return None
        cell = next((cell for cell in source["cells"].values() if cell["sheet"] == row["sheet"] and cell["row"] == row["row"] and cell["column"] == column), None)
        value = values.get(cell["key"]) if cell else None
        return value if isinstance(value, (float, int)) else None
    def add(*args):
        return sum(args) if all(value is not None for value in args) else None
    def ratio(a, b):
        return a / b if a is not None and b is not None and b > 0 else None
    def average(label, col):
        value = add(number(label, col - 1), number(label, col)) if col > 2 else None
        return value / 2 if value is not None else None
    periods = [cell for cell in source["cells"].values() if cell["sheet"] == role(source, "income") and cell["row"] == 3 and cell["column"] >= 2]
    output = []
    for period in periods:
        col = period["column"]
        revenue, income = number("营业收入", col), number("净利润", col)
        assets, equity = number("资产总计", col), number("股东权益合计", col)
        ca, cl = number("流动资产合计", col), number("流动负债合计", col)
        inventory, cash = number("存货", col), number("货币资金", col)
        debt = add(number("短期借款", col), number("长期借款(含租赁负债)", col))
        ebit = number("营业利润", col)
        ebitda = add(ebit, number("折旧与摊销", col))
        net_debt = debt - cash if debt is not None and cash is not None else None
        cost = number("营业成本", col)
        tax_cell = next((cell for cell in source["cells"].values() if cell["sheet"] == role(source, "assumptions") and cell["column"] == 2 and cell["label"] == "有效税率"), None)
        tax = values.get(tax_cell["key"]) if tax_cell else None
        nopat = ebit * (1 - tax) if ebit is not None and isinstance(tax, (int, float)) and 0 <= tax <= 1 else None
        invested = add(equity, debt, -cash if cash is not None else None)
        previous_debt = add(number("短期借款", col - 1), number("长期借款(含租赁负债)", col - 1)) if col > 2 else None
        previous_cash = number("货币资金", col - 1) if col > 2 else None
        previous_invested = add(number("股东权益合计", col - 1), previous_debt, -previous_cash if previous_cash is not None else None)
        average_invested = (invested + previous_invested) / 2 if invested is not None and previous_invested is not None else None
        row = {
            "ROE": (ratio(income, average("股东权益合计", col)), "%", "净利润 / 平均股东权益"),
            "ROA": (ratio(income, average("资产总计", col)), "%", "净利润 / 平均资产"),
            "ROIC": (ratio(nopat, average_invested), "%", "营业利润 × (1-模型有效税率) / 平均(权益+有息债务-货币资金)"),
            "毛利率": (ratio(number("毛利润", col), revenue), "%", "毛利润 / 收入"),
            "营业利润率": (ratio(ebit, revenue), "%", "营业利润 / 收入"),
            "净利率": (ratio(income, revenue), "%", "净利润 / 收入"),
            "FCF 利润率": (ratio(number("自由现金流 (FCF)", col), revenue), "%", "自由现金流 / 收入"),
            "流动比率": (ratio(ca, cl), "x", "流动资产 / 流动负债"),
            "速动比率": (ratio(ca - inventory if ca is not None and inventory is not None else None, cl), "x", "(流动资产 - 存货) / 流动负债"),
            "现金比率": (ratio(cash, cl), "x", "货币资金 / 流动负债"),
            "资产负债率": (ratio(number("负债合计", col), assets), "%", "负债合计 / 资产"),
            "有息债务 / 权益": (ratio(debt, equity), "x", "短期借款及含租赁长期借款 / 权益"),
            "净债务 / EBITDA": (ratio(net_debt, ebitda), "x", "(有息债务 - 货币资金) / (营业利润 + 折旧摊销)"),
            "总资产周转率": (ratio(revenue, average("资产总计", col)), "x", "收入 / 平均资产"),
            "应收账款天数": (ratio(average("应收账款", col), revenue), "days", "平均应收账款 / 收入 × 365"),
            "存货天数": (ratio(average("存货", col), cost), "days", "平均存货 / 营业成本 × 365"),
            "应付账款天数": (ratio(average("应付账款", col), cost), "days", "平均应付账款 / 营业成本 × 365"),
            "研发费用率": (ratio(number("研发费用", col), revenue), "%", "研发费用 / 收入"),
            "经营现金流 / 净利润": (ratio(number("经营活动现金流 (OCF)", col), income), "x", "经营活动现金流 / 净利润"),
        }
        output.append({"period": str(values.get(period["key"], period["raw"])), "metrics": {
            name: {"value": value * 365 if unit == "days" and value is not None else value, "unit": unit, "formula": formula}
            for name, (value, unit, formula) in row.items()}})
    return output
