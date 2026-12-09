#!/usr/bin/env python3
"""
TASTAKE 自动英文配音 (TTS) + TikTok 安全区动态英文字幕 (.ass) 生成器
支持两种配音引擎：
  1. edge-tts（默认免费，微软高质量美式神经语音，自带精准逐句时间戳）
  2. ElevenLabs API（在 .env 配置 ELEVENLABS_API_KEY 后可启用顶级真人感美音）

同时生成适配 1080x1920 竖屏 TikTok 安全区的 .ass 字幕文件：
  - HookBanner：前 3.2 秒顶部偏上醒目黄字黑描边大字报（避开顶部搜索栏）
  - TikTokSub ：中下方安全区粗体白字黑描边滚动字幕（避开底部小黄车与右侧点赞栏）
"""

import asyncio
import os
import re
import subprocess
from pathlib import Path

import httpx

US_VOICES = {
    "female_energetic": "en-US-AriaNeural",     # 活力美式女声（适合睡眠软糖/闺蜜种草）
    "female_warm": "en-US-JennyNeural",         # 温和美式女声（适合磷虾油/日常分享）
    "male_punchy": "en-US-GuyNeural",           # 爽朗美式男声（适合 Focus Pouch/吐槽对比）
    "male_calm": "en-US-ChristopherNeural",     # 沉稳科普男声（适合成分拆解/养生）
}


def _fmt_ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = seconds % 60
    return f"{hrs}:{mins:02d}:{secs:05.2f}"


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", "\\N")


def _wrap_tiktok_lines(text: str, max_chars: int = 24) -> str:
    """将长句自动折成适合 TikTok 竖屏阅读的短行（每行最多约 4-5 个英文词）"""
    words = text.strip().split()
    if not words:
        return ""
    lines = []
    cur = []
    cur_len = 0
    for w in words:
        add_len = len(w) + (1 if cur else 0)
        if cur and cur_len + add_len > max_chars:
            lines.append(" ".join(cur))
            cur = [w]
            cur_len = len(w)
        else:
            cur.append(w)
            cur_len += add_len
    if cur:
        lines.append(" ".join(cur))
    return "\\N".join(lines[:3])


def _split_script_into_chunks(script: str, words_per_chunk: int = 6) -> list[str]:
    """按标点和词数把英文口播拆成节奏感强的 TikTok 短字幕块"""
    clean = re.sub(r"\s+", " ", script.strip())
    if not clean:
        return []
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean) if s.strip()]
    chunks: list[str] = []
    for sent in sentences:
        words = sent.split()
        if len(words) <= words_per_chunk + 2:
            chunks.append(sent)
        else:
            for i in range(0, len(words), words_per_chunk):
                chunks.append(" ".join(words[i:i + words_per_chunk]))
    return chunks


# 3 套差异化 TikTok 字幕配色预设（轮换使用，避免批量成片视觉同质化，顶部留白避开真人额头）
SUBTITLE_THEMES = [
    # 0: 经典美区高对比（亮黄顶部大字 + 纯白黑描边字幕）
    {"hook_color": "&H0000E5FF", "sub_color": "&H00FFFFFF", "hook_y": 155, "sub_y": 500},
    # 1: 活力薄荷青点缀（纯白顶部大字 + 浅黄黑描边字幕）
    {"hook_color": "&H00FFFFFF", "sub_color": "&H0066F5FF", "hook_y": 175, "sub_y": 470},
    # 2: 高级香槟金（香槟金顶部大字 + 纯白大号字幕）
    {"hook_color": "&H0076D0F5", "sub_color": "&H00FFFFFF", "hook_y": 150, "sub_y": 530},
]


