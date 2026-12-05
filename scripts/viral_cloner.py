#!/usr/bin/env python3
"""
TANK 跨境矩阵 · 爆款视频链接拉片解析与一键复刻引擎 (viral_cloner.py)
参考 GitHub 开源爆款视频复刻架构 (yt-dlp + FFmpeg Scene-Cut Detection + Multimodal/LLM Rewrite + Rhythm Remake):
  1. 支持输入 TikTok / YouTube / Shorts / Instagram Reels / 抖音 / 小红书 / 直链 URL，或本地参考 MP4；
  2. 自动下载原片 + 读取标题/作者/时长/画幅/原生字幕；
  3. 基于 FFmpeg 原生转场探测自动提取完整分镜时间轴 + 每镜高清关键帧缩略图；
  4. 结合已配置的 Gemini / OpenAI 兼容 API（无 Key 时自动走本地零成本合规爆款改写器）生成适配你产品的：
     - 爆款复刻英文合规口播 + 前 3 秒大字报标题
     - 配套 AI 开头钩子英文提示词（可直接一键送入 Seedance 2.0 / 可灵 3.0）
     - 逐镜替换拍摄/混剪清单 + 精确切镜节奏数组
"""

import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import compliance_checker  # noqa: E402
import env_bootstrap  # noqa: E402

env_bootstrap.ensure_ffmpeg_in_path()

CLONE_ROOT = ROOT_DIR / "output" / "_clone_analysis"

STAGE_FLOW_5 = [
    ("01_Hook", "前3秒强钩子 (Hook)", "优先用 AI 真人惊喜开头或高对比实拍，第1秒必须抓人眼球"),
    ("02_Pain", "痛点放大 / 场景代入 (Pain)", "展示旧方案麻烦或痛点场景，制造强烈共鸣"),
    ("03_Product", "核心产品展示与卖点 (Product)", "清晰展示产品外观、质地、开箱或核心功能动作"),
    ("05_Proof", "实测对比 / 信任背书 (Proof)", "近景微距细节、日常实测体验或使用前后对比"),
    ("04_CTA", "强转化收口 (CTA)", "产品定格特写 + 口播引导点击小黄车/独立站链接"),
]


def _probe_video(video_path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "stream=codec_type,width,height:format=duration",
        "-of", "json",
        str(video_path),
    ]
    out = subprocess.check_output(cmd, text=True, timeout=30)
    info = json.loads(out)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    has_audio = any(s.get("codec_type") == "audio" for s in info.get("streams", []))
    w = int(v.get("width") or 1080)
    h = int(v.get("height") or 1920)
    dur = float((info.get("format") or {}).get("duration") or 15.0)
    ratio = w / max(1, h)
    if ratio >= 1.35:
        aspect = "16:9"
        rec_mode = "youtube"
    elif 0.72 <= ratio <= 0.92:
        aspect = "4:5"
        rec_mode = "meta"
    else:
        aspect = "9:16"
        rec_mode = "tiktok"
    return {
        "width": w,
        "height": h,
        "duration": round(dur, 2),
        "has_audio": has_audio,
        "aspect": aspect,
        "recommended_mode": rec_mode,
    }


def _strip_vtt_text(vtt_path: Path) -> str:
    raw = vtt_path.read_text(encoding="utf-8", errors="ignore")
    lines = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in s or s.isdigit():
            continue
        cleaned = re.sub(r"<[^>]+>", "", s).strip()
        if cleaned and (not lines or lines[-1] != cleaned):
            lines.append(cleaned)
    return " ".join(lines)[:1500]


