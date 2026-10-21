import pandas as pd

src = r"D:\航大\！质控现场检查回复\2-1 中天航科\采购统计表-0821（简约版-细化2级分类）(补充净额法+供应商分类).xlsx"
df = pd.read_excel(src, sheet_name="采购统计表", header=0)
print("列数:", len(df.columns))
print("年份取值:", df["年份"].dropna().unique().tolist())
for kw in ["名称", "年份", "采购金额"]:
    cols = [c for c in df.columns if kw in str(c)]
    print(f"含'{kw}'的列:", cols)
