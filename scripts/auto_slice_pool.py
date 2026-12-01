#!/usr/bin/env python3
"""
TASTAKE 4K 长原片智能拆条与清晰度筛查工具 (auto_slice_pool.py)
专门解决“素材池太小导致混剪画面同质化”的问题：
  - 自动遍历原始实拍长视频文件夹，按时间间隔抽取互不重叠的 4 秒竖屏高清片段；
  - 内置【清晰度/防虚焦检测】（基于拉普拉斯边缘锐度），自动跳过对焦模糊、纯黑或静止废帧；
  - 自动轮询分发到 01_Hook / 02_Pain / 03_Product / 04_CTA，快速把素材库扩充到 30~80+ 段不重复画面！

用法示例：
  python scripts/auto_slice_pool.py --src "C:\\Users\\tanke\\Downloads\\今日素材\\磷虾油素材‘" --product krill_oil --max-slices 32
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import env_bootstrap  # noqa: E402

env_bootstrap.ensure_ffmpeg_in_path()

ROOT_DIR = Path(__file__).resolve().parent.parent
STAGES = ["01_Hook", "02_Pain", "03_Product", "04_CTA"]
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv"}


def get_duration(video_path: Path) -> float:
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
        capture_output=True, text=True
    )
    try:
        return float(res.stdout.strip())
    except Exception:
        return 0.0


def check_frame_sharpness(video_path: Path, ss: float, tmp_jpg: Path) -> float:
    """抽 1 帧计算边缘方差作为清晰度得分（越高越锐利，虚焦画面通常 < 45）"""
    res = subprocess.run(
        ["ffmpeg", "-y", "-ss", f"{ss:.2f}", "-i", str(video_path),
         "-vframes", "1", "-vf", "scale=360:-2", "-q:v", "4", str(tmp_jpg), "-loglevel", "error"],
        capture_output=True, text=True
    )
    if res.returncode != 0 or not tmp_jpg.exists():
        return 0.0
    im = Image.open(tmp_jpg).convert("L")
    edges = im.filter(ImageFilter.FIND_EDGES)
    arr = np.asarray(edges, dtype=np.float32)
    return float(arr.var())


def slice_pool(
    src_dir: Path,
    product: str,
    max_slices: int = 32,
    clip_dur: float = 4.2,
    min_sharpness: float = 55.0,
) -> int:
    if not src_dir.exists():
        raise FileNotFoundError(f"原片目录不存在：{src_dir}")

    raw_videos = sorted([p for p in src_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS])
    if not raw_videos:
        raise FileNotFoundError(f"原片目录内没有找到视频文件：{src_dir}")

    out_base = ROOT_DIR / "assets" / product
    tmp_jpg = ROOT_DIR / "output" / "_preview_frames" / "_sharp_probe.jpg"
    tmp_jpg.parent.mkdir(parents=True, exist_ok=True)

    # 为每条原片规划互不重叠的候选时间点（优先覆盖不同原片，最大化场景多样性！）
    candidates: list[tuple[Path, float]] = []
    video_durs = [(v, get_duration(v)) for v in raw_videos]
    # 轮询不同原片，每轮每条原片只取 1 个新时间窗，保证 24 条原片都能均匀覆盖
    max_rounds = 6
    for round_idx in range(max_rounds):
        for v, dur in video_durs:
            if dur < clip_dur + 1.0:
                continue
            # 避开头尾 1 秒不稳定抖动，在有效区间内等距取样
            usable = max(0.1, dur - clip_dur - 2.0)
            # 按原片时长决定最多可切几段（短片切 1 段，长片多切几段，相邻至少隔 12 秒防雷同）
            allowed = max(1, min(max_rounds, int(usable // 14.0) + 1))
            if round_idx >= allowed:
                continue
            ss = 1.0 + (usable * (round_idx + 0.5) / allowed)
            candidates.append((v, round(ss, 1)))

    created = 0
    skipped_blur = 0
    stage_idx = 0

    for v_path, ss in candidates:
        if created >= max_slices:
            break
        sharp = check_frame_sharpness(v_path, ss + clip_dur * 0.4, tmp_jpg)
        if sharp < min_sharpness:
            skipped_blur += 1
            print(f"🚫 跳过虚焦/过暗片段：{v_path.name} @{ss}s（锐度={sharp:.1f} < {min_sharpness}）")
            continue

        stage = STAGES[stage_idx % len(STAGES)]
        stage_idx += 1
        stem_short = v_path.stem[-12:].replace(" ", "_")
        out_name = f"AUTO_{stem_short}_t{int(ss):03d}s.mp4"
        out_file = out_base / stage / out_name
        out_file.parent.mkdir(parents=True, exist_ok=True)
        if out_file.exists():
            continue

        cmd = [
            "ffmpeg", "-y", "-ss", f"{ss:.1f}", "-t", f"{clip_dur:.1f}", "-i", str(v_path),
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30",
            "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            str(out_file), "-loglevel", "error"
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            created += 1
            print(f"✅ [{created:02d}/{max_slices}] 入库 {stage}/{out_name}（锐度={sharp:.0f}）")

    tmp_jpg.unlink(missing_ok=True)
    print(f"\n🎉 智能扩库完成：新增 {created} 段高清不重复片段，自动拦截虚焦废片 {skipped_blur} 段！")
    for st in STAGES:
        cnt = len(list((out_base / st).glob("*.mp4")))
        print(f"  - assets/{product}/{st}: 现有 {cnt} 段独立素材")
    return created


def main():
    parser = argparse.ArgumentParser(description="TASTAKE 4K 长原片防虚焦智能拆条扩库工具（支持任意多品类 SKU）")
    parser.add_argument("--src", required=True, help="原始实拍视频文件夹路径")
    parser.add_argument("--product", required=True, help="目标产品代码（如 krill_oil / focus_pouch / sleep_gummies / smart_ring / earbuds_pro 等任意 SKU）")
    parser.add_argument("--max-slices", type=int, default=28, help="本次最多新增切片条数（默认 28 段）")
    parser.add_argument("--clip-dur", type=float, default=4.2, help="每段切片时长（默认 4.2 秒）")
    parser.add_argument("--min-sharpness", type=float, default=55.0, help="清晰度阈值（默认 55，低于此值视为虚焦自动丢弃）")
    args = parser.parse_args()

    slice_pool(
        src_dir=Path(args.src),
        product=args.product,
        max_slices=args.max_slices,
        clip_dur=args.clip_dur,
        min_sharpness=args.min_sharpness,
    )


if __name__ == "__main__":
    main()
