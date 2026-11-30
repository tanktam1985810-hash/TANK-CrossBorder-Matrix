#!/usr/bin/env python3
"""TASTAKE 交互式中文启动菜单（替代复杂 bat 逻辑，彻底避免 cmd 乱码/闪退）"""

import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
DEFAULT_DRAFT_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft"

PRODUCT_MAP = {
    "1": ("krill_oil", "南极磷虾油"),
    "2": ("focus_pouch", "专注 Pouch"),
    "3": ("sleep_gummies", "睡眠软糖"),
}

ENGINE_MAP = {
    "1": ("jianying", "自动生成【剪映专业版草稿】（推荐）"),
    "2": ("ffmpeg", "直接用【FFmpeg 批量渲染竖屏 MP4 成片】"),
    "3": ("plan", "只生成【防撞车去重剪辑排期表 CSV】"),
}


def main():
    print("=" * 58)
    print("   TASTAKE 美区 TikTok 模块化批量混剪 & 草稿生成器")
    print("=" * 58)
    print("\n【第 1 步】请选择产品线：")
    for k, (code, label) in PRODUCT_MAP.items():
        print(f"  {k} = {label} ({code})")
    p_choice = input("\n请输入数字 (1/2/3，默认 3): ").strip() or "3"
    if p_choice not in PRODUCT_MAP:
        print("❌ 输入无效，请输入 1、2 或 3。")
        return
    product_code, product_name = PRODUCT_MAP[p_choice]

    print(f"\n【第 2 步】已选 [{product_name}]，本次要批量生成几条？")
    cnt_raw = input("请输入条数 (例如 5，默认 5): ").strip() or "5"
    if not cnt_raw.isdigit() or int(cnt_raw) <= 0:
        print("❌ 条数必须是正整数。")
        return

    print("\n【第 3 步】请选择输出模式：")
    for k, (_, label) in ENGINE_MAP.items():
        print(f"  {k} = {label}")
    e_choice = input("\n请输入数字 (1/2/3，默认 1): ").strip() or "1"
    if e_choice not in ENGINE_MAP:
        print("❌ 输入无效，请输入 1、2 或 3。")
        return
    engine_code, engine_label = ENGINE_MAP[e_choice]

    print("\n【第 4 步】请选择防同质化强度：")
    print("  0 = 严格零重叠（推荐！每条视频 4 段镜头完全不同，优先独占消耗 AI 钩子）")
    print("  1 = 平衡防重（最多允许复用 1 段辅助镜头，适合素材还不够多时）")
    ov_choice = input("\n请输入数字 (0/1，默认 0): ").strip() or "0"
    if ov_choice not in {"0", "1"}:
        ov_choice = "0"

    cmd = [
        sys.executable, "-X", "utf8",
        str(SCRIPT_DIR / "batch_mix.py"),
        "--product", product_code,
        "--count", cnt_raw,
        "--engine", engine_code,
        "--max-overlap", ov_choice,
    ]

    if engine_code == "jianying":
        draft_dir = DEFAULT_DRAFT_DIR
        if not draft_dir.exists():
            custom = input(f"\n未找到默认剪映草稿目录，请粘贴你的剪映草稿目录路径：").strip().strip('"')
            draft_dir = Path(custom)
        cmd.extend(["--draft-dir", str(draft_dir)])

    print("\n" + "-" * 58)
    print(f"🚀 开始执行：{product_name} × {cnt_raw} 条 | 模式：{engine_label}")
    print("-" * 58 + "\n")

    res = subprocess.run(cmd)

    if res.returncode == 0 and engine_code == "ffmpeg":
        mp4_dir = ROOT_DIR / "output" / "rendered_mp4"
        print(f"\n📂 正在自动打开成片文件夹：{mp4_dir}")
        if mp4_dir.exists():
            os.startfile(str(mp4_dir))
    elif res.returncode == 0 and engine_code == "plan":
        out_dir = ROOT_DIR / "output"
        print(f"\n📂 正在自动打开排期表文件夹：{out_dir}")
        os.startfile(str(out_dir))
    elif res.returncode == 0 and engine_code == "jianying":
        print("\n✅ 草稿已写入剪映本地目录！重新打开或刷新剪映专业版即可在首页看到。")


if __name__ == "__main__":
    main()
