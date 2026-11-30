#!/usr/bin/env python3
"""TASTAKE 4K 长原片防虚焦智能拆条交互式菜单"""

import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

PRODUCT_MAP = {
    "1": ("krill_oil", "南极磷虾油"),
    "2": ("focus_pouch", "专注 Pouch"),
    "3": ("sleep_gummies", "睡眠软糖"),
}


def main():
    print("=" * 58)
    print("   TASTAKE 4K 长原片智能拆条 & 清晰度筛查扩库工具")
    print("=" * 58)
    print("\n【第 1 步】请选择要扩充的产品线：")
    for k, (code, label) in PRODUCT_MAP.items():
        print(f"  {k} = {label} ({code})")
    p_choice = input("\n请输入数字 (1/2/3，默认 1): ").strip() or "1"
    if p_choice not in PRODUCT_MAP:
        print("❌ 输入无效，请输入 1、2 或 3。")
        return
    product_code, product_name = PRODUCT_MAP[p_choice]

    print(f"\n【第 2 步】请直接拖入原始实拍视频所在的文件夹（或粘贴完整路径）：")
    src_raw = input("原片文件夹路径: ").strip().strip('"').strip("'")
    if not src_raw or not Path(src_raw).exists():
        print(f"❌ 找不到文件夹：{src_raw}")
        return

    cnt_raw = input("\n【第 3 步】本次计划新增几段独立高清切片？(默认 28): ").strip() or "28"
    if not cnt_raw.isdigit() or int(cnt_raw) <= 0:
        cnt_raw = "28"

    print("\n" + "-" * 58)
    print(f"🚀 开始智能拆条：[{product_name}] 最多新增 {cnt_raw} 段高清片段（自动剔除虚焦废帧）...")
    print("-" * 58 + "\n")

    subprocess.run([
        sys.executable, "-X", "utf8",
        str(SCRIPT_DIR / "auto_slice_pool.py"),
        "--src", src_raw,
        "--product", product_code,
        "--max-slices", cnt_raw,
        "--clip-dur", "4.2",
        "--min-sharpness", "55",
    ])


if __name__ == "__main__":
    main()
