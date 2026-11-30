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
import re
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
AI_HOOK_DIR = "01_AI_Hook"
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
    """初始化 TASTAKE 标准 4 段式模块化素材目录结构（含 AI 钩子独占库 01_AI_Hook）"""
    assets_root = ROOT_DIR / "assets"
    for product in PRODUCTS:
        for sub in [AI_HOOK_DIR] + STAGES + AUDIO_DIRS:
            (assets_root / product / sub).mkdir(parents=True, exist_ok=True)
        hooks_file = assets_root / product / "hooks.txt"
        if not hooks_file.exists():
            hooks_file.write_text("\n".join(DEFAULT_HOOKS[product]) + "\n", encoding="utf-8")

    (ROOT_DIR / "output").mkdir(parents=True, exist_ok=True)
    (ROOT_DIR / "logs").mkdir(parents=True, exist_ok=True)
    print(f"✅ 已完成素材库目录初始化：{assets_root}")
    print("请将实拍/AI 素材分别放入：")
    for product in PRODUCTS:
        print(f"  - assets/{product}/01_AI_Hook（AI 专属开头钩子，每条仅用 1 次绝不重复）")
        print(f"  - assets/{product}/01_Hook ~ 04_CTA（实拍分段）, 05_VO（配音）, 06_BGM（背景音乐）")


def list_media(folder: Path, exts: set[str]) -> list[Path]:
    if not folder.exists():
        return []
    return sorted([p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts])


