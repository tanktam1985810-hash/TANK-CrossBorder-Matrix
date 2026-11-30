#!/usr/bin/env python3
"""TASTAKE 图文轮播批产交互式中文菜单"""

import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent

PRODUCTS = {
    "1": ("bundle_stack", "🔥 TASTAKE 三品24小时合集（早磷虾油+午Pouch+晚软糖）"),
    "2": ("krill_oil", "南极磷虾油 (krill_oil)"),
    "3": ("focus_pouch", "专注 Pouch (focus_pouch)"),
    "4": ("sleep_gummies", "睡眠软糖 (sleep_gummies)"),
}

STYLES = {
    "1": ("", "自动按主题匹配（深色高端风 + 模糊场景风混搭，最防雷同）"),
    "2": ("brand_dark", "统一【深色高端保健品极简风】"),
    "3": ("blur_scene", "统一【模糊延展场景 + 居中高光卡片风】"),
}


def main():
    print("=" * 60)
    print("   TASTAKE 美区 TikTok 图文轮播（Photo Mode）全自动批产工具")
    print("=" * 60)
    print("\n【第 1 步】请选择图文产品线：")
    for k, (_, name) in PRODUCTS.items():
        print(f"  {k} = {name}")
    p_ch = input("\n请输入数字 (1-4，默认 1): ").strip() or "1"
    if p_ch not in PRODUCTS:
        print("❌ 输入无效。")
        return
    prod_code, prod_label = PRODUCTS[p_ch]

    cnt = input(f"\n【第 2 步】已选 [{prod_label}]，要生成几套不重样图文轮播？(默认 2): ").strip() or "2"
    if not cnt.isdigit() or int(cnt) <= 0:
        print("❌ 请输入正整数。")
        return

    print("\n【第 3 步】请选择视觉版式风格：")
    for k, (_, desc) in STYLES.items():
        print(f"  {k} = {desc}")
    s_ch = input("\n请输入数字 (1-3，默认 1): ").strip() or "1"
    style_code = STYLES.get(s_ch, ("", ""))[0]

    cmd = [
        sys.executable, "-X", "utf8",
        str(SCRIPT_DIR / "carousel_maker.py"),
        "--product", prod_code,
        "--count", cnt,
        "--demo-if-empty",
    ]
    if style_code:
        cmd.extend(["--style", style_code])

    print("\n🚀 开始全自动批量合成 1080×1920 图文轮播...\n")
    res = subprocess.run(cmd)
    if res.returncode == 0:
        out_dir = ROOT_DIR / "output" / "carousels"
        print(f"\n📂 正在自动打开图文成品目录：{out_dir}")
        if os.name == "nt" and out_dir.exists():
            os.startfile(str(out_dir))


if __name__ == "__main__":
    main()
