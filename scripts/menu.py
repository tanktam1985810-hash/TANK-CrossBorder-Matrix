#!/usr/bin/env python3
"""TASTAKE 全渠道多品类交互式中文启动菜单（支持保健品/健康智能/数码 + TikTok 15s / Meta 30-60s长广告 + 达人混剪）"""

import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
DEFAULT_DRAFT_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft"

ENGINE_MAP = {
    "1": ("jianying", "自动生成【剪映专业版草稿】（推荐）"),
    "2": ("ffmpeg", "直接用【FFmpeg 批量渲染 MP4 成片】"),
    "3": ("plan", "只生成【防撞车去重剪辑排期表 CSV】"),
}


def _load_products() -> dict[str, tuple[str, str]]:
    cfg_path = ROOT_DIR / "products_config.json"
    if cfg_path.exists():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8-sig")).get("products", {})
            return {
                str(i): (code, f"{info.get('name', code)} [{info.get('category', 'custom')}]")
                for i, (code, info) in enumerate(data.items(), start=1)
            }
        except Exception:
            pass
    return {
        "1": ("krill_oil", "南极磷虾油 [supplements]"),
        "2": ("focus_pouch", "专注 Pouch [supplements]"),
        "3": ("sleep_gummies", "睡眠软糖 [supplements]"),
    }


def main():
    product_map = _load_products()
    print("=" * 64)
    print("  TASTAKE 全渠道多品类混剪中心（TikTok 15s + Meta 独立站长广告）")
    print("=" * 64)

    print("\n【第 1 步】请选择产品 SKU（或直接输入新产品英文代码）：")
    for k, (code, label) in product_map.items():
        print(f"  {k} = {label} ({code})")
    p_choice = input("\n请输入序号或新 SKU 代码 (默认 1): ").strip() or "1"
    if p_choice in product_map:
        product_code, product_name = product_map[p_choice]
    else:
        product_code, product_name = p_choice, f"自定义新品 ({p_choice})"

    print(f"\n【第 2 步】已选 [{product_name}]，请选择广告片型与画幅：")
    print("  1 = TikTok Shop 15秒短平快（9:16 竖屏，默认）")
    print("  2 = 独立站 Meta 长广告 30-60秒（9:16 Reels / Stories）")
    print("  3 = 独立站 Meta 长广告 30-60秒（4:5 Feed 信息流黄金比例）")
    f_choice = input("\n请输入数字 (1/2/3，默认 1): ").strip() or "1"
    ad_format, aspect = {
        "1": ("tiktok_15s", "9:16"),
        "2": ("meta_long", "9:16"),
        "3": ("meta_long", "4:5"),
    }.get(f_choice, ("tiktok_15s", "9:16"))

    print("\n【第 3 步】请选择开头钩子来源：")
    print("  1 = 自动最优（优先达人授权 01_Creator_Hook > AI独占 01_AI_Hook > 实拍）")
    print("  2 = 强制达人授权真人混剪（01_Creator_Hook，自动核验授权到期日）")
    print("  3 = 强制 AI 开头 + 实拍混剪（01_AI_Hook）")
    h_choice = input("\n请输入数字 (1/2/3，默认 1): ").strip() or "1"
    hook_source = {"1": "auto", "2": "creator", "3": "ai"}.get(h_choice, "auto")

    cnt_raw = input("\n【第 4 步】本次要批量生成几条？(默认 3): ").strip() or "3"
    if not cnt_raw.isdigit() or int(cnt_raw) <= 0:
        print("❌ 条数必须是正整数。")
        return

    print("\n【第 5 步】请选择输出模式：")
    for k, (_, label) in ENGINE_MAP.items():
        print(f"  {k} = {label}")
    e_choice = input("\n请输入数字 (1/2/3，默认 1): ").strip() or "1"
    if e_choice not in ENGINE_MAP:
        print("❌ 输入无效。")
        return
    engine_code, engine_label = ENGINE_MAP[e_choice]

    ov_choice = input("\n【第 6 步】防同质化强度 (0=严格零重叠推荐 / 1=平衡防重，默认 0): ").strip() or "0"
    if ov_choice not in {"0", "1"}:
        ov_choice = "0"

    cmd = [
        sys.executable, "-X", "utf8",
        str(SCRIPT_DIR / "batch_mix.py"),
        "--product", product_code,
        "--count", cnt_raw,
        "--engine", engine_code,
        "--format", ad_format,
        "--aspect", aspect,
        "--hook-source", hook_source,
        "--max-overlap", ov_choice,
    ]

    # 若新电脑刚下载 ZIP 尚未放入真实素材，友好提示是否先生成占位测试片跑通全流程
    prod_asset_dir = ROOT_DIR / "assets" / product_code
    has_clips = any(prod_asset_dir.glob("*/*.mp4")) or any(prod_asset_dir.glob("*/*.mov"))
    if not has_clips:
        use_demo = input(f"\n💡 检测到 [{product_code}] 素材库当前为空，是否自动生成测试占位素材先跑通体验？(Y/n，默认 Y): ").strip().lower()
        if use_demo != "n":
            cmd.append("--demo-if-empty")

    if engine_code == "jianying":
        draft_dir = DEFAULT_DRAFT_DIR
        if not draft_dir.exists():
            custom = input("\n未找到默认剪映草稿目录，请粘贴你的剪映草稿目录路径：").strip().strip('"')
            draft_dir = Path(custom)
        cmd.extend(["--draft-dir", str(draft_dir)])

    print("\n" + "-" * 64)
    print(f"🚀 开始执行：{product_name} × {cnt_raw} 条 | {ad_format} ({aspect}) | 钩子={hook_source} | 模式={engine_label}")
    print("-" * 64 + "\n")

    res = subprocess.run(cmd)
    if res.returncode == 0 and engine_code == "ffmpeg":
        mp4_dir = ROOT_DIR / "output" / "rendered_mp4"
        if mp4_dir.exists():
            os.startfile(str(mp4_dir))
    elif res.returncode == 0 and engine_code == "plan":
        os.startfile(str(ROOT_DIR / "output"))
    elif res.returncode == 0 and engine_code == "jianying":
        print("\n✅ 草稿已写入剪映本地目录！重新打开或刷新剪映专业版即可在首页看到。")


if __name__ == "__main__":
    main()
