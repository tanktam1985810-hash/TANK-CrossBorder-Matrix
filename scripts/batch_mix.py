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
import json
import random
import re
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

# 引入同目录的合规检测器，确保批量标题/字幕零红线词
SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))
import compliance_checker  # noqa: E402
import env_bootstrap  # noqa: E402
import tts_subtitle  # noqa: E402

env_bootstrap.ensure_ffmpeg_in_path()

PRODUCTS_CONFIG_FILE = ROOT_DIR / "products_config.json"
DEFAULT_PRODUCTS = ["krill_oil", "focus_pouch", "sleep_gummies"]
CREATOR_HOOK_DIR = "01_Creator_Hook"
AI_HOOK_DIR = "01_AI_Hook"
STAGES = ["01_Hook", "02_Pain", "03_Product", "04_CTA"]
META_EXTRA_STAGES = ["05_Proof", "06_Offer"]
AUDIO_DIRS = ["05_VO", "06_BGM"]
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac"}
ASPECT_MAP = {
    "9:16": (1080, 1920),  # TikTok / IG Reels / FB Reels / YouTube Shorts
    "4:5": (1080, 1350),   # Meta Feed 信息流黄金竖图比例
    "1:1": (1080, 1080),   # Meta 通用方图比例
    "16:9": (1920, 1080),  # YouTube 横屏 1080p 标准画幅
}


def load_products_config() -> dict:
    """从根目录 products_config.json 动态加载全品类 SKU 配置（支持保健品 / 健康智能 / 数码随时加品）"""
    if PRODUCTS_CONFIG_FILE.exists():
        try:
            data = json.loads(PRODUCTS_CONFIG_FILE.read_text(encoding="utf-8-sig"))
            if isinstance(data.get("products"), dict):
                return data["products"]
        except Exception as exc:
            print(f"⚠️ 读取 products_config.json 失败，使用内置默认配置：{exc}")
    return {p: {"name": p, "category": "supplements", "default_channel": "tiktok_shop"} for p in DEFAULT_PRODUCTS}


def get_product_meta(product: str) -> dict:
    cfg = load_products_config()
    return cfg.get(product, {
        "name": product,
        "category": "digital_tech",
        "default_channel": "meta_dtc",
        "default_hooks": [f"Why everyone is switching to {product.replace('_', ' ')}"],
    })


PRODUCTS = list(load_products_config().keys())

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


def init_workspace(extra_products: list[str] | None = None):
    """初始化全渠道多品类模块化素材目录结构（含达人授权库 01_Creator_Hook、AI 钩子库 01_AI_Hook 及 Meta 长广告分段）"""
    assets_root = ROOT_DIR / "assets"
    cfg = load_products_config()
    all_prods = list(dict.fromkeys(list(cfg.keys()) + (extra_products or [])))

    for product in all_prods:
        for sub in [CREATOR_HOOK_DIR, AI_HOOK_DIR] + STAGES + META_EXTRA_STAGES + AUDIO_DIRS:
            (assets_root / product / sub).mkdir(parents=True, exist_ok=True)
        hooks_file = assets_root / product / "hooks.txt"
        if not hooks_file.exists():
            hooks = cfg.get(product, {}).get("default_hooks") or DEFAULT_HOOKS.get(product) or [f"Upgrade your daily routine with {product}"]
            hooks_file.write_text("\n".join(hooks) + "\n", encoding="utf-8")

    (ROOT_DIR / "output").mkdir(parents=True, exist_ok=True)
    (ROOT_DIR / "logs").mkdir(parents=True, exist_ok=True)

    # 初始化达人授权台账（防止 Meta 投流误用已过授权期的达人肖像！）
    rights_csv = ROOT_DIR / "logs" / "creator_rights.csv"
    if not rights_csv.exists():
        with rights_csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["clip_filename", "creator_handle", "product", "authorized_channels", "expires_on", "spark_or_whitelisting_code", "notes"])
            writer.writerow(["EXAMPLE_creator_sarah_01.mp4", "@sarah.wellness", "krill_oil", "tiktok_shop+meta_dtc", "2027-06-30", "PASTE_CODE_HERE", "示例行：达人授权到期前自动放行，过期将红牌拦截"])

    print(f"✅ 已完成多品类素材库目录初始化：{assets_root}")
    print(f"📋 达人授权台账已就绪：{rights_csv}")
    for product in all_prods:
        cat = cfg.get(product, {}).get("category", "custom")
        print(f"  - assets/{product}/ [{cat}]: 01_Creator_Hook（达人授权）| 01_AI_Hook（AI独占）| 01_Hook~04_CTA | 05_Proof / 06_Offer（Meta长广告）")


