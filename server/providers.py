#!/usr/bin/env python3
"""
可插拔外部能力适配器（MAGI-2 / Seedance 2.5 / 多账号发布软件 API）
- 未配置真实 API Key 时自动运行在 MOCK 模拟模式，确保整个扣子/大模型链路今天即可 0 成本全流程跑通；
- 拿到真实 API 文档与密钥后，只需在 .env 填入对应 URL 与 Key 即可无缝切换真实模式。
"""

import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent


def _generate_mock_hook_mp4(product: str, provider: str, duration_sec: int, prompt: str) -> Path:
    """Mock 模式下用 FFmpeg 生成一段真实的 4 秒 1080x1920 竖屏占位 AI 钩子，直接写入 01_Hook 目录"""
    hook_dir = ROOT_DIR / "assets" / product / "01_Hook"
    hook_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = hook_dir / f"AIHOOK_{provider}_mock_{ts}.mp4"

    color_map = {
        "krill_oil": "0x991b1b",       # 磷虾油红宝石色
        "focus_pouch": "0x0f766e",     # Focus 清爽薄荷青
        "sleep_gummies": "0x312e81",   # 睡眠软糖深夜紫
    }
    bg_color = color_map.get(product, "0x1e293b")

    if not shutil.which("ffmpeg"):
        raise RuntimeError("Mock 生成占位视频需要本机 FFmpeg，请检查 FFmpeg 是否在 PATH 中。")

    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"color=c={bg_color}:s=1080x1920:d={duration_sec}",
        "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo",
        "-t", str(duration_sec),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
        str(out_path),
        "-loglevel", "error",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg 生成 Mock Hook 失败: {res.stderr}")
    return out_path


def generate_ai_hook(
    product: str,
    provider: str,
    prompt: str,
    duration_sec: int = 4,
    reference_image_urls: list[str] | None = None,
) -> dict[str, Any]:
    """
    统一 AI 钩子视频生成入口：
    provider 支持: 'magi2' | 'seedance' | 'mock'
    """
    reference_image_urls = reference_image_urls or []
    provider = provider.lower().strip()

    if provider == "magi2":
        base_url = os.getenv("MAGI2_API_BASE_URL", "").strip()
        api_key = os.getenv("MAGI2_API_KEY", "").strip()
        model = os.getenv("MAGI2_MODEL", "magi-2").strip()
        if base_url and api_key:
            payload = {
                "model": model,
                "prompt": prompt,
                "duration": duration_sec,
                "aspect_ratio": "9:16",
                "native_audio": True,
                "reference_images": reference_image_urls,
            }
            headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
            with httpx.Client(timeout=120.0) as client:
                resp = client.post(f"{base_url.rstrip('/')}/videos/generations", json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            return {
                "mode": "live",
                "provider": "magi2",
                "status": "submitted",
                "raw_response": data,
                "message": "已成功提交至 MAGI-2 真实 API 生成任务。",
            }

    elif provider == "seedance":
        base_url = os.getenv("SEEDANCE_API_BASE_URL", "").strip()
        api_key = os.getenv("SEEDANCE_API_KEY", "").strip()
        model = os.getenv("SEEDANCE_MODEL", "seedance-2.5").strip()
        if base_url and api_key:
            payload = {
                "model": model,
                "prompt": prompt,
                "duration": duration_sec,
                "ratio": "9:16",
                "image_urls": reference_image_urls,
            }
            headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
            with httpx.Client(timeout=120.0) as client:
                resp = client.post(f"{base_url.rstrip('/')}/contents/generations/tasks", json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            return {
                "mode": "live",
                "provider": "seedance",
                "status": "submitted",
                "raw_response": data,
                "message": "已成功提交至 Seedance 2.5 真实 API 生成任务。",
            }

    # 未填真实 API Key 或显式选 mock -> 自动走本地 Mock 占位生成，保证工作流全链路立即可测
    clip_path = _generate_mock_hook_mp4(product, provider, duration_sec, prompt)
    return {
        "mode": "mock",
        "provider": provider,
        "status": "ready",
        "saved_path": str(clip_path),
        "clip_name": clip_path.name,
        "message": (
            f"当前未配置 {provider.upper()} 真实 API Key，已自动以 Mock 模式生成 {duration_sec}s 竖屏占位 AI 钩子并入库到 "
            f"assets/{product}/01_Hook/{clip_path.name}。后续在 .env 填入真实 Key 后将自动切换为真实 AI 生成。"
        ),
    }


def push_to_publish_software(
    video_id: str,
    product: str,
    video_path: str,
    caption: str,
    hashtags: list[str],
    account_group: str,
    schedule_time_est: str | None = None,
) -> dict[str, Any]:
    """
    统一多账号发布软件 API 推送入口：
    - 配置了 PUBLISH_API_BASE_URL + PUBLISH_API_KEY 时，直接 POST 到你的发布软件 API；
    - 未配置时写入本地 output/publish_queue.json 作为待发队列模拟验证。
    """
    base_url = os.getenv("PUBLISH_API_BASE_URL", "").strip()
    api_key = os.getenv("PUBLISH_API_KEY", "").strip()
    draft_only = os.getenv("PUBLISH_DRAFT_ONLY", "true").lower() != "false"

    task_payload = {
        "queued_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "video_id": video_id,
        "product": product,
        "video_path": video_path,
        "caption": caption,
        "hashtags": hashtags,
        "account_group": account_group,
        "schedule_time_est": schedule_time_est or "AUTO_PEAK_WINDOW",
        "draft_only": draft_only,
        "status": "pending_review" if draft_only else "ready_to_publish",
    }

    if base_url and api_key:
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(f"{base_url.rstrip('/')}/tasks/publish", json=task_payload, headers=headers)
            resp.raise_for_status()
            return {
                "mode": "live",
                "status": "pushed",
                "draft_only": draft_only,
                "remote_response": resp.json(),
                "message": "已成功推送至多账号发布软件 API。",
            }

    queue_file = ROOT_DIR / "output" / "publish_queue.json"
    queue_file.parent.mkdir(parents=True, exist_ok=True)
    queue: list[dict[str, Any]] = []
    if queue_file.exists():
        try:
            queue = json.loads(queue_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            queue = []
    queue.append(task_payload)
    queue_file.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "mode": "mock",
        "status": task_payload["status"],
        "draft_only": draft_only,
        "queue_file": str(queue_file),
        "queue_size": len(queue),
        "message": (
            "当前未配置发布软件真实 API，已写入本地模拟发布待审队列 output/publish_queue.json。"
            "拿到发布软件 API 文档后填入 .env 即可直连。"
        ),
    }
