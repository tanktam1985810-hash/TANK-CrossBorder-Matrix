#!/usr/bin/env python3
"""TASTAKE 拖拽/交互式宫格图自动切图菜单（零命令行门槛，切完自动打开文件夹）"""

import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import grid_splitter  # noqa: E402

PRESETS = {
    "1": ("1x3", "3 宫格 — 1行×3列（横排产品三视图）"),
    "2": ("2x2", "4 宫格 — 2行×2列（2.0工作流日常走量推荐）"),
    "3": ("2x3", "6 宫格 — 2行×3列（横版 6 宫格分镜/人物图）"),
    "4": ("3x2", "6 宫格 — 3行×2列（竖版 6 宫格分镜/人物图）"),
    "5": ("3x4", "12 宫格 — 3行×4列（横版 12 宫格）"),
    "6": ("4x3", "12 宫格 — 4行×3列（竖版 12 宫格）"),
}


def main():
    print("=" * 58)
    print("   TASTAKE 宫格图一键自动裁切去边工具（MAGI-2 / Seedance）")
    print("=" * 58)

    if len(sys.argv) >= 2 and sys.argv[1].strip():
        img_raw = sys.argv[1].strip().strip('"')
        print(f"\n🖼️ 已拖入图片：{img_raw}")
    else:
        print("\n提示：下次可直接把宫格图【鼠标拖到本 .bat 图标上】更省事！")
        img_raw = input("请把宫格图拖进本黑框（或粘贴路径）后回车：").strip().strip('"')

    img_path = Path(img_raw)
    if not img_path.exists() or not img_path.is_file():
        print(f"❌ 找不到图片文件：{img_path}")
        return

    print("\n请选择这张图的宫格排布：")
    for k, (_, desc) in PRESETS.items():
        print(f"  {k} = {desc}")
    choice = input("\n请输入数字 (1-6，默认 3 即 2x3 六宫格): ").strip() or "3"
    if choice not in PRESETS:
        print("❌ 输入无效，请输入 1~6。")
        return

    grid_str, _ = PRESETS[choice]
    trim_raw = input("四周内缩去黑边像素（默认 6 像素，直接回车即可）: ").strip() or "6"
    trim_px = int(trim_raw) if trim_raw.isdigit() else 6

    rows, cols = grid_splitter.parse_grid(grid_str)
    out_dir = img_path.parent / f"{img_path.stem}_panels"
    saved = grid_splitter.split_grid_image(img_path, rows, cols, out_dir, trim_px=trim_px, prefix="shot")

    print("\n" + "-" * 58)
    print(f"🎉 裁切完成！共生成 {len(saved)} 张干净无边单图：")
    for p in saved:
        print(f"  ✅ {p.name}")
    print(f"📂 正在自动打开文件夹：{out_dir}")
    print("-" * 58)
    if os.name == "nt" and out_dir.exists():
        os.startfile(str(out_dir))


if __name__ == "__main__":
    main()