def check_creator_clip_rights(clip_name: str, channel: str = "meta_dtc") -> tuple[bool, str]:
    """核验达人素材是否在授权有效期内（未登记在台账里则默认放行并给出提醒，已过期则拦截！）"""
    rights_csv = ROOT_DIR / "logs" / "creator_rights.csv"
    if not rights_csv.exists():
        return True, ""
    today = date.today()
    with rights_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if (row.get("clip_filename") or "").strip() == clip_name:
                exp_str = (row.get("expires_on") or "").strip()
                channels = (row.get("authorized_channels") or "").lower()
                if channel and channels and channel not in channels and "all" not in channels:
                    return False, f"达人素材 [{clip_name}] 仅授权给 [{channels}]，未授权用于 [{channel}]！"
                if exp_str:
                    try:
                        exp_date = date.fromisoformat(exp_str)
                        if exp_date < today:
                            return False, f"达人素材 [{clip_name}] 授权已于 {exp_str} 过期，严禁投流使用！"
                    except ValueError:
                        pass
                return True, f"达人授权有效（{row.get('creator_handle', '')}，有效期至 {exp_str}）"
    return True, ""


def list_media(folder: Path, exts: set[str]) -> list[Path]:
    if not folder.exists():
        return []
    return sorted([p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts])