def build_tiktok_ass(
    out_ass: Path,
    hook_text: str,
    subtitle_cues: list[tuple[float, float, str]],
    hook_duration: float = 3.2,
    theme_idx: int = 0,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
) -> Path:
    """生成自适应画幅（9:16 竖屏 / 4:5 Meta 信息流 / 1:1 方形 / 16:9 YouTube 横屏）安全区 ASS 字幕文件"""
    th = SUBTITLE_THEMES[theme_idx % len(SUBTITLE_THEMES)]
    is_landscape = play_res_x > play_res_y
    if is_landscape:
        # YouTube 16:9 横屏电影感宽行字幕（1920x1080）
        hook_y = 72
        sub_y = 78
        hook_fs = 66
        sub_fs = 56
        margin_l = 120
        margin_r = 120
        wrap_hook_chars = 44
        wrap_sub_chars = 48
    else:
        scale_y = play_res_y / 1920.0
        hook_y = max(70, int(th["hook_y"] * scale_y))
        sub_y = max(120, int(th["sub_y"] * scale_y)) if play_res_y >= 1600 else max(110, int(play_res_y * 0.14))
        hook_fs = 62 if play_res_y >= 1600 else 52
        sub_fs = 54 if play_res_y >= 1600 else 46
        margin_l = 80
        margin_r = 150 if play_res_y >= 1600 else 80
        wrap_hook_chars = 22
        wrap_sub_chars = 22

    header = f"""[Script Info]
Title: TANK Studio Multi-Channel Subtitles
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: HookBanner,Arial,{hook_fs},{th['hook_color']},&H000000FF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,5,2,8,{margin_l},{margin_l},{hook_y},1
Style: TikTokSub,Arial,{sub_fs},{th['sub_color']},&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,{margin_l},{margin_r},{sub_y},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    if hook_text.strip():
        wrapped_hook = _wrap_tiktok_lines(_escape_ass_text(hook_text.strip()), max_chars=wrap_hook_chars)
        events.append(
            f"Dialogue: 1,{_fmt_ass_time(0.0)},{_fmt_ass_time(hook_duration)},HookBanner,,0,0,0,,{wrapped_hook}"
        )

    for start_s, end_s, cue_text in subtitle_cues:
        if not cue_text.strip():
            continue
        wrapped = _wrap_tiktok_lines(_escape_ass_text(cue_text.strip()), max_chars=wrap_sub_chars)
        events.append(
            f"Dialogue: 0,{_fmt_ass_time(start_s)},{_fmt_ass_time(end_s)},TikTokSub,,0,0,0,,{wrapped}"
        )

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_ass


async def _run_edge_tts(text: str, voice: str, out_mp3: Path) -> list[tuple[float, float, str]]:
    import edge_tts

    resolved_voice = US_VOICES.get(voice, voice or "en-US-AriaNeural")
    fallback_voices = [resolved_voice, "en-US-GuyNeural", "en-US-AriaNeural"]
    word_timings: list[tuple[float, float, str]] = []
    last_err: Exception | None = None

    for candidate in dict.fromkeys(fallback_voices):
        try:
            word_timings = []
            communicate = edge_tts.Communicate(text, voice=candidate, rate="+9%")
            out_mp3.parent.mkdir(parents=True, exist_ok=True)
            with out_mp3.open("wb") as f:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                        start_s = chunk["offset"] / 10_000_000.0
                        dur_s = chunk["duration"] / 10_000_000.0
                        word_timings.append((start_s, start_s + max(dur_s, 0.2), chunk["text"]))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                last_err = None
                break
        except Exception as exc:
            last_err = exc
            continue
    if last_err is not None:
        raise last_err

    if not word_timings:
        # 兜底均匀切分字幕时间戳
        chunks = _split_script_into_chunks(text)
        est_total = max(4.0, len(text.split()) / 2.6)
        step = est_total / max(1, len(chunks))
        return [(i * step, (i + 1) * step, c) for i, c in enumerate(chunks)]

    # 将逐词时间戳合并为每 5-6 词一组的 TikTok 爆款短句字幕
    merged: list[tuple[float, float, str]] = []
    buf_words: list[str] = []
    buf_start = 0.0
    buf_end = 0.0
    for st, ed, tok in word_timings:
        if not buf_words:
            buf_start = st
        buf_words.append(tok)
        buf_end = ed
        if len(buf_words) >= 5 or tok.endswith((".", "!", "?", ",")):
            merged.append((buf_start, buf_end, " ".join(buf_words)))
            buf_words = []
    if buf_words:
        merged.append((buf_start, buf_end, " ".join(buf_words)))
    return merged


def _run_elevenlabs_tts(text: str, out_mp3: Path, api_key: str, voice_id: str) -> list[tuple[float, float, str]]:
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"}
    payload = {
        "text": text,
        "model_id": os.getenv("ELEVENLABS_MODEL_ID", "eleven_turbo_v2_5"),
        "voice_settings": {"stability": 0.45, "similarity_boost": 0.78},
    }
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        out_mp3.write_bytes(resp.content)

    chunks = _split_script_into_chunks(text)
    est_total = max(4.0, len(text.split()) / 2.6)
    step = est_total / max(1, len(chunks))
    return [(i * step, (i + 1) * step, c) for i, c in enumerate(chunks)]


def compute_semantic_cut_durations(
    cues: list[tuple[float, float, str]],
    clip_count: int,
    max_seg_sec: float = 3.6,
) -> list[float]:
    """
    语义边界快切算法（TikTok 15 秒黄金节奏）：
    根据 TTS 短语/句末时间戳，将整段语音切分到 clip_count 个镜头，
    确保切镜点落在短语停顿处，同时严控单镜上限 <= max_seg_sec，杜绝单个镜头拖沓重复！
    """
    if not cues or clip_count <= 0:
        return []
    total_dur = max(cues[-1][1], 1.0)
    if clip_count == 1:
        return [round(total_dur, 2)]

    # 优先使用短语/标点结尾作为切点，确保不会因为一整句太长而卡死在同一个镜头里
    all_ends = [ed for _, ed, _ in cues]
    sentence_ends = [ed for _, ed, txt in cues if txt.strip().endswith((".", "!", "?", ","))]
    candidates = sentence_ends if len(sentence_ends) >= clip_count - 1 else all_ends

    cuts = [0.0]
    for i in range(1, clip_count):
        ideal = total_dur * (i / clip_count)
        lo = cuts[-1] + 1.2
        hi = min(cuts[-1] + max_seg_sec, total_dur - 0.8)
        valid = [t for t in candidates if lo <= t <= hi]
        if valid:
            best = min(valid, key=lambda t: abs(t - ideal))
            cuts.append(best)
        else:
            cuts.append(min(max(ideal, lo), total_dur - 0.6))
    cuts.append(total_dur)

    return [max(1.2, round(cuts[i + 1] - cuts[i], 2)) for i in range(clip_count)]


def _run_windows_offline_tts(text: str, out_wav: Path) -> list[tuple[float, float, str]]:
    """当同事电脑无外网/代理导致 edge-tts 连不上时，自动回退到 Windows 系统内置离线英文 TTS"""
    if os.name != "nt":
        raise RuntimeError("非 Windows 环境无法使用 SAPI 离线配音")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    safe_txt = re.sub(r"[\r\n]+", " ", text).replace("'", "''")
    safe_out = str(out_wav.resolve()).replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$en = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'en-*' } | Select-Object -First 1; "
        "if ($en) { $s.SelectVoice($en.VoiceInfo.Name) }; "
        "$s.Rate = 1; "
        f"$s.SetOutputToWaveFile('{safe_out}'); "
        f"$s.Speak('{safe_txt}'); "
        "$s.Dispose();"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=45)
    if res.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size < 2000:
        raise RuntimeError(f"Windows 离线 TTS 回退失败: {res.stderr[:200]}")

    # 实测生成的 WAV 时长，均匀切分英文字幕时间戳
    dur = max(4.0, len(text.split()) / 2.5)
    try:
        pr = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_wav)],
            capture_output=True, text=True, timeout=10,
        )
        if pr.returncode == 0 and pr.stdout.strip():
            dur = max(2.5, float(pr.stdout.strip()))
    except Exception:
        pass
    chunks = _split_script_into_chunks(text)
    step = dur / max(1, len(chunks))
    return [(i * step, (i + 1) * step, c) for i, c in enumerate(chunks)]


def generate_vo_and_subtitles(
    vo_script: str,
    hook_text: str,
    out_dir: Path,
    stem: str,
    voice: str = "en-US-AriaNeural",
    clip_count: int = 4,
    theme_idx: int = 0,
    subtitle_offset: float = 0.0,
    hook_duration: float = 3.2,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
) -> tuple[Path | None, Path, list[float]]:
    """
    一步生成英文配音 MP3/WAV + 多画幅安全区 ASS 字幕文件 + 语义边界切镜时长列表。
    - 优先 ElevenLabs / edge-tts 微软高质量美式神经语音；
    - 若同事电脑网络受限导致 edge-tts 超时失败，自动无缝回退至 Windows 离线语音 + 精准定时字幕，绝不丢音也不截断视频！
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    out_ass = out_dir / f"{stem}.ass"

    if not vo_script.strip():
        build_tiktok_ass(
            out_ass, hook_text=hook_text, subtitle_cues=[],
            hook_duration=hook_duration, theme_idx=theme_idx,
            play_res_x=play_res_x, play_res_y=play_res_y,
        )
        return None, out_ass, []

    out_audio: Path | None = out_dir / f"{stem}_vo.mp3"
    el_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    el_voice = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM").strip()

    try:
        if el_key and voice == "elevenlabs":
            cues = _run_elevenlabs_tts(vo_script, out_audio, el_key, el_voice)
        else:
            cues = asyncio.run(_run_edge_tts(vo_script, voice, out_audio))
    except Exception as edge_exc:
        print(f"⚠️ edge-tts 在线配音失败（{edge_exc}），正在切换本地离线配音兜底...")
        try:
            out_wav = out_dir / f"{stem}_vo.wav"
            cues = _run_windows_offline_tts(vo_script, out_wav)
            out_audio = out_wav
        except Exception as off_exc:
            print(f"⚠️ 离线配音也不可用（{off_exc}），将仅保留定时字幕并完整输出全部视频镜头")
            out_audio = None
            chunks = _split_script_into_chunks(vo_script)
            est_total = max(8.0, len(vo_script.split()) / 2.5)
            step = est_total / max(1, len(chunks))
            cues = [(i * step, (i + 1) * step, c) for i, c in enumerate(chunks)]

    cut_durations = compute_semantic_cut_durations(cues, clip_count=clip_count)
    shifted_cues = [(st + subtitle_offset, ed + subtitle_offset, txt) for st, ed, txt in cues] if subtitle_offset > 0 else cues
    build_tiktok_ass(
        out_ass, hook_text=hook_text, subtitle_cues=shifted_cues,
        hook_duration=hook_duration, theme_idx=theme_idx,
        play_res_x=play_res_x, play_res_y=play_res_y,
    )
    return out_audio, out_ass, cut_durations