def download_reference_url(url: str, work_dir: Path) -> dict[str, Any]:
    """使用 yt-dlp 下载爆款参考视频并尽可能拉取元数据与原生字幕"""
    try:
        import yt_dlp  # type: ignore
    except ImportError as exc:
        raise RuntimeError("本机尚未安装 yt-dlp，请运行 pip install yt-dlp 后重试。") from exc

    work_dir.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(work_dir / "ref_video.%(ext)s")
    ydl_opts: dict[str, Any] = {
        "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "merge_output_format": "mp4",
        "outtmpl": out_tmpl,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": ["en", "en-US", "zh-Hans", "zh"],
        "socket_timeout": 25,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)

    mp4_candidates = sorted(
        [p for p in work_dir.glob("ref_video.*") if p.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"}],
        key=lambda p: p.stat().st_size,
        reverse=True,
    )
    if not mp4_candidates:
        raise RuntimeError("链接解析完成但未获取到视频文件，请确认该链接公开可访问，或先将视频保存到本地再拖入上传。")

    video_path = mp4_candidates[0]
    transcript = ""
    for sub in sorted(work_dir.glob("ref_video*.vtt")) + sorted(work_dir.glob("ref_video*.srt")):
        t = _strip_vtt_text(sub)
        if len(t) > len(transcript):
            transcript = t

    return {
        "video_path": video_path,
        "title": (info.get("title") or "爆款参考视频").strip()[:140],
        "uploader": (info.get("uploader") or info.get("channel") or info.get("extractor") or "Reference").strip()[:60],
        "platform": (info.get("extractor_key") or info.get("extractor") or "Web").strip(),
        "description": (info.get("description") or "").strip()[:500],
        "transcript": transcript,
        "source_url": url,
    }


def detect_shots_and_keyframes(video_path: Path, work_dir: Path, max_shots: int = 10) -> list[dict[str, Any]]:
    """使用 FFmpeg 原生场景转场探测 (select=gt(scene,thr)) 切分镜头并抓取每镜高清缩略图"""
    meta = _probe_video(video_path)
    total_dur = max(2.0, meta["duration"])

    def _run_scene_detect(thresh: float) -> list[float]:
        cmd = [
            "ffmpeg", "-hide_banner", "-i", str(video_path),
            "-vf", f"select='gt(scene,{thresh})',showinfo",
            "-vsync", "vfr", "-f", "null", "-",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        pts_list: list[float] = []
        for m in re.finditer(r"pts_time:([0-9]+(?:\.[0-9]+)?)", res.stderr or ""):
            t = float(m.group(1))
            if t > 0.6 and t < total_dur - 0.5:
                if not pts_list or (t - pts_list[-1]) >= 1.1:
                    pts_list.append(round(t, 2))
        return pts_list

    cuts = _run_scene_detect(0.30)
    if len(cuts) < 2 and total_dur >= 6.0:
        cuts = _run_scene_detect(0.18)

    # 若原片是一镜到底（如真人口播）或镜头极少，则按爆款 2.6~3.5 秒黄金节奏自动划分结构节点
    if len(cuts) < 2:
        step = max(2.2, min(4.0, total_dur / max(3, min(6, int(round(total_dur / 3.0))))))
        cuts = []
        t = step
        while t < total_dur - 1.0 and len(cuts) < max_shots - 1:
            cuts.append(round(t, 2))
            t += step

    # 限制最大镜头数防止碎镜刷屏
    if len(cuts) >= max_shots:
        stride = max(1, len(cuts) // (max_shots - 1))
        cuts = cuts[::stride][: max_shots - 1]

    boundaries = [0.0] + cuts + [round(total_dur, 2)]
    shots: list[dict[str, Any]] = []
    clone_id = work_dir.name

    for idx in range(len(boundaries) - 1):
        st = boundaries[idx]
        ed = boundaries[idx + 1]
        dur = max(0.5, round(ed - st, 2))
        mid = round(st + dur * 0.42, 2)
        thumb_name = f"shot_{idx + 1:02d}.jpg"
        thumb_path = work_dir / thumb_name
        subprocess.run(
            [
                "ffmpeg", "-y", "-ss", f"{mid:.2f}", "-i", str(video_path),
                "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "4",
                str(thumb_path),
            ],
            capture_output=True,
            timeout=20,
        )

        # 按爆款起承转合位置映射推荐素材池
        n_shots = len(boundaries) - 1
        if idx == 0:
            st_code, st_role, st_tip = STAGE_FLOW_5[0]
        elif idx == n_shots - 1:
            st_code, st_role, st_tip = STAGE_FLOW_5[4]
        elif idx == 1 and n_shots >= 4:
            st_code, st_role, st_tip = STAGE_FLOW_5[1]
        elif idx == n_shots - 2 and n_shots >= 5:
            st_code, st_role, st_tip = STAGE_FLOW_5[3]
        else:
            st_code, st_role, st_tip = STAGE_FLOW_5[2]

        shots.append({
            "index": idx + 1,
            "start": st,
            "end": ed,
            "duration": dur,
            "stage": st_code,
            "role": st_role,
            "tip": st_tip,
            "thumb_url": f"/media/clone/{clone_id}/{thumb_name}" if thumb_path.exists() else "",
        })
    return shots


def _nearest_target_duration(dur: float) -> int:
    for d in (15, 30, 45, 60):
        if dur <= d + 7:
            return d
    return 60


def _llm_rewrite_script(
    ref_title: str,
    ref_transcript: str,
    shots: list[dict[str, Any]],
    product_name: str,
    category: str,
    channel: str,
    target_duration: int,
) -> dict[str, str] | None:
    """若用户已配置 Gemini API 或 OpenAI/DeepSeek 兼容 API，调用大模型执行深度爆款结构复刻改写"""
    shot_desc = "; ".join(f"Shot {s['index']} ({s['duration']}s, {s['stage']})" for s in shots)
    word_budget = {15: "28-36", 30: "60-75", 45: "90-110", 60: "120-145"}.get(target_duration, "30-40")

    prompt = (
        f"You are a top US TikTok Shop & Meta Ads direct-response creative director.\n"
        f"Deconstruct and clone the viral pacing/hook structure of this reference video for our product:\n"
        f"- Reference Title: {ref_title}\n"
        f"- Reference Transcript/Captions: {ref_transcript or '(visual-driven / no captions)'}\n"
        f"- Reference Shot Rhythm ({len(shots)} shots, target {target_duration}s): {shot_desc}\n"
        f"- Target Product: {product_name} (Category: {category}, Channel: {channel})\n\n"
        f"STRICT US COMPLIANCE RULES:\n"
        f"- NEVER use disease cure/treat/heal/diagnose/prevent/FDA-approved/miracle/100% guaranteed claims.\n"
        f"- Focus on sensory experience, daily convenience, authentic UGC tone, and clean CTA.\n\n"
        f"Return STRICT JSON ONLY with keys:\n"
        f"  hook_banner (max 7 punchy English words for top 3s overlay),\n"
        f"  vo_script (natural US English voiceover, {word_budget} words, matching the reference pacing),\n"
        f"  ai_hook_prompt (authentic 4s UGC smartphone video prompt showing our product matching Shot 1),\n"
        f"  structure_summary (concise 1-2 sentence Chinese breakdown of why this reference works & how we clone it)."
    )

    # 1. 优先尝试 Google Gemini REST API
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7},
            }
            with httpx.Client(timeout=35.0) as client:
                r = client.post(url, json=payload)
                r.raise_for_status()
                body = r.json()
                txt = body["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(txt)
                if parsed.get("vo_script"):
                    parsed["llm_engine"] = f"Gemini ({model})"
                    return parsed
        except Exception:
            pass

    # 2. 尝试 OpenAI / DeepSeek / 中转站兼容接口
    oai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if oai_key:
        try:
            base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
            model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
            payload = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"},
                "temperature": 0.7,
            }
            with httpx.Client(timeout=35.0) as client:
                r = client.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {oai_key}", "Content-Type": "application/json"},
                    json=payload,
                )
                r.raise_for_status()
                txt = r.json()["choices"][0]["message"]["content"]
                parsed = json.loads(txt)
                if parsed.get("vo_script"):
                    parsed["llm_engine"] = f"OpenAI-Compat ({model})"
                    return parsed
        except Exception:
            pass

    return None