def load_hooks(product_dir: Path) -> list[str]:
    hooks_file = product_dir / "hooks.txt"
    if not hooks_file.exists():
        return [""]
    lines = [line.strip() for line in hooks_file.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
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


def load_usage_history(log_file: Path, product: str, recent_window: int = 6) -> dict:
    """加载历史去重记录：全量组合签名 + 单片段使用频次 + 已消耗 AI 钩子 + 最近 N 条画面集合"""
    history = {
        "used_sigs": set(),
        "clip_counts": {},
        "used_hooks_ever": set(),
        "recent_clip_sets": [],
        "product_total": 0,
    }
    if not log_file.exists():
        return history

    product_rows: list[dict] = []
    with log_file.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("signature"):
                history["used_sigs"].add(row["signature"])
            if row.get("product") == product:
                product_rows.append(row)

    history["product_total"] = len(product_rows)
    for row in product_rows:
        hk = (row.get("hook_clip") or "").strip()
        if hk:
            history["used_hooks_ever"].add(hk)
        for col in ("hook_clip", "pain_clip", "product_clip", "cta_clip"):
            name = (row.get(col) or "").strip()
            if name:
                history["clip_counts"][name] = history["clip_counts"].get(name, 0) + 1

    if recent_window > 0:
        for row in product_rows[-recent_window:]:
            clip_set = {
                (row.get(col) or "").strip()
                for col in ("hook_clip", "pain_clip", "product_clip", "cta_clip")
                if (row.get(col) or "").strip()
            }
            if clip_set:
                history["recent_clip_sets"].append(clip_set)

    return history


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


def _extract_source_take_num(filename: str) -> int | None:
    """提取原片编号（如 IMG_0739 -> 739），用于避免同一条视频里拼入相邻连拍的雷同镜头"""
    m = re.search(r"IMG_(\d+)", filename, re.IGNORECASE)
    return int(m.group(1)) if m else None


def _has_same_or_adjacent_take(clips: tuple[Path, ...] | list[Path]) -> bool:
    """检查一组镜头里是否存在同源原片或相邻连拍编号（例如 IMG_0739 与 IMG_0740）"""
    nums: list[int] = []
    stems: set[str] = set()
    for p in clips:
        base = re.sub(r"_t\d+s$", "", p.stem)
        if base in stems:
            return True
        stems.add(base)
        n = _extract_source_take_num(p.name)
        if n is not None:
            if any(abs(n - prev) <= 1 for prev in nums):
                return True
            nums.append(n)
    return False


SCENE_TAG_RE = re.compile(r"\b(S\d{2}_[A-Za-z]+)", re.IGNORECASE)


def _extract_scene_tag(filename: str) -> str:
    """提取标准场景标签前缀（如 S01_Kitchen_xxx.mp4 -> s01_kitchen），用于 AI 开头与实拍同场景无缝衔接"""
    m = SCENE_TAG_RE.search(filename)
    return m.group(1).lower() if m else ""


def _scene_match_tier(filename: str, target_scene: str) -> int:
    """
    场景衔接优先级（越小越优先）：
      0 = 与 AI 开头同场景（如 S01_Kitchen 配 S01_Kitchen）
      1 = 万能百搭微距特写（S06_Macro）或未标注场景的老素材
      2 = 明显冲突的其他场景（如厨房 AI 避免跳切到 S05_Bedside 床头夜景）
    """
    if not target_scene:
        return 0
    tgt = target_scene.lower().strip()
    tag = _extract_scene_tag(filename)
    if tag == tgt:
        return 0
    if tag in ("", "s06_macro"):
        return 1
    return 2


def build_unique_combos(
    product: str,
    count: int,
    seed: int | None = None,
    demo_if_empty: bool = False,
    max_overlap: int = 1,
    prefer_ai_hook: bool = True,
    recent_window: int = 6,
    scene_tag: str = "",
) -> list[dict]:
    """
    强防同质化混剪组合引擎 v2.0：
      1. 优先独占消耗 assets/<product>/01_AI_Hook/ 里的 AI 开头钩子（每条仅用 1 次，永不复用）；
      2. 自动统计全量历史频次，始终优先抽取“从未用过 / 使用次数最少”的实拍镜头；
      3. 强约束 --max-overlap（默认 <=1，严格模式 =0），保证同批次及最近 N 条视频画面不撞车！
    """
    if seed is not None:
        random.seed(seed)

    if demo_if_empty:
        ensure_demo_assets_if_empty(product)

    product_dir = ROOT_DIR / "assets" / product
    log_file = ROOT_DIR / "logs" / "used_combos.csv"
    history = load_usage_history(log_file, product, recent_window=recent_window)
    used_sigs: set[str] = history["used_sigs"]
    clip_counts: dict[str, int] = dict(history["clip_counts"])
    used_hooks_ever: set[str] = history["used_hooks_ever"]
    recent_clip_sets: list[set[str]] = list(history["recent_clip_sets"])
    product_total: int = history["product_total"]

    ai_hook_dir = product_dir / AI_HOOK_DIR
    all_ai_hooks = list_media(ai_hook_dir, VIDEO_EXTS) if prefer_ai_hook else []
    unused_ai_hooks = [p for p in all_ai_hooks if p.name not in used_hooks_ever]
    random.shuffle(unused_ai_hooks)

    stage_files: dict[str, list[Path]] = {}
    for stage in STAGES:
        files = list_media(product_dir / stage, VIDEO_EXTS)
        if stage == "01_Hook" and not files and unused_ai_hooks:
            stage_files[stage] = []
            continue
        if not files:
            raise FileNotFoundError(
                f"缺少素材：请在 {product_dir / stage} 放入至少 1 个视频文件（.mp4/.mov）！"
            )
        stage_files[stage] = files

    vo_files = list_media(product_dir / "05_VO", AUDIO_EXTS)
    bgm_files = list_media(product_dir / "06_BGM", AUDIO_EXTS)
    hooks = load_hooks(product_dir)

    selected: list[dict] = []
    batch_sigs: set[str] = set()
    batch_clip_sets: list[set[str]] = []
    batch_clip_counts: dict[str, int] = {}
    batch_hooks_used: set[str] = set()
    date_tag = datetime.now().strftime("%Y%m%d_%H%M%S")

    for idx in range(1, count + 1):
        # 1. 决定 Hook 候选列表：有未使用 AI 钩子时优先 1 对 1 独占消耗（若指定 --scene 则优先同场景钩子）
        using_ai_hook = False
        if prefer_ai_hook and unused_ai_hooks:
            hook_candidates = sorted(
                unused_ai_hooks,
                key=lambda p: (_scene_match_tier(p.name, scene_tag), random.random()),
            )[:12]
            using_ai_hook = True
        else:
            hook_candidates = sorted(
                stage_files["01_Hook"],
                key=lambda p: (
                    _scene_match_tier(p.name, scene_tag),
                    1 if p.name in batch_hooks_used else 0,
                    clip_counts.get(p.name, 0) + batch_clip_counts.get(p.name, 0),
                    random.random(),
                ),
            )[:16]

        # 自动从首个候选 Hook 文件名识别场景标签（如 S01_Kitchen_AIHOOK_xxx.mp4），除非显式传了 --scene
        effective_scene = scene_tag.strip() or (_extract_scene_tag(hook_candidates[0].name) if hook_candidates else "")

        # 2. 其余 3 段按“同场景 > 万能微距 > 从未用过 > 历史最少使用”排序，解决 AI 与实拍割裂感
        def _rank_stage(stage_name: str) -> list[Path]:
            return sorted(
                stage_files[stage_name],
                key=lambda p: (
                    _scene_match_tier(p.name, effective_scene),
                    batch_clip_counts.get(p.name, 0),
                    clip_counts.get(p.name, 0),
                    random.random(),
                ),
            )[:16]

        pain_cands = _rank_stage("02_Pain")
        prod_cands = _rank_stage("03_Product")
        cta_cands = _rank_stage("04_CTA")

        best_choice = None
        best_score = None

        for h in hook_candidates:
            # 若实拍 Hook 充足，强制同批次不重复开头
            if not using_ai_hook and h.name in batch_hooks_used and len(stage_files["01_Hook"]) >= idx:
                continue
            for p in pain_cands:
                for pr in prod_cands:
                    for c in cta_cands:
                        combo = (h, p, pr, c)
                        sig_raw = "|".join(x.name for x in combo)
                        sig = hashlib.md5(f"{product}:{sig_raw}".encode("utf-8")).hexdigest()[:12]
                        if sig in used_sigs or sig in batch_sigs:
                            continue

                        cand_set = {x.name for x in combo}
                        batch_max_ov = max((len(cand_set & s) for s in batch_clip_sets), default=0)
                        recent_max_ov = max((len(cand_set & s) for s in recent_clip_sets), default=0)

                        if batch_max_ov > max_overlap or recent_max_ov > max_overlap:
                            continue

                        adj_penalty = 1 if _has_same_or_adjacent_take(combo) else 0
                        scene_penalty = sum(_scene_match_tier(x.name, effective_scene) for x in combo[1:])
                        score = (
                            batch_max_ov,
                            recent_max_ov,
                            scene_penalty,
                            adj_penalty,
                            sum(batch_clip_counts.get(x.name, 0) for x in combo),
                            sum(clip_counts.get(x.name, 0) for x in combo),
                            random.random(),
                        )
                        if best_score is None or score < best_score:
                            best_score = score
                            best_choice = (sig, combo, batch_max_ov, recent_max_ov)
                            # 命中“零重叠 + 同场景无缝衔接 + 无相邻连拍 + 全新未用镜头”直接锁定
                            if score[:6] == (0, 0, 0, 0, 0, 0):
                                break
                    if best_score is not None and best_score[:6] == (0, 0, 0, 0, 0, 0):
                        break
                if best_score is not None and best_score[:6] == (0, 0, 0, 0, 0, 0):
                    break
            if best_score is not None and best_score[:6] == (0, 0, 0, 0, 0, 0):
                break

        if best_choice is None:
            break

        sig, (h, p, pr, c), b_ov, r_ov = best_choice
        if using_ai_hook and h in unused_ai_hooks:
            unused_ai_hooks.remove(h)
        batch_sigs.add(sig)
        batch_hooks_used.add(h.name)
        cand_set = {h.name, p.name, pr.name, c.name}
        batch_clip_sets.append(cand_set)
        for clip_obj in (h, p, pr, c):
            batch_clip_counts[clip_obj.name] = batch_clip_counts.get(clip_obj.name, 0) + 1

        vo = random.choice(vo_files) if vo_files else None
        bgm = random.choice(bgm_files) if bgm_files else None
        hook_text = hooks[(product_total + idx - 1) % len(hooks)]
        speed = round(random.uniform(1.01, 1.05), 2)
        theme_idx = (product_total + idx - 1) % 3

        selected.append({
            "video_id": f"TASTAKE_{product}_{date_tag}_{idx:02d}",
            "product": product,
            "signature": sig,
            "clips": [h, p, pr, c],
            "vo": vo,
            "bgm": bgm,
            "hook_text": hook_text,
            "speed": speed,
            "theme_idx": theme_idx,
            "is_ai_hook": using_ai_hook,
            "scene_tag": effective_scene,
            "overlap_batch": b_ov,
            "overlap_recent": r_ov,
        })

    if not selected:
        pool_summary = ", ".join(f"{st}={len(stage_files[st])}" for st in STAGES)
        raise RuntimeError(
            f"产品 [{product}] 在防同质化门槛 (max_overlap={max_overlap}) 下已无可用新组合！\n"
            f"当前各段素材量：01_AI_Hook(未用)={len(unused_ai_hooks)}, {pool_summary}。\n"
            f"建议：1) 运行 scripts/auto_slice_pool.py 从实拍原片扩充更多不重复片段；"
            f"2) 往 assets/{product}/01_AI_Hook 放入新的 AI 开头钩子；"
            f"3) 或临时调高 --max-overlap 1。"
        )

    if len(selected) < count:
        print(
            f"⚠️ 防同质化保护已生效：当前仅剩 {len(selected)} 组满足 max_overlap<={max_overlap} "
            f"的差异化组合（少于请求的 {count} 组）。如需继续批量出片，请运行 auto_slice_pool.py 扩充新镜头！"
        )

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


def _probe_video_meta(clip_path: Path) -> tuple[float, bool]:
    """探测视频时长（秒）及是否含音轨（用于无缝保留 AI 钩子原生口播与环境音）"""
    dur = 4.5
    has_audio = False
    if not shutil.which("ffprobe"):
        return dur, has_audio
    r_dur = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(clip_path)],
        capture_output=True, text=True,
    )
    try:
        dur = max(1.0, float(r_dur.stdout.strip()))
    except Exception:
        pass
    r_aud = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(clip_path)],
        capture_output=True, text=True,
    )
    has_audio = "audio" in (r_aud.stdout or "").lower()
    return dur, has_audio


