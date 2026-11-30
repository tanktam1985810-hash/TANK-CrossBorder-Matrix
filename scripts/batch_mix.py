#!/usr/bin/env python3
"""
TASTAKE 模块化短视频批量混剪与草稿生成工具
支持三种引擎：
  1. plan     : 不依赖剪映/FFmpeg，直接生成去重后的每日剪辑排期表（CSV）并记录历史防重库
  2. jianying : 调用 pyJianYingDraft 在本地剪映草稿目录批量生成可二次微调的草稿
  3. capcut   : 调用 pyCapCut 在国际版 CapCut 草稿目录批量生成草稿
  4. ffmpeg   : 直接调用本机 FFmpeg 批量拼装并输出带微调去重的 1080x1920 竖屏成片

使用示例：
  python scripts/batch_mix.py --init
  python scripts/batch_mix.py --product sleep_gummies --count 10 --engine plan
  python scripts/batch_mix.py --product focus_pouch --count 10 --engine jianying --draft-dir "C:\\Users\\你的用户名\\AppData\\Local\\JianyingPro\\User Data\\Projects\\com.lveditor.draft"
"""

import argparse
import csv
import hashlib
import itertools
import random
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# 引入同目录的合规检测器，确保批量标题/字幕零红线词
SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))
import compliance_checker  # noqa: E402
import tts_subtitle  # noqa: E402

PRODUCTS = ["krill_oil", "focus_pouch", "sleep_gummies"]
STAGES = ["01_Hook", "02_Pain", "03_Product", "04_CTA"]
AUDIO_DIRS = ["05_VO", "06_BGM"]
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac"}

DEFAULT_HOOKS = {
    "krill_oil": [
        "Stop forcing yourself to swallow horse pills",
        "Zero fishy burps—finally an Omega-3 I actually take daily",
        "Why everyone is switching from yellow fish oil to ruby-red krill oil",
        "My non-negotiable 30+ morning wellness habit",
        "Tiny ruby-red softgels > giant fishy pills",
    ],
    "focus_pouch": [
        "100% Nicotine-Free Focus Swap (No $6 Coffee)",
        "The cleanest desk essential of 2026 (0% Nicotine)",
        "2:30pm slump? Clean pocket-sized focus—zero nicotine, zero sugar",
        "Why I ditched $6 sugary energy drinks for this nicotine-free focus pouch",
        "Zero nicotine. Zero tobacco. Smooth daily focus support.",
    ],
    "sleep_gummies": [
        "POV: It's 2am and your brain won't stop replaying 2016",
        "My favorite 10pm wind-down ritual (no morning grogginess)",
        "Phone down, lights dim, 2 tasty sleep gummies",
        "Tired of waking up feeling groggy? Try a gentler bedtime routine",
        "Honestly too tasty to be part of my nighttime wellness routine",
    ],
}


def init_workspace():
    """初始化 TASTAKE 标准 4 段式模块化素材目录结构"""
    assets_root = ROOT_DIR / "assets"
    for product in PRODUCTS:
        for sub in STAGES + AUDIO_DIRS:
            (assets_root / product / sub).mkdir(parents=True, exist_ok=True)
        hooks_file = assets_root / product / "hooks.txt"
        if not hooks_file.exists():
            hooks_file.write_text("\n".join(DEFAULT_HOOKS[product]) + "\n", encoding="utf-8")

    (ROOT_DIR / "output").mkdir(parents=True, exist_ok=True)
    (ROOT_DIR / "logs").mkdir(parents=True, exist_ok=True)
    print(f"✅ 已完成素材库目录初始化：{assets_root}")
    print("请将实拍/采购的素材分别放入：")
    for product in PRODUCTS:
        print(f"  - assets/{product}/01_Hook ~ 04_CTA（视频片段）, 05_VO（配音）, 06_BGM（背景音乐）")


def list_media(folder: Path, exts: set[str]) -> list[Path]:
    if not folder.exists():
        return []
    return sorted([p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts])


