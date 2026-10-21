#!/usr/bin/env python3
"""用 LibreOffice 无头重算原始 DCF 工作簿,把公式缓存值写入副本,并打印每只股票的每股内在价值。

原始工作簿由程序生成后从未在 Excel 中重算,公式单元格没有缓存值;任何以 data_only
方式读取的工具都会看到空白。本脚本只写 `_recalc_out/` 副本,默认不改原文件;
`--in-place` 才覆盖原文件(覆盖前先备份到 `_recalc_backup/`)。

用法:
    python scripts/recalc-workbooks.py <模型目录> [--in-place] [--soffice /path/to/soffice]
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BACKUP_MARKERS = ("_pre_", "backup", "备份", "旧版")


def find_workbooks(root: Path) -> list[Path]:
    return sorted(p for p in root.glob("*/DCF_*.xlsx")
                  if not any(marker in p.name.lower() for marker in BACKUP_MARKERS) and not p.parent.name.startswith("_"))


def recalc(soffice: str, workbooks: list[Path], outdir: Path) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as staging:
        staged = []
        for path in workbooks:
            target = Path(staging) / f"{path.parent.name}__{path.name}"
            shutil.copy(path, target)
            staged.append(str(target))
        subprocess.run([soffice, "--headless", "--calc", "--convert-to", "xlsx", "--outdir", str(outdir), *staged],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900)


def intrinsic(path: Path) -> object:
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True, read_only=True)
    sheet = next((name for name in wb.sheetnames if "估值摘要" in name), wb.sheetnames[0])
    return wb[sheet]["B6"].value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", type=Path)
    parser.add_argument("--in-place", action="store_true")
    parser.add_argument("--soffice", default=shutil.which("soffice") or shutil.which("libreoffice") or "soffice")
    args = parser.parse_args()
    workbooks = find_workbooks(args.root)
    if not workbooks:
        print(f"{args.root} 下没有 <TICKER>/DCF_*.xlsx", file=sys.stderr)
        return 1
    outdir = args.root / "_recalc_out"
    recalc(args.soffice, workbooks, outdir)
    print(f"{'工作簿':40} {'每股内在价值(估值摘要!B6)':>24}")
    for path in workbooks:
        produced = outdir / f"{path.parent.name}__{path.name}"
        if not produced.exists():
            print(f"{path.name:40} {'转换失败':>24}")
            continue
        print(f"{path.parent.name + '/' + path.name:40} {intrinsic(produced)!s:>24}")
        if args.in_place:
            backup = args.root / "_recalc_backup" / path.parent.name
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy(path, backup / path.name)
            shutil.copy(produced, path)
    print(f"\n输出目录:{outdir}" + ("(已覆盖原文件,备份在 _recalc_backup/)" if args.in_place else "(原文件未改动)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
