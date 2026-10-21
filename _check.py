import pandas as pd

src = r"D:\航大\！质控现场检查回复\2-1 中天航科\采购统计表-0821（简约版-细化2级分类）(补充净额法+供应商分类).xlsx"
df = pd.read_excel(src, sheet_name="采购统计表", header=0)
amt = "采购金额\n（本位币不含税）"
sups = {
    "中天航科（天津）电子科技有限公司": "中天航科",
    "斯维特（天津）航空科技有限公司": "斯维特",
    "天津行至科技有限公司": "行至科技"
}
print("材料分类唯一值:", sorted(df["材料分类"].dropna().unique().tolist()))
print()
for sup, nick in sups.items():
    s = df[df["名称"] == sup]
    print(f"【{nick}】按材料分类×年份（万元）")
    for y in ["2024年", "2025年", "2026年1-3月"]:
        sy = s[s["年份"] == y]
        if sy.empty:
            continue
        cats = sy.groupby("材料分类")[amt].sum().sort_values(ascending=False)
        parts = "  ".join(f"{k}:{v/10000:,.2f}" for k, v in cats.items())
        print(f"  {y}: {parts}")