def load_hooks(product_dir: Path) -> list[str]:
    hooks_file = product_dir / "hooks.txt"
    if not hooks_file.exists():
        return [""]
    lines = [line.strip() for line in hooks_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    safe_lines = []
    for line in lines:
        findings = compliance_checker.check_text(line)
        fatal = [f for f in findings if "致命" in f["level"]]
        if fatal:
            print(f"🚫 已自动拦截高危违规大字报标题: \"{line}\" -> {fatal[0]['reason']}")
            continue
        safe_lines.append(line)
    return safe_lines or [""]


def load_used_signatures(log_file: Path) -> set[str]:
    if not log_file.exists():
        return set()
    used = set()
    with log_file.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("signature"):
                used.add(row["signature"])
    return used


def append_used_log(log_file: Path, records: list[dict]):
    file_exists = log_file.exists()
    fieldnames = [
        "created_at", "video_id", "product", "signature",
        "hook_clip", "pain_clip", "product_clip", "cta_clip",
        "vo_clip", "bgm_clip", "hook_text", "speed", "engine",
    ]
    with log_file.open("a", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerows(records)


def ensure_demo_assets_if_empty(product: str) -> bool:
    """当服务器/本地首次测试尚未放入真实素材时，自动生成 4 段 2s 占位视频以便云端插件立刻跑通验证"""
    product_dir = ROOT_DIR / "assets" / product
    seeded = False
    colors = {
        "01_Hook": "0x991b1b" if product == "krill_oil" else ("0x0f766e" if product == "focus_pouch" else "0x312e81"),
        "02_Pain": "0x1e293b",
        "03_Product": "0x1e3a8a",
        "04_CTA": "0x0f766e",
    }
    if not shutil.which("ffmpeg"):
        return False
    for stage in STAGES:
        stage_dir = product_dir / stage
        stage_dir.mkdir(parents=True, exist_ok=True)
        if not list_media(stage_dir, VIDEO_EXTS):
            out_clip = stage_dir / f"DEMO_{stage.lower()}_01.mp4"
            cmd = [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", f"color=c={colors[stage]}:s=1080x1920:d=2",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(out_clip), "-loglevel", "error",
            ]
            subprocess.run(cmd, check=False)
            seeded = True
    return seeded


def _escape_ffmpeg_ass_path(path: Path) -> str:
    """跨平台（Windows/Linux）安全转义 FFmpeg ass 滤镜路径"""
    s = str(path.resolve()).replace("\\", "/")
    s = s.replace(":", "\\:").replace("'", "\\'")
    return s


def build_unique_combos(
    product: str,
    count: int,
    seed: int | None = None,
    demo_if_empty: bool = False,
) -> list[dict]:
    """基于 4 段素材笛卡尔积生成互不重复（且与历史不撞车）的混剪组合"""
    if seed is not None:
        random.seed(seed)

    if demo_if_empty:
        ensure_demo_assets_if_empty(product)

    product_dir = ROOT_DIR / "assets" / product
    stage_files = {}
    for stage in STAGES:
        files = list_media(product_dir / stage, VIDEO_EXTS)
        if not files:
            raise FileNotFoundError(
                f"缺少素材：请在 {product_dir / stage} 放入至少 1 个视频文件（.mp4/.mov）！"
            )
        stage_files[stage] = files

    vo_files = list_media(product_dir / "05_VO", AUDIO_EXTS)
    bgm_files = list_media(product_dir / "06_BGM", AUDIO_EXTS)
    hooks = load_hooks(product_dir)

    log_file = ROOT_DIR / "logs" / "used_combos.csv"
    used_sigs = load_used_signatures(log_file)

    all_combos = list(itertools.product(
        stage_files["01_Hook"],
        stage_files["02_Pain"],
        stage_files["03_Product"],
        stage_files["04_CTA"],
    ))
    random.shuffle(all_combos)

    selected = []
    # 尽量避免同批次内连续使用同一个 Hook，最大化自然流前3秒去重率
    used_hooks_in_batch: dict[str, int] = {}
    date_tag = datetime.now().strftime("%Y%m%d_%H%M")

    # 优先挑选 Hook 未用过的组合，再补齐剩余
    candidates = []
    for combo in all_combos:
        sig_raw = "|".join(p.name for p in combo)
        sig = hashlib.md5(f"{product}:{sig_raw}".encode("utf-8")).hexdigest()[:12]
        if sig not in used_sigs:
            candidates.append((sig, combo))

    if not candidates:
        raise RuntimeError(
            f"产品 [{product}] 当前素材库组合已全部用尽！请补充新素材到 01_Hook~04_CTA，或归档清理 logs/used_combos.csv。"
        )

    # 按当前批次 Hook 出现次数排序挑选，分散开头画面
    while len(selected) < count and candidates:
        candidates.sort(key=lambda item: used_hooks_in_batch.get(item[1][0].name, 0))
        sig, (h, p, pr, c) = candidates.pop(0)
        used_hooks_in_batch[h.name] = used_hooks_in_batch.get(h.name, 0) + 1

        idx = len(selected) + 1
        vo = random.choice(vo_files) if vo_files else None
        bgm = random.choice(bgm_files) if bgm_files else None
        hook_text = hooks[(idx - 1) % len(hooks)]
        speed = round(random.uniform(1.01, 1.05), 2)

        selected.append({
            "video_id": f"TASTAKE_{product}_{date_tag}_{idx:02d}",
            "product": product,
            "signature": sig,
            "clips": [h, p, pr, c],
            "vo": vo,
            "bgm": bgm,
            "hook_text": hook_text,
            "speed": speed,
        })

    if len(selected) < count:
        print(f"⚠️ 提示：可用不重复组合仅剩 {len(selected)} 组（少于请求的 {count} 组），已全部生成。")

    return selected


def export_jianying_or_capcut(combos: list[dict], engine: str, draft_dir: str):
    """调用 pyJianYingDraft / pyCapCut 批量生成可二次编辑的草稿"""
    if engine == "capcut":
        try:
            import pyCapCut as draft
        except ImportError:
            print("❌ 未安装 pyCapCut！请运行：pip install pyCapCut")
            sys.exit(1)
    else:
        try:
            import pyJianYingDraft as draft
        except ImportError:
            print("❌ 未安装 pyJianYingDraft！请运行：pip install pyJianYingDraft")
            sys.exit(1)

    draft_root = Path(draft_dir)
    if not draft_root.exists():
        print(f"❌ 指定的草稿目录不存在：{draft_root}")
        sys.exit(1)

    draft_folder = draft.DraftFolder(str(draft_root))

    def add_track_compat(script_obj, track_type, name: str):
        if hasattr(script_obj, "append_track") and hasattr(draft, "TrackSpec"):
            return script_obj.append_track(draft.TrackSpec(track_type, name=name))
        return script_obj.add_track(track_type, name)

    for item in combos:
        draft_name = item["video_id"]
        # 创建 9:16 竖屏草稿 (1080x1920)
        script = draft_folder.create_draft(draft_name, 1080, 1920, allow_replace=True)
        video_track = add_track_compat(script, draft.TrackType.video, "main_video")
        text_track = add_track_compat(script, draft.TrackType.text, "hook_text")
        vo_track = add_track_compat(script, draft.TrackType.audio, "vo_track") if item["vo"] else None
        bgm_track = add_track_compat(script, draft.TrackType.audio, "bgm_track") if item["bgm"] else None

        cursor_us = 0  # 微秒级时间轴游标
        speed = item["speed"]

        for clip_path in item["clips"]:
            mat = draft.VideoMaterial(str(clip_path))
            # 变速后的目标时长（微秒）
            target_dur = int(mat.duration / speed)
            seg = draft.VideoSegment(
                mat,
                draft.Timerange(cursor_us, target_dur),
                speed=speed,
                volume=0.8 if not item["vo"] else 0.15,  # 有配音时自动压低原声保留微弱 ASMR
            )
            script.add_segment(seg, video_track if hasattr(script, "append_track") else "main_video")
            cursor_us += target_dur

        # 叠加前 3.2 秒英文大字报 Hook 字幕
        if item["hook_text"]:
            hook_dur = min(3_200_000, cursor_us)
            text_seg = draft.TextSegment(
                item["hook_text"],
                draft.Timerange(0, hook_dur),
                style=draft.TextStyle(size=7.0, color=(1.0, 1.0, 1.0)),
                clip_settings=draft.ClipSettings(transform_y=0.35),
            )
            script.add_segment(text_seg, text_track if hasattr(script, "append_track") else "hook_text")

        # 叠加英文配音（VO）
        if item["vo"]:
            vo_mat = draft.AudioMaterial(str(item["vo"]))
            vo_dur = min(vo_mat.duration, cursor_us)
            vo_seg = draft.AudioSegment(vo_mat, draft.Timerange(0, vo_dur), volume=1.0)
            script.add_segment(vo_seg, vo_track if hasattr(script, "append_track") else "vo_track")

        # 叠加背景音乐（BGM）
        if item["bgm"]:
            bgm_mat = draft.AudioMaterial(str(item["bgm"]))
            bgm_dur = min(bgm_mat.duration, cursor_us)
            bgm_seg = draft.AudioSegment(bgm_mat, draft.Timerange(0, bgm_dur), volume=0.18)
            script.add_segment(bgm_seg, bgm_track if hasattr(script, "append_track") else "bgm_track")

        script.save()
        print(f"🎬 已生成草稿：{draft_name}（总时长约 {cursor_us / 1_000_000:.1f}s，Hook: {item['clips'][0].name}）")


def export_ffmpeg(
    combos: list[dict],
    vo_script: str = "",
    tts_voice: str = "en-US-AriaNeural",
    burn_subtitles: bool = True,
):
    """直接用 FFmpeg 批量拼装并加入微弱防查重扰动 + 自动英文配音(TTS) + 自动烧录 TikTok 安全区字幕，输出 1080x1920 MP4"""
    if not shutil.which("ffmpeg"):
        print("❌ 本机未检测到 ffmpeg，请先安装 FFmpeg 并加入系统 PATH，或改用 --engine plan / jianying。")
        sys.exit(1)

    if vo_script.strip():
        findings = compliance_checker.check_text(vo_script)
        fatal = [f for f in findings if "致命" in f["level"]]
        if fatal:
            raise ValueError(f"配音脚本命中合规红线词：{fatal[0]['matched']} -> {fatal[0]['reason']}")

    out_dir = ROOT_DIR / "output" / "rendered_mp4"
    tmp_dir = ROOT_DIR / "output" / "_tts_sub_cache"
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    for item in combos:
        out_path = out_dir / f"{item['video_id']}.mp4"
        speed = item["speed"]
        brightness = round(random.uniform(-0.02, 0.02), 3)
        saturation = round(random.uniform(0.98, 1.05), 3)
        zoom = round(random.uniform(1.02, 1.06), 3)

        # 自动生成英文 TTS 配音 + TikTok 安全区 ASS 字幕 + 语义边界切镜时长
        auto_vo_path: Path | None = None
        ass_path: Path | None = None
        semantic_cuts: list[float] = []
        if vo_script.strip() or burn_subtitles:
            try:
                auto_vo_path, ass_path, semantic_cuts = tts_subtitle.generate_vo_and_subtitles(
                    vo_script=vo_script.strip(),
                    hook_text=item.get("hook_text", ""),
                    out_dir=tmp_dir,
                    stem=item["video_id"],
                    voice=tts_voice,
                    clip_count=len(item["clips"]),
                )
            except Exception as exc:
                print(f"⚠️ TTS/字幕生成回退（将继续渲染画面）：{exc}")

        inputs = []
        filter_parts = []
        concat_streams = []
        for idx, clip in enumerate(item["clips"]):
            # 若有语义切镜时长，则循环补足或精准截断至该句说完的语义边界，避免话说到一半硬切镜头！
            if len(semantic_cuts) == len(item["clips"]):
                target_sec = semantic_cuts[idx]
                inputs.extend(["-stream_loop", "-1", "-t", f"{target_sec:.2f}", "-i", str(clip)])
                speed_expr = "setpts=PTS-STARTPTS"
            else:
                inputs.extend(["-i", str(clip)])
                speed_expr = f"setpts=PTS/{speed}"
            w_zoom = int(1080 * zoom)
            h_zoom = int(1920 * zoom)
            filter_parts.append(
                f"[{idx}:v]scale={w_zoom}:{h_zoom}:force_original_aspect_ratio=increase,"
                f"crop=1080:1920,setsar=1,fps=30,"
                f"eq=brightness={brightness}:saturation={saturation},"
                f"{speed_expr}[v{idx}]"
            )
            concat_streams.append(f"[v{idx}]")

        n = len(item["clips"])
        if burn_subtitles and ass_path and ass_path.exists():
            escaped_ass = _escape_ffmpeg_ass_path(ass_path)
            filter_parts.append(f"{''.join(concat_streams)}concat=n={n}:v=1:a=0[vcat]")
            filter_parts.append(f"[vcat]ass='{escaped_ass}'[vout]")
        else:
            filter_parts.append(f"{''.join(concat_streams)}concat=n={n}:v=1:a=0[vout]")

        cmd = ["ffmpeg", "-y", *inputs]
        audio_map = []
        chosen_vo = auto_vo_path or item.get("vo")
        if chosen_vo and Path(chosen_vo).exists():
            vo_idx = n
            cmd.extend(["-i", str(chosen_vo)])
            audio_map = ["-map", f"{vo_idx}:a", "-c:a", "aac", "-shortest"]
        elif item.get("bgm") and Path(item["bgm"]).exists():
            bgm_idx = n
            cmd.extend(["-i", str(item["bgm"])])
            audio_map = ["-map", f"{bgm_idx}:a", "-c:a", "aac", "-shortest"]

        cmd.extend([
            "-filter_complex", ";".join(filter_parts),
            "-map", "[vout]",
            *audio_map,
            "-c:v", "libx264", "-preset", "fast", "-crf", "21",
            "-pix_fmt", "yuv420p",
            str(out_path),
        ])

        print(f"⚙️ 正在渲染：{out_path.name}（TTS={'开' if auto_vo_path else '无'}, 字幕={'开' if (burn_subtitles and ass_path) else '关'}）...")
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print(f"❌ 渲染失败 {out_path.name}：\n{res.stderr[-400:]}")
            raise RuntimeError(f"FFmpeg 渲染失败: {res.stderr[-300:]}")
        print(f"✅ 渲染完成：{out_path}")


def main():
    parser = argparse.ArgumentParser(description="TASTAKE 4段式模块化批量混剪与去重草稿工具")
    parser.add_argument("--init", action="store_true", help="一键创建标准素材文件夹结构与默认英文 Hook 模板")
    parser.add_argument("--product", choices=PRODUCTS, help="选择产品线：krill_oil / focus_pouch / sleep_gummies")
    parser.add_argument("--count", type=int, default=5, help="本次批量生成条数（默认 5 条）")
    parser.add_argument("--engine", choices=["plan", "jianying", "capcut", "ffmpeg"], default="plan",
                        help="输出模式：plan(仅出防重排期表) / jianying / capcut / ffmpeg")
    parser.add_argument("--draft-dir", help="剪映或 CapCut 本地草稿文件夹路径（使用 jianying/capcut 模式时必填）")
    parser.add_argument("--vo-script", default="", help="可选：英文口播稿，FFmpeg 模式自动生成美式 TTS 配音并烧录同步字幕")
    parser.add_argument("--tts-voice", default="en-US-AriaNeural", help="英文配音音色（默认 en-US-AriaNeural，可选 female_energetic/female_warm/male_punchy/male_calm/elevenlabs）")
    parser.add_argument("--no-subtitles", action="store_true", help="关闭 FFmpeg 模式自动烧录 TikTok 风格字幕")
    parser.add_argument("--demo-if-empty", action="store_true", help="若素材目录为空则自动生成占位测试素材")
    parser.add_argument("--seed", type=int, help="可选随机种子，方便复现")
    args = parser.parse_args()

    if args.init:
        init_workspace()
        return

    if not args.product:
        parser.error("请指定 --product（krill_oil / focus_pouch / sleep_gummies），或先运行 --init 初始化目录。")

    if args.engine in {"jianying", "capcut"} and not args.draft_dir:
        parser.error(f"使用 --engine {args.engine} 时必须传入 --draft-dir 指定本地草稿目录！")

    combos = build_unique_combos(args.product, args.count, args.seed, demo_if_empty=args.demo_if_empty)

    # 保存本次批次排期表（无论哪种引擎都留存一份，方便运营追踪每个账号发了哪条）
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    plan_csv = ROOT_DIR / "output" / f"batch_plan_{args.product}_{ts}.csv"
    plan_csv.parent.mkdir(parents=True, exist_ok=True)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    records = []
    for item in combos:
        records.append({
            "created_at": now_str,
            "video_id": item["video_id"],
            "product": item["product"],
            "signature": item["signature"],
            "hook_clip": item["clips"][0].name,
            "pain_clip": item["clips"][1].name,
            "product_clip": item["clips"][2].name,
            "cta_clip": item["clips"][3].name,
            "vo_clip": item["vo"].name if item["vo"] else "",
            "bgm_clip": item["bgm"].name if item["bgm"] else "",
            "hook_text": item["hook_text"],
            "speed": item["speed"],
            "engine": args.engine,
        })

    if args.engine in {"jianying", "capcut"}:
        export_jianying_or_capcut(combos, args.engine, args.draft_dir)
    elif args.engine == "ffmpeg":
        export_ffmpeg(
            combos,
            vo_script=args.vo_script,
            tts_voice=args.tts_voice,
            burn_subtitles=not args.no_subtitles,
        )

    # 写入本次排期表 & 永久防重库
    with plan_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0].keys()))
        writer.writeheader()
        writer.writerows(records)

    append_used_log(ROOT_DIR / "logs" / "used_combos.csv", records)

    print("\n" + "=" * 55)
    print(f"🎉 成功生成 {len(records)} 条不重复 [{args.product}] 任务（模式：{args.engine}）")
    print(f"📄 本次剪辑与分发排期表：{plan_csv}")
    print(f"🔒 已自动写入历史去重库：{ROOT_DIR / 'logs' / 'used_combos.csv'}")


if __name__ == "__main__":
    main()