def load_hooks(product_dir: Path, category: str = "supplements", channel: str = "tiktok_shop") -> list[str]:
    hooks_file = product_dir / "hooks.txt"
    if not hooks_file.exists():
        return [""]
    lines = [line.strip() for line in hooks_file.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    safe_lines = []
    for line in lines:
        findings = compliance_checker.check_text(line, category=category, channel=channel)
        fatal = [f for f in findings if "致命" in f["level"]]
        if fatal:
            print(f"🚫 已自动拦截高危违规大字报标题 [{category}/{channel}]: \"{line}\" -> {fatal[0]['reason']}")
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


def purge_demo_assets(product: str) -> int:
    """只要该产品已有任意真实视频素材，立刻清理旧的纯色 DEMO_*.mp4 占位片，绝不污染真实成片！"""
    product_dir = ROOT_DIR / "assets" / product
    removed = 0
    for stage in STAGES:
        stage_dir = product_dir / stage
        if not stage_dir.exists():
            continue
        for p in stage_dir.glob("DEMO_*.mp4"):
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def _list_all_real_clips(product_dir: Path) -> list[Path]:
    all_stages = (*STAGES, "05_Proof", "06_Offer", AI_HOOK_DIR, CREATOR_HOOK_DIR)
    clips: list[Path] = []
    for st in all_stages:
        for p in list_media(product_dir / st, VIDEO_EXTS):
            if not p.name.startswith("DEMO_"):
                clips.append(p)
    return clips


def ensure_demo_assets_if_empty(product: str) -> bool:
    """仅当该产品下完全没有任何真实视频素材时，才生成 4 段 4s 占位视频以便首次演示跑通"""
    product_dir = ROOT_DIR / "assets" / product
    if _list_all_real_clips(product_dir):
        purge_demo_assets(product)
        return False

    seeded = False
    colors = {
        "01_Hook": "0x1e293b",
        "02_Pain": "0x0f172a",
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
                "-f", "lavfi", "-i", f"color=c={colors[stage]}:s=1080x1920:d=4",
                "-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an",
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
    hook_source: str = "auto",
    ad_format: str = "tiktok_15s",
    category: str = "",
    channel: str = "",
    auto_relax: bool = True,
) -> list[dict]:
    """
    全渠道多品类防同质化组合引擎 v3.1：
      1. 支持保健品 / 健康智能 / 数码任意 SKU（通过 products_config.json 动态加载）；
      2. 支持达人授权真人开头（01_Creator_Hook + 授权到期拦截）与 AI 独占开头（01_AI_Hook）；
      3. 只要产品存在真实实拍视频，自动清除旧纯色 DEMO 占位片，并自动跨阶段借调补齐空目录；
      4. 场景标签自动匹配（--scene）+ 强防同质化（--max-overlap 0/1）+ 少素材测试自动平滑放宽！
    """
    if seed is not None:
        random.seed(seed)

    meta = get_product_meta(product)
    eff_category = category.strip() or meta.get("category", "supplements")
    eff_channel = channel.strip() or ("meta_dtc" if ad_format == "meta_long" else meta.get("default_channel", "tiktok_shop"))

    product_dir = ROOT_DIR / "assets" / product
    all_real_clips = _list_all_real_clips(product_dir)
    if all_real_clips:
        purge_demo_assets(product)
    elif demo_if_empty:
        ensure_demo_assets_if_empty(product)

    log_file = ROOT_DIR / "logs" / "used_combos.csv"
    history = load_usage_history(log_file, product, recent_window=recent_window)
    used_sigs: set[str] = history["used_sigs"]
    clip_counts: dict[str, int] = dict(history["clip_counts"])
    used_hooks_ever: set[str] = history["used_hooks_ever"]
    recent_clip_sets: list[set[str]] = list(history["recent_clip_sets"])
    product_total: int = history["product_total"]

    # 达人授权池（自动校验 creator_rights.csv 到期时间与渠道授权！）
    creator_hook_dir = product_dir / CREATOR_HOOK_DIR
    valid_creator_hooks: list[Path] = []
    if hook_source in {"auto", "creator"}:
        for p in list_media(creator_hook_dir, VIDEO_EXTS):
            ok_rights, msg_rights = check_creator_clip_rights(p.name, channel=eff_channel)
            if not ok_rights:
                print(f"🚫 {msg_rights}")
                continue
            valid_creator_hooks.append(p)
        random.shuffle(valid_creator_hooks)

    ai_hook_dir = product_dir / AI_HOOK_DIR
    all_ai_hooks = list_media(ai_hook_dir, VIDEO_EXTS) if (prefer_ai_hook and hook_source in {"auto", "ai"}) else []
    unused_ai_hooks = [p for p in all_ai_hooks if p.name not in used_hooks_ever]
    random.shuffle(unused_ai_hooks)

    stage_files: dict[str, list[Path]] = {}
    for st_idx, stage in enumerate(STAGES):
        files = list_media(product_dir / stage, VIDEO_EXTS)
        if stage == "01_Hook" and not files and (unused_ai_hooks or valid_creator_hooks):
            stage_files[stage] = []
            continue
        if not files and all_real_clips:
            # 某阶段为空但产品已有其他真实素材时，按旋转偏移借调真实素材，绝不退回纯色占位片！
            shifted = all_real_clips[st_idx % len(all_real_clips):] + all_real_clips[:st_idx % len(all_real_clips)]
            stage_files[stage] = shifted
            continue
        if not files:
            raise FileNotFoundError(
                f"缺少素材：请在 {product_dir / stage} 放入至少 1 个视频文件（.mp4/.mov），或点击工作台「选择本地文件夹自动导入」！"
            )
        stage_files[stage] = files

    proof_files = list_media(product_dir / "05_Proof", VIDEO_EXTS)
    offer_files = list_media(product_dir / "06_Offer", VIDEO_EXTS)

    vo_files = list_media(product_dir / "05_VO", AUDIO_EXTS)
    bgm_files = list_media(product_dir / "06_BGM", AUDIO_EXTS)
    hooks = load_hooks(product_dir, category=eff_category, channel=eff_channel)

    selected: list[dict] = []
    batch_sigs: set[str] = set()
    batch_clip_sets: list[set[str]] = []
    batch_clip_counts: dict[str, int] = {}
    batch_hooks_used: set[str] = set()
    date_tag = datetime.now().strftime("%Y%m%d_%H%M%S")

    for idx in range(1, count + 1):
        # 1. 决定 Hook 候选列表：按 hook_source 优先级选取（creator 达人授权 > ai 独占 > 实拍）
        hook_origin = "real"
        if hook_source == "creator" or (hook_source == "auto" and valid_creator_hooks):
            hook_candidates = sorted(
                valid_creator_hooks,
                key=lambda p: (
                    _scene_match_tier(p.name, scene_tag),
                    1 if p.name in batch_hooks_used else 0,
                    clip_counts.get(p.name, 0) + batch_clip_counts.get(p.name, 0),
                    random.random(),
                ),
            )[:12]
            hook_origin = "creator"
        elif (hook_source == "ai" or (hook_source == "auto" and prefer_ai_hook)) and unused_ai_hooks:
            hook_candidates = sorted(
                unused_ai_hooks,
                key=lambda p: (_scene_match_tier(p.name, scene_tag), random.random()),
            )[:12]
            hook_origin = "ai"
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
            hook_origin = "real"

        using_ai_hook = (hook_origin == "ai")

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

        # 渐进式防重搜索：优先严格遵守 max_overlap 与零重复；若同事仅放了 4~8 段测试素材，开启 auto_relax 后平滑放宽而不是红框报错！
        relax_passes = [(max_overlap, False, True)]
        if auto_relax:
            for ov_lvl in (max(1, max_overlap), 2, 4):
                if (ov_lvl, False, True) not in relax_passes:
                    relax_passes.append((ov_lvl, False, True))
            relax_passes.append((4, True, False))

        for cur_max_ov, allow_dup_sig, prefer_distinct_clips in relax_passes:
            for h in hook_candidates:
                if not using_ai_hook and not allow_dup_sig and h.name in batch_hooks_used and len(stage_files["01_Hook"]) >= idx:
                    continue
                for p in pain_cands:
                    for pr in prod_cands:
                        for c in cta_cands:
                            combo = (h, p, pr, c)
                            cand_set = {x.name for x in combo}
                            # 当产品有多段素材时，优先避免同一条视频里连续重复完全相同的镜头文件
                            if prefer_distinct_clips and len(all_real_clips) >= 4 and len(cand_set) < 4:
                                continue
                            sig_raw = "|".join(x.name for x in combo)
                            sig = hashlib.md5(f"{product}:{sig_raw}".encode("utf-8")).hexdigest()[:12]
                            if not allow_dup_sig and (sig in used_sigs or sig in batch_sigs):
                                continue

                            batch_max_ov = max((len(cand_set & s) for s in batch_clip_sets), default=0)
                            recent_max_ov = max((len(cand_set & s) for s in recent_clip_sets), default=0)

                            if batch_max_ov > cur_max_ov or recent_max_ov > cur_max_ov:
                                continue

                            adj_penalty = 1 if _has_same_or_adjacent_take(combo) else 0
                            dup_in_video_penalty = 4 - len(cand_set)
                            scene_penalty = sum(_scene_match_tier(x.name, effective_scene) for x in combo[1:])
                            score = (
                                dup_in_video_penalty,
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
                                if score[:7] == (0, 0, 0, 0, 0, 0, 0):
                                    break
                        if best_score is not None and best_score[:7] == (0, 0, 0, 0, 0, 0, 0):
                            break
                    if best_score is not None and best_score[:7] == (0, 0, 0, 0, 0, 0, 0):
                        break
                if best_score is not None and best_score[:7] == (0, 0, 0, 0, 0, 0, 0):
                    break
            if best_choice is not None:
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

        # 如果是 Meta 独立站 30-60s 长广告模式（meta_long），自动扩展为 6 段直效结构：Hook -> Pain -> Product -> Proof -> Offer -> CTA
        final_clips = [h, p, pr, c]
        if ad_format == "meta_long":
            chosen_names = {x.name for x in final_clips}
            extra_pool = sorted(
                proof_files + offer_files + stage_files["03_Product"] + stage_files["02_Pain"] + stage_files["04_CTA"],
                key=lambda x: (_scene_match_tier(x.name, effective_scene), clip_counts.get(x.name, 0), random.random()),
            )
            extras: list[Path] = []
            for cand in extra_pool:
                if len(extras) >= 2:
                    break
                if cand.name in chosen_names:
                    continue
                if _has_same_or_adjacent_take(final_clips + extras + [cand]):
                    continue
                extras.append(cand)
                chosen_names.add(cand.name)
            if len(extras) == 2:
                final_clips = [h, p, pr, extras[0], extras[1], c]
            elif len(extras) == 1:
                final_clips = [h, p, pr, extras[0], c]

        vo = random.choice(vo_files) if vo_files else None
        bgm = random.choice(bgm_files) if bgm_files else None
        hook_text = hooks[(product_total + idx - 1) % len(hooks)]
        speed = round(random.uniform(1.01, 1.05), 2)
        theme_idx = (product_total + idx - 1) % 3

        selected.append({
            "video_id": f"TASTAKE_{product}_{date_tag}_{idx:02d}",
            "product": product,
            "signature": sig,
            "clips": final_clips,
            "vo": vo,
            "bgm": bgm,
            "hook_text": hook_text,
            "speed": speed,
            "theme_idx": theme_idx,
            "is_ai_hook": using_ai_hook,
            "hook_origin": hook_origin,
            "ad_format": ad_format,
            "category": eff_category,
            "channel": eff_channel,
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


def export_jianying_or_capcut(combos: list[dict], engine: str, draft_dir: str, aspect: str = "9:16"):
    """调用 pyJianYingDraft / pyCapCut 批量生成可二次编辑的草稿（自适应 9:16 / 4:5 / 16:9 画幅）"""
    out_w, out_h = ASPECT_MAP.get(aspect, (1080, 1920))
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
        # 按所选画幅创建草稿（9:16 / 4:5 / 16:9）
        script = draft_folder.create_draft(draft_name, out_w, out_h, allow_replace=True)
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


def export_talking_head_edit(
    a_roll_path: Path,
    product: str,
    aspect: str = "9:16",
    target_duration: int = 0,
    hook_banner: str = "",
    subtitle_script: str = "",
    burn_subtitles: bool = True,
    scene_tag: str = "",
    demo_if_empty: bool = False,
    variation_idx: int = 1,
) -> dict:
    """
    口播剪辑引擎（Talking-Head A-Roll + 自动穿插产品 B-Roll 切镜）：
      - 完整保留真人口播原声不断流（+ 广电级 loudnorm=-14 LUFS）；
      - 按美区爆款节奏自动穿插产品实拍 B-Roll 画面（如 0~3.5s 真人口播 -> 3.5~6.5s 产品特写 -> 6.5~9.5s 切回口播 -> 9.5~12.5s 产品演示 -> 结尾口播）；
      - 支持 9:16（TikTok/Reels）、4:5（Meta Feed）与 16:9（YouTube 横屏）全画幅输出！
    """
    if not shutil.which("ffmpeg"):
        raise RuntimeError("本机未检测到 FFmpeg，无法执行口播剪辑。")
    if not a_roll_path.exists():
        raise FileNotFoundError(f"口播原片不存在：{a_roll_path}")

    out_w, out_h = ASPECT_MAP.get(aspect, (1080, 1920))
    a_dur, a_has_audio = _probe_video_meta(a_roll_path)
    total_sec = min(a_dur, float(target_duration)) if target_duration > 0 else a_dur
    total_sec = max(3.5, round(total_sec, 2))

    if demo_if_empty:
        ensure_demo_assets_if_empty(product)

    # 收集该产品的实拍 B-Roll 池（避开口播原片本身，按场景标签优先）
    prod_dir = ROOT_DIR / "assets" / product
    b_pool: list[Path] = []
    for st in ("03_Product", "02_Pain", "04_CTA", "05_Proof", "06_Offer", "01_Hook"):
        b_pool.extend(list_media(prod_dir / st, VIDEO_EXTS))
    b_pool = [p for p in b_pool if p.resolve() != a_roll_path.resolve()]
    b_pool.sort(key=lambda p: (_scene_match_tier(p.name, scene_tag), random.random()))

    # 规划 A-Roll 与 B-Roll 穿插时间轴（每段 2.2~3.2 秒，防枯燥）
    # 短口播(<9s)自动压缩切镜步长，确保至少穿插 1 段产品 B-Roll 特写；长口播(>=9s)保持 3.2s 开篇 -> 2.8s 交替 -> A-Roll 收口
    segments: list[tuple[str, float, float, Path]] = []
    t = 0.0
    b_idx = 0
    step_no = 0
    short_mode = total_sec < 9.0
    first_a = min(2.2, round(total_sec * 0.40, 2)) if short_mode else 3.2
    b_step = 2.0 if short_mode else 2.8
    a_step = 2.2 if short_mode else 2.8
    while t < total_sec - 0.35:
        rem = round(total_sec - t, 2)
        if step_no == 0:
            dur = min(first_a, rem)
            segments.append(("A", round(t, 2), round(t + dur, 2), a_roll_path))
        elif b_pool and (step_no % 2 == 1) and (b_idx == 0 or rem > (a_step + 1.0)):
            b_clip = b_pool[b_idx % len(b_pool)]
            b_idx += 1
            b_real, _ = _probe_video_meta(b_clip)
            max_b = min(b_step, round(rem * 0.65, 2) if (short_mode and rem >= 2.2) else rem)
            dur = min(max_b, max(1.0, b_real - 0.1))
            segments.append(("B", round(t, 2), round(t + dur, 2), b_clip))
        else:
            dur = rem if rem <= (a_step + 1.0) else min(a_step, rem)
            segments.append(("A", round(t, 2), round(t + dur, 2), a_roll_path))
        t = round(t + dur, 2)
        step_no += 1

    out_dir = ROOT_DIR / "output" / "rendered_mp4"
    tmp_dir = ROOT_DIR / "output" / "_tts_sub_cache"
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    video_id = f"TANK_talk_{product}_{ts}_{variation_idx:02d}"
    out_path = out_dir / f"{video_id}.mp4"

    # 可选字幕（若提供了口播文案或大字报标题，自动按总时长均匀分布字幕并烧录）
    ass_path: Path | None = None
    if burn_subtitles and (hook_banner.strip() or subtitle_script.strip()):
        cues = []
        if subtitle_script.strip():
            chunks = tts_subtitle._split_script_into_chunks(subtitle_script.strip(), words_per_chunk=6)
            step = total_sec / max(1, len(chunks))
            cues = [(i * step, (i + 1) * step, ch) for i, ch in enumerate(chunks)]
        ass_path = tmp_dir / f"{video_id}.ass"
        tts_subtitle.build_tiktok_ass(
            ass_path,
            hook_text=hook_banner.strip(),
            subtitle_cues=cues,
            hook_duration=min(3.5, total_sec),
            theme_idx=(variation_idx - 1) % 3,
            play_res_x=out_w,
            play_res_y=out_h,
        )

    # 拼装 FFmpeg：0 号输入永远是 A-Roll（提供连续完整原声 + A-Roll 画面切片），后续输入是各段 B-Roll
    inputs = ["-t", f"{total_sec:.2f}", "-i", str(a_roll_path)]
    b_input_map: dict[int, int] = {}
    next_in_idx = 1
    for i, (kind, st_t, ed_t, path) in enumerate(segments):
        if kind == "B":
            seg_dur = max(0.5, round(ed_t - st_t, 2))
            inputs.extend(["-t", f"{seg_dur:.2f}", "-i", str(path)])
            b_input_map[i] = next_in_idx
            next_in_idx += 1

    filter_parts: list[str] = []
    concat_streams: list[str] = []
    for i, (kind, st_t, ed_t, path) in enumerate(segments):
        if kind == "A":
            filter_parts.append(
                f"[0:v]trim=start={st_t:.2f}:end={ed_t:.2f},setpts=PTS-STARTPTS,"
                f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},setsar=1,fps=30[v{i}]"
            )
        else:
            in_i = b_input_map[i]
            filter_parts.append(
                f"[{in_i}:v]setpts=PTS-STARTPTS,"
                f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},setsar=1,fps=30[v{i}]"
            )
        concat_streams.append(f"[v{i}]")

    n = len(segments)
    if burn_subtitles and ass_path and ass_path.exists():
        escaped_ass = _escape_ffmpeg_ass_path(ass_path)
        filter_parts.append(f"{''.join(concat_streams)}concat=n={n}:v=1:a=0[vcat]")
        filter_parts.append(f"[vcat]ass='{escaped_ass}'[vout]")
    else:
        filter_parts.append(f"{''.join(concat_streams)}concat=n={n}:v=1:a=0[vout]")

    cmd = ["ffmpeg", "-y", *inputs]
    audio_map = []
    if a_has_audio:
        filter_parts.append(
            f"[0:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{total_sec:.2f},"
            f"asetpts=PTS-STARTPTS,loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        )
        audio_map = ["-map", "[aout]", "-c:a", "aac", "-shortest"]

    cmd.extend([
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vout]",
        *audio_map,
        "-c:v", "libx264", "-preset", "fast", "-crf", "21",
        "-pix_fmt", "yuv420p",
        str(out_path),
    ])

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"口播混剪渲染失败：{res.stderr[-350:]}")

    used_clips = [f"{kind}:{p.name}" for kind, _, _, p in segments]
    return {
        "video_id": video_id,
        "output_path": str(out_path),
        "duration": total_sec,
        "aspect": aspect,
        "clips": used_clips,
    }


def export_ffmpeg(
    combos: list[dict],
    vo_script: str = "",
    tts_voice: str = "en-US-AriaNeural",
    burn_subtitles: bool = True,
    keep_hook_audio: bool = False,
    hook_banner_override: str = "",
    aspect: str = "9:16",
    category: str = "supplements",
    channel: str = "tiktok_shop",
    target_duration: int = 0,
):
    """直接用 FFmpeg 批量拼装并加入微弱防查重扰动 + 自动英文配音(TTS) + 多画幅安全区字幕，支持 9:16 / 4:5 / 1:1 成片"""
    if not shutil.which("ffmpeg"):
        print("❌ 本机未检测到 ffmpeg，请先安装 FFmpeg 并加入系统 PATH，或改用 --engine plan / jianying。")
        sys.exit(1)

    out_w, out_h = ASPECT_MAP.get(aspect, (1080, 1920))

    if vo_script.strip():
        findings = compliance_checker.check_text(vo_script, category=category, channel=channel)
        fatal = [f for f in findings if "致命" in f["level"]]
        if fatal:
            raise ValueError(f"配音脚本命中 [{category}/{channel}] 合规红线词：{fatal[0]['matched']} -> {fatal[0]['reason']}")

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

        # 仅当第 1 段确实是 AI/达人原生开口钩子（绝不包含 DEMO 占位片或普通实拍环境声）时，才保留第 1 段原声！
        hook_dur, hook_has_audio = _probe_video_meta(item["clips"][0])
        is_talking_hook_origin = item.get("hook_origin") in ("ai", "creator") and not item["clips"][0].name.startswith("DEMO_")
        use_native_hook_audio = bool(keep_hook_audio and is_talking_hook_origin and hook_has_audio and len(item["clips"]) >= 2)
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
                    play_res_x=out_w,
                    play_res_y=out_h,
                )
                # 若任意一段实拍切分时长 > 3.6s 或指定了目标时长（如 30/45/60s），自动补抽全新不相邻实拍镜头快切，彻底禁止原地循环！
                eff_span = 0.0
                if auto_vo_path and auto_vo_path.exists():
                    eff_span, _ = _probe_video_meta(auto_vo_path)
                elif target_duration > 0:
                    eff_span = max(8.0, float(target_duration) - (hook_dur if use_native_hook_audio else 0.0))

                if eff_span > 0:
                    desired_body_cnt = max(tts_clip_cnt, int(eff_span // 3.0) + 1)
                    if desired_body_cnt > tts_clip_cnt:
                        prod_dir = ROOT_DIR / "assets" / item["product"]
                        pool_extra = []
                        for st in ("05_Proof", "06_Offer", "03_Product", "02_Pain", "04_CTA", "01_Hook"):
                            pool_extra.extend(list_media(prod_dir / st, VIDEO_EXTS))
                        cur_scene = item.get("scene_tag", "")
                        pool_extra.sort(key=lambda p: (_scene_match_tier(p.name, cur_scene), random.random()))
                        # 第一轮严格不相邻，若 45s/60s 镜头需求量大且库存不足，再放宽相邻检查仅保证不同文件
                        for strict_adj in (True, False):
                            for extra_clip in pool_extra:
                                if len(render_clips) >= (desired_body_cnt + (1 if use_native_hook_audio else 0)):
                                    break
                                if any(extra_clip.name == rc.name for rc in render_clips):
                                    continue
                                if strict_adj and _has_same_or_adjacent_take(render_clips + [extra_clip]):
                                    continue
                                render_clips.append(extra_clip)
                        new_body_cnt = (len(render_clips) - 1) if use_native_hook_audio else len(render_clips)
                        if new_body_cnt != tts_clip_cnt:
                            step_sec = round(eff_span / new_body_cnt, 2)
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

            w_zoom = int(out_w * cur_zoom)
            h_zoom = int(out_h * cur_zoom)
            eq_part = "" if (idx == 0 and use_native_hook_audio) else f"eq=brightness={brightness}:saturation={saturation},"
            filter_parts.append(
                f"[{idx}:v]scale={w_zoom}:{h_zoom}:force_original_aspect_ratio=increase,"
                f"crop={out_w}:{out_h},setsar=1,fps=30,"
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
            # 用 apad 自动补齐静音到视频总长，严禁 -shortest 把整条 15 秒视频截断成只有 1~2 秒！
            filter_parts.append(
                f"[0:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{hook_dur:.2f},"
                f"asetpts=PTS-STARTPTS,loudnorm=I=-14:TP=-1.5:LRA=11,apad[aout]"
            )
            audio_map = ["-map", "[aout]", "-c:a", "aac", "-shortest"]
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

        origin_map = {"creator": "达人授权真人钩子", "ai": "AI独占钩子", "real": "实拍钩子"}
        hook_tag = origin_map.get(item.get("hook_origin", "real"), "AI独占钩子" if item.get("is_ai_hook") else "实拍钩子")
        clip_names = " -> ".join(c.name for c in render_clips)
        print(
            f"⚙️ 正在渲染：{out_path.name}（{hook_tag} | 画幅={aspect} | 模式={item.get('ad_format', 'tiktok_15s')} | "
            f"共{len(render_clips)}段快切不循环 | 字幕配色#{item.get('theme_idx', 0)} | "
            f"重叠度: 本批={item.get('overlap_batch', 0)}/近历史={item.get('overlap_recent', 0)}）\n"
            f"   🎞️ 镜头清单：{clip_names}"
        )
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print(f"❌ 渲染失败 {out_path.name}：\n{res.stderr[-400:]}")
            raise RuntimeError(f"FFmpeg 渲染失败: {res.stderr[-300:]}")
        print(f"✅ 渲染完成：{out_path}")


def main():
    parser = argparse.ArgumentParser(description="TASTAKE 全渠道多品类模块化混剪引擎（支持 TikTok 15s + Meta 30-60s 长广告 + 达人授权混剪）")
    parser.add_argument("--init", action="store_true", help="一键创建多品类标准素材文件夹与达人授权台账")
    parser.add_argument("--product", help="产品代码（支持 products_config.json 中任意保健品/健康智能/数码 SKU，也可直接传新 SKU 名）")
    parser.add_argument("--count", type=int, default=5, help="本次批量生成条数（默认 5 条）")
    parser.add_argument("--engine", choices=["plan", "jianying", "capcut", "ffmpeg"], default="plan",
                        help="输出模式：plan(仅出防重排期表) / jianying / capcut / ffmpeg")
    parser.add_argument("--format", dest="ad_format", choices=["tiktok_15s", "meta_long"], default="tiktok_15s",
                        help="广告片型：tiktok_15s（15秒短平快）| meta_long（30-60秒独立站 Meta 直效长广告）")
    parser.add_argument("--aspect", choices=["9:16", "4:5", "1:1", "16:9"], default="9:16",
                        help="输出画幅：9:16（TikTok/Reels）| 4:5（Meta Feed）| 1:1（方图）| 16:9（YouTube 横屏）")
    parser.add_argument("--target-duration", type=int, default=0, help="目标成片时长（秒，如 15/30/45/60，0 表示自动按口播时长）")
    parser.add_argument("--hook-source", choices=["auto", "creator", "ai", "real"], default="auto",
                        help="开头来源：auto（优先达人授权 > AI独占 > 实拍）| creator（强制达人真人混剪）| ai | real")
    parser.add_argument("--category", choices=["", "supplements", "health_tech", "digital_tech"], default="",
                        help="品类合规模式（留空则自动按 products_config.json 匹配）")
    parser.add_argument("--channel", choices=["", "tiktok_shop", "meta_dtc"], default="",
                        help="渠道合规模式（留空则自动按 format/配置匹配：tiktok_shop 或 meta_dtc）")
    parser.add_argument("--draft-dir", help="剪映或 CapCut 本地草稿文件夹路径（使用 jianying/capcut 模式时必填）")
    parser.add_argument("--vo-script", default="", help="可选：英文口播稿，FFmpeg 模式自动生成美式 TTS 配音并烧录同步字幕")
    parser.add_argument("--tts-voice", default="en-US-AriaNeural", help="英文配音音色（默认 en-US-AriaNeural，可选 female_energetic/female_warm/male_punchy/male_calm/elevenlabs）")
    parser.add_argument("--no-subtitles", action="store_true", help="关闭 FFmpeg 模式自动烧录安全区字幕")
    parser.add_argument("--keep-hook-audio", action="store_true", help="保留第 1 段 AI/达人钩子原生人声与环境音，从第 2 段实拍无缝切入英文 TTS 产品介绍")
    parser.add_argument("--hook-banner", default="", help="可选：自定义前 3~4 秒顶部英文大字报标题")
    parser.add_argument("--scene", default="", help="可选：场景标签锁定（如 S01_Kitchen / S02_Office / S03_Mall / S05_Bedside），强制开头只衔接同场景与微距实拍")
    parser.add_argument("--max-overlap", type=int, default=1, help="强防同质化阈值：与同批次及最近6条视频最多允许重叠的片段数（默认 1，填 0 为绝对零重叠）")
    parser.add_argument("--strict-zero-overlap", action="store_true", help="开启最高级别防同质化（等价于 --max-overlap 0，每条视频镜头完全不同）")
    parser.add_argument("--no-ai-hook", action="store_true", help="不使用 01_AI_Hook 独占池")
    parser.add_argument("--demo-if-empty", action="store_true", help="若素材目录为空则自动生成占位测试素材")
    parser.add_argument("--seed", type=int, help="可选随机种子，方便复现")
    args = parser.parse_args()

    if args.init:
        init_workspace([args.product] if args.product else None)
        return

    if not args.product:
        parser.error("请指定 --product（如 krill_oil / focus_pouch / sleep_gummies / smart_health_demo / digital_gear_demo），或先运行 --init 初始化目录。")

    if args.engine in {"jianying", "capcut"} and not args.draft_dir:
        parser.error(f"使用 --engine {args.engine} 时必须传入 --draft-dir 指定本地草稿目录！")

    meta = get_product_meta(args.product)
    eff_category = args.category or meta.get("category", "supplements")
    eff_channel = args.channel or ("meta_dtc" if args.ad_format == "meta_long" else meta.get("default_channel", "tiktok_shop"))

    effective_max_overlap = 0 if args.strict_zero_overlap else max(0, args.max_overlap)
    combos = build_unique_combos(
        args.product,
        args.count,
        args.seed,
        demo_if_empty=args.demo_if_empty,
        max_overlap=effective_max_overlap,
        prefer_ai_hook=not args.no_ai_hook,
        scene_tag=args.scene,
        hook_source=args.hook_source,
        ad_format=args.ad_format,
        category=eff_category,
        channel=eff_channel,
    )

    # 保存本次批次排期表（无论哪种引擎都留存一份，方便运营追踪每个账号/广告组发了哪条）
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
            "cta_clip": item["clips"][-1].name,
            "vo_clip": item["vo"].name if item["vo"] else "",
            "bgm_clip": item["bgm"].name if item["bgm"] else "",
            "hook_text": item["hook_text"],
            "speed": item["speed"],
            "engine": f"{args.engine}:{args.ad_format}:{args.aspect}",
        })

    if args.engine in {"jianying", "capcut"}:
        export_jianying_or_capcut(combos, args.engine, args.draft_dir, aspect=args.aspect)
    elif args.engine == "ffmpeg":
        export_ffmpeg(
            combos,
            vo_script=args.vo_script,
            tts_voice=args.tts_voice,
            burn_subtitles=not args.no_subtitles,
            keep_hook_audio=args.keep_hook_audio,
            hook_banner_override=args.hook_banner,
            aspect=args.aspect,
            category=eff_category,
            channel=eff_channel,
            target_duration=args.target_duration,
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
