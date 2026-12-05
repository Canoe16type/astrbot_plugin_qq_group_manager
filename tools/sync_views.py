"""同步/检查 pages/dashboard 与 views/qq_group_manager。

单一源：pages/dashboard。`--write` 复制到 views；`--check` 只校验是否一致。
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "pages" / "dashboard"
DST = ROOT / "views" / "qq_group_manager"


def compare() -> list[str]:
    if not SRC.is_dir() or not DST.is_dir():
        return ["pages/dashboard 或 views/qq_group_manager 不存在"]
    src = {p.relative_to(SRC): p.read_bytes() for p in SRC.rglob("*") if p.is_file()}
    dst = {p.relative_to(DST): p.read_bytes() for p in DST.rglob("*") if p.is_file()}
    missing = sorted(str(k) for k in src.keys() - dst.keys())
    extra = sorted(str(k) for k in dst.keys() - src.keys())
    changed = sorted(str(k) for k in src.keys() & dst.keys() if src[k] != dst[k])
    return [f"缺少: {x}" for x in missing] + [f"多余: {x}" for x in extra] + [f"不一致: {x}" for x in changed]


def write() -> None:
    if DST.exists():
        shutil.rmtree(DST)
    shutil.copytree(SRC, DST)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.write:
        write()
        print("views/qq_group_manager 已从 pages/dashboard 同步")
        return 0
    issues = compare()
    if issues:
        print("\n".join(issues))
        print("运行 python tools/sync_views.py --write 修复")
        return 1
    print("views/pages 一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