def analyze_and_build_clone_plan(
    *,
    product_code: str,
    product_name: str,
    category: str,
    channel: str,
    fallback_banner: str,
    fallback_vo: str,
    url: str = "",
    local_video_path: Path | None = None,
) -> dict[str, Any]:
    """端到端拉片解析 + 爆款复刻方案生成"""
    clone_id = f"clone_{datetime.now().strftime('%H%M%S')}_{uuid.uuid4().hex[:6]}"
    work_dir = CLONE_ROOT / clone_id
    work_dir.mkdir(parents=True, exist_ok=True)

    if local_video_path and local_video_path.exists():
        dst = work_dir / f"ref_video{local_video_path.suffix or '.mp4'}"
        if local_video_path.resolve() != dst.resolve():
            dst.write_bytes(local_video_path.read_bytes())
        src_info = {
            "video_path": dst,
            "title": local_video_path.stem,
            "uploader": "本地爆款参考视频",
            "platform": "Local Upload",
            "description": "",
            "transcript": "",
            "source_url": "",
        }
    elif url.strip():
        src_info = download_reference_url(url.strip(), work_dir)
    else:
        raise ValueError("请粘贴爆款视频链接，或上传一段本地爆款参考视频。")

    video_path = src_info["video_path"]
    meta = _probe_video(video_path)
    shots = detect_shots_and_keyframes(video_path, work_dir)
    avg_cut = round(meta["duration"] / max(1, len(shots)), 2)
    target_dur = _nearest_target_duration(meta["duration"])

    llm_out = _llm_rewrite_script(
        ref_title=src_info["title"],
        ref_transcript=src_info["transcript"],
        shots=shots,
        product_name=product_name,
        category=category,
        channel=channel,
        target_duration=target_dur,
    )

    hook_banner = (llm_out or {}).get("hook_banner") or fallback_banner or f"Why Everyone Switched to {product_name}"
    vo_script = (llm_out or {}).get("vo_script") or fallback_vo
    ai_hook_prompt = (llm_out or {}).get("ai_hook_prompt") or (
        f"Authentic {meta['aspect']} handheld smartphone UGC video mirroring a fast-paced viral opening hook. "
        f"A relatable 28-year-old American creator reacts with genuine excitement holding up the exact {product_name} "
        f"from the reference image keeping exact packaging and colors, bright natural window lighting, crisp voice."
    )
    structure_summary = (llm_out or {}).get("structure_summary") or (
        f"原片共 {len(shots)} 个主要切镜（平均 {avg_cut} 秒/镜，总长 {meta['duration']}s · {meta['aspect']}）。"
        f"复刻策略：前 {shots[0]['duration']}s 保留强视觉抓手钩子，中段按原片切镜密度穿插你的产品实拍，结尾快速定格转化。"
    )

    # 强制过美区合规防火墙
    cc_channel = "meta_dtc" if channel == "youtube" else channel
    findings = compliance_checker.check_text(f"{hook_banner}\n{vo_script}", category=category, channel=cc_channel)
    fatal = [f for f in findings if "致命" in f["level"]]
    if fatal and llm_out:
        # 若 LLM 输出意外踩到红线词，自动回退到 100% 安全的本地合规改写模板
        vo_script = fallback_vo
        hook_banner = fallback_banner
        findings = compliance_checker.check_text(f"{hook_banner}\n{vo_script}", category=category, channel=cc_channel)
        fatal = [f for f in findings if "致命" in f["level"]]

    return {
        "clone_id": clone_id,
        "source": {
            "title": src_info["title"],
            "uploader": src_info["uploader"],
            "platform": src_info["platform"],
            "source_url": src_info["source_url"],
            "transcript": src_info["transcript"],
            "ref_play_url": f"/media/clone/{clone_id}/{video_path.name}",
        },
        "meta": meta,
        "pacing": {
            "shot_count": len(shots),
            "avg_cut_sec": avg_cut,
            "target_duration": target_dur,
            "shot_durations": [s["duration"] for s in shots],
        },
        "shots": shots,
        "remake": {
            "product_code": product_code,
            "product_name": product_name,
            "category": category,
            "aspect": meta["aspect"],
            "recommended_mode": meta["recommended_mode"],
            "target_duration": target_dur,
            "hook_banner": hook_banner,
            "vo_script": vo_script,
            "ai_hook_prompt": ai_hook_prompt,
            "structure_summary": structure_summary,
            "llm_engine": (llm_out or {}).get("llm_engine", "本地零成本合规爆款复刻引擎"),
            "compliance_passed": len(fatal) == 0,
            "compliance_findings": findings,
        },
    }