def export_ffmpeg(
    combos: list[dict],
    vo_script: str = "",
    tts_voice: str = "en-US-AriaNeural",
    burn_subtitles: bool = True,
    keep_hook_audio: bool = False,
    hook_banner_override: str = "",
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

        # 若开启 keep_hook_audio 且第 1 段钩子自带原生音轨，则完整保留 AI 素人原声，再从第 2 段切入 TTS 产品介绍！
        hook_dur, hook_has_audio = _probe_video_meta(item["clips"][0])
        use_native_hook_audio = bool(keep_hook_audio and hook_has_audio and len(item["clips"]) >= 2)
        effective_hook_text = hook_banner_override.strip() or item.get("hook_text", "")

        # 自动生成英文 TTS 配音 + TikTok 安全区 ASS 字幕 + 15秒快切防循环分镜
        auto_vo_path: Path | None = None
        ass_path: Path | None = None
        semantic_cuts: list[float] = []
        render_clips: list[Path] = list(item["clips"])
        if vo_script.strip() or burn_subtitles:
            try:
                tts_clip_cnt = (len(render_clips) - 1) if use_native_hook_audio else len(render_clips)
                auto_vo_path, ass_path, body_cuts = tts_subtitle.generate_vo_and_subtitles(
                    vo_script=vo_script.strip(),
                    hook_text=effective_hook_text,
                    out_dir=tmp_dir,
                    stem=item["video_id"],
                    voice=tts_voice,
                    clip_count=tts_clip_cnt,
                    theme_idx=item.get("theme_idx", 0),
                    subtitle_offset=hook_dur if use_native_hook_audio else 0.0,
                    hook_duration=min(hook_dur, 3.8) if use_native_hook_audio else 3.2,
                )
                # 若任意一段实拍切分时长 > 3.6s，则自动从素材库补抽全新不相邻实拍镜头快切，彻底禁止原地循环！
                if auto_vo_path and auto_vo_path.exists():
                    vo_dur, _ = _probe_video_meta(auto_vo_path)
                    desired_body_cnt = max(tts_clip_cnt, int(vo_dur // 3.0) + 1)
                    if desired_body_cnt > tts_clip_cnt:
                        prod_dir = ROOT_DIR / "assets" / item["product"]
                        pool_extra = []
                        for st in ("03_Product", "02_Pain", "04_CTA", "01_Hook"):
                            pool_extra.extend(list_media(prod_dir / st, VIDEO_EXTS))
                        cur_scene = item.get("scene_tag", "")
                        pool_extra.sort(key=lambda p: (_scene_match_tier(p.name, cur_scene), random.random()))
                        for extra_clip in pool_extra:
                            if len(render_clips) >= (desired_body_cnt + (1 if use_native_hook_audio else 0)):
                                break
                            if any(extra_clip.name == rc.name for rc in render_clips):
                                continue
                            if _has_same_or_adjacent_take(render_clips + [extra_clip]):
                                continue
                            render_clips.append(extra_clip)
                        new_body_cnt = (len(render_clips) - 1) if use_native_hook_audio else len(render_clips)
                        if new_body_cnt != tts_clip_cnt:
                            # 按新的快切镜头数重算语义切点，确保每段实拍严格在 2.0~3.5 秒内绝不循环
                            step_sec = round(vo_dur / new_body_cnt, 2)
                            body_cuts = [max(1.5, step_sec) for _ in range(new_body_cnt)]

                if use_native_hook_audio and len(body_cuts) == len(render_clips) - 1:
                    semantic_cuts = [round(hook_dur, 2)] + body_cuts
                else:
                    semantic_cuts = body_cuts
            except Exception as exc:
                print(f"⚠️ TTS/字幕生成回退（将继续渲染画面）：{exc}")

        inputs = []
        filter_parts = []
        concat_streams = []
        for idx, clip in enumerate(render_clips):
            clip_real_dur, _ = _probe_video_meta(clip)
            if idx == 0 and use_native_hook_audio:
                # AI 原生音画钩子保持 1.0x 原速，绝不破坏口型同步
                inputs.extend(["-t", f"{hook_dur:.2f}", "-i", str(clip)])
                speed_expr = "setpts=PTS-STARTPTS"
                cur_zoom = 1.0
            elif len(semantic_cuts) == len(render_clips):
                # 严禁 -stream_loop -1 导致画面重复循环！每段实拍最多只播 1 遍，严控在真实片长内
                target_sec = min(semantic_cuts[idx], max(1.2, clip_real_dur - 0.1))
                inputs.extend(["-t", f"{target_sec:.2f}", "-i", str(clip)])
                speed_expr = "setpts=PTS-STARTPTS"
                cur_zoom = zoom
            else:
                target_sec = min(3.2, max(1.2, clip_real_dur - 0.1))
                inputs.extend(["-t", f"{target_sec:.2f}", "-i", str(clip)])
                speed_expr = f"setpts=PTS/{speed}"
                cur_zoom = zoom

            w_zoom = int(1080 * cur_zoom)
            h_zoom = int(1920 * cur_zoom)
            eq_part = "" if (idx == 0 and use_native_hook_audio) else f"eq=brightness={brightness}:saturation={saturation},"
            filter_parts.append(
                f"[{idx}:v]scale={w_zoom}:{h_zoom}:force_original_aspect_ratio=increase,"
                f"crop=1080:1920,setsar=1,fps=30,"
                f"{eq_part}"
                f"{speed_expr}[v{idx}]"
            )
            concat_streams.append(f"[v{idx}]")

        n = len(render_clips)
        if burn_subtitles and ass_path and ass_path.exists():
            escaped_ass = _escape_ffmpeg_ass_path(ass_path)
            filter_parts.append(f"{''.join(concat_streams)}concat=n={n}:v=1:a=0[vcat]")
            filter_parts.append(f"[vcat]ass='{escaped_ass}'[vout]")
        else:
            filter_parts.append(f"{''.join(concat_streams)}concat=n={n}:v=1:a=0[vout]")

        cmd = ["ffmpeg", "-y", *inputs]
        audio_map = []
        chosen_vo = auto_vo_path or item.get("vo")
        if use_native_hook_audio and chosen_vo and Path(chosen_vo).exists():
            vo_idx = n
            cmd.extend(["-i", str(chosen_vo)])
            filter_parts.append(
                f"[0:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{hook_dur:.2f},"
                f"asetpts=PTS-STARTPTS,loudnorm=I=-14:TP=-1.5:LRA=11[ahook]"
            )
            filter_parts.append(
                f"[{vo_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
                f"asetpts=PTS-STARTPTS,loudnorm=I=-14:TP=-1.5:LRA=11[avo]"
            )
            filter_parts.append("[ahook][avo]concat=n=2:v=0:a=1[aout]")
            audio_map = ["-map", "[aout]", "-c:a", "aac", "-shortest"]
        elif use_native_hook_audio:
            audio_map = ["-map", "0:a", "-c:a", "aac", "-shortest"]
        elif chosen_vo and Path(chosen_vo).exists():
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

        hook_tag = "AI独占钩子" if item.get("is_ai_hook") else "实拍钩子"
        clip_names = " -> ".join(c.name for c in render_clips)
        print(
            f"⚙️ 正在渲染：{out_path.name}（{hook_tag} | 共{len(render_clips)}段快切不循环 | 字幕配色#{item.get('theme_idx', 0)} | "
            f"重叠度: 本批={item.get('overlap_batch', 0)}/近历史={item.get('overlap_recent', 0)}）\n"
            f"   🎞️ 镜头清单：{clip_names}"
        )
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
    parser.add_argument("--keep-hook-audio", action="store_true", help="保留第 1 段 AI 钩子原生人声与环境音，从第 2 段实拍无缝切入英文 TTS 产品介绍")
    parser.add_argument("--hook-banner", default="", help="可选：自定义前 3~4 秒顶部英文大字报标题")
    parser.add_argument("--scene", default="", help="可选：场景标签锁定（如 S01_Kitchen / S02_Office / S03_Mall / S05_Bedside），强制 AI 开头只衔接同场景与微距实拍")
    parser.add_argument("--max-overlap", type=int, default=1, help="强防同质化阈值：与同批次及最近6条视频最多允许重叠的片段数（默认 1，填 0 为绝对零重叠）")
    parser.add_argument("--strict-zero-overlap", action="store_true", help="开启最高级别防同质化（等价于 --max-overlap 0，每条视频 4 段镜头完全不同）")
    parser.add_argument("--no-ai-hook", action="store_true", help="不使用 01_AI_Hook 独占池，仅从 01_Hook 实拍库抽取开头")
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

    effective_max_overlap = 0 if args.strict_zero_overlap else max(0, args.max_overlap)
    combos = build_unique_combos(
        args.product,
        args.count,
        args.seed,
        demo_if_empty=args.demo_if_empty,
        max_overlap=effective_max_overlap,
        prefer_ai_hook=not args.no_ai_hook,
        scene_tag=args.scene,
    )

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
            keep_hook_audio=args.keep_hook_audio,
            hook_banner_override=args.hook_banner,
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
