#!/usr/bin/env python3
"""
TASTAKE 宫格图自动无损裁切工具（适配 3宫格 / 4宫格 / 6宫格 / 12宫格）
自动按行列切分宫格图，并向内微裁切去掉网格黑线/白边，输出干净独立的 shot_01.png ...
方便直接喂给 MAGI-2 (Omni-Reference) 或 Seedance 2.5 (首尾帧) 生成视频！

用法示例：
  python scripts/grid_splitter.py storyboard_6grid.png --grid 2x3
  python scripts/grid_splitter.py character_6grid.png --grid 3x2 --trim 8
  python scripts/grid_splitter.py product_3grid.png --grid 1x3 --out output/panels
"""

import argparse
from pathlib import Path
from PIL import Image


def parse_grid(grid_str: str) -> tuple[int, int]:
    """解析 '行x列' 字符串，例如 '2x3' 表示 2 行 3 列（共 6 格）"""
    parts = grid_str.lower().replace("*", "x").split("x")
    if len(parts) != 2 or not all(p.strip().isdigit() for p in parts):
        raise ValueError(f"无效的宫格格式 '{grid_str}'，请使用如 1x3、2x2、2x3、3x2、3x4、4x3")
    rows, cols = int(parts[0].strip()), int(parts[1].strip())
    if rows <= 0 or cols <= 0:
        raise ValueError("行数和列数必须大于 0")
    return rows, cols


def split_grid_image(
    image_path: Path,
    rows: int,
    cols: int,
    out_dir: Path,
    trim_px: int = 6,
    prefix: str = "shot",
) -> list[Path]:
    if not image_path.exists():
        raise FileNotFoundError(f"找不到图片：{image_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    img = Image.open(image_path).convert("RGB")
    w, h = img.size
    cell_w = w / cols
    cell_h = h / rows

    saved: list[Path] = []
    idx = 1
    for r in range(rows):
        for c in range(cols):
            left = int(round(c * cell_w)) + trim_px
            top = int(round(r * cell_h)) + trim_px
            right = int(round((c + 1) * cell_w)) - trim_px
            bottom = int(round((r + 1) * cell_h)) - trim_px

            if right <= left or bottom <= top:
                raise ValueError(f"内缩裁切值 --trim {trim_px} 过大，超过单格尺寸 ({int(cell_w)}x{int(cell_h)})")

            tile = img.crop((left, top, right, bottom))
            out_file = out_dir / f"{prefix}_{idx:02d}.png"
            tile.save(out_file, format="PNG")
            saved.append(out_file)
            idx += 1

    return saved


def main():
    parser = argparse.ArgumentParser(description="TASTAKE 宫格图自动裁切去边工具（适配 MAGI-2 / Seedance 2.5）")
    parser.add_argument("image", help="待裁切的宫格图路径（.png / .jpg / .webp）")
    parser.add_argument("--grid", "-g", required=True, help="宫格排布（行x列），如 1x3(3宫格)、2x2(4宫格)、2x3(6宫格)、3x4(12宫格)")
    parser.add_argument("--trim", "-t", type=int, default=6, help="每格四周向内裁切像素（默认 6px，用于彻底去掉网格黑边/白缝）")
    parser.add_argument("--out", "-o", help="输出目录（默认在原图同目录下新建 <文件名>_panels 文件夹）")
    parser.add_argument("--prefix", "-p", default="shot", help="输出单图文件名前缀（默认 shot -> shot_01.png）")
    args = parser.parse_args()

    img_path = Path(args.image).resolve()
    rows, cols = parse_grid(args.grid)
    out_dir = Path(args.out).resolve() if args.out else img_path.parent / f"{img_path.stem}_panels"

    saved = split_grid_image(img_path, rows, cols, out_dir, trim_px=args.trim, prefix=args.prefix)
    print(f"✅ 已将 {img_path.name} 按 {rows}行×{cols}列 裁切为 {len(saved)} 张无边单图：")
    print(f"📂 输出目录：{out_dir}")
    for p in saved:
        with Image.open(p) as im:
            print(f"  - {p.name} ({im.size[0]}x{im.size[1]})")


if __name__ == "__main__":
    main()
