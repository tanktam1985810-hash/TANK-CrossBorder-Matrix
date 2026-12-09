#!/usr/bin/env python3
"""
TASTAKE Kie.ai 视频生成适配器 (支持 MAGI-2 参考图锁定产品 + 原生同步人声/环境音)
一键完成：
  1. 合规防火墙预检（拦截违规词，避免花冤枉钱）
  2. 上传本地真实产品包装图至 Kie.ai File Upload API，获取公网参考图 URL
  3. 调用 Kie.ai createTask (默认 magi-2/reference-to-video, 9:16 竖屏, 原生音画)
  4. 自动轮询 recordInfo 直至成片就绪，下载 MP4 直接入库 assets/<product>/01_AI_Hook/

用法示例：
  python scripts/kie_ai_hook.py --product krill_oil --ref-image "assets/carousel_buckets/krill_oil/01_clean_product/REAL_box_wellness.png" --prompt "..." --duration 5
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))
import compliance_checker  # noqa: E402

load_dotenv(ROOT_DIR / ".env")

AI_VIDEO_MODELS = [
    {
        "id": "bytedance/seedance-2",
        "provider": "kie",
        "name": "字节 Seedance 2.0（Kie.ai · 主力推荐）",
        "badge": "原生音画 · 参考图锁包装",
        "desc": "实测跑通！最适合美区真人 UGC 惊喜开头，保留包装细节并自带地道美音。",
    },
    {
        "id": "magi-2/reference-to-video",
        "provider": "kie",
        "name": "MAGI-2 Reference（Kie.ai）",
        "badge": "自然光影 · 多图参考",
        "desc": "适合产品开箱、真实手持镜头与柔和自然光场景。",
    },
    {
        "id": "kling-3.0/video",
        "provider": "kie",
        "name": "可灵 Kling 3.0 Pro（Kie.ai）",
        "badge": "电影质感 · 物理极稳",
        "desc": "高质感产品微距、倒出/开盖/材质反光特写与丝滑运镜。",
    },
    {
        "id": "veo3_fast",
        "provider": "kie",
        "name": "Google Veo 3 Fast（Kie.ai）",
        "badge": "极速出片 · 音画同步",
        "desc": "欧美实景生活化氛围与人物表演自然，出片速度快。",
    },
    {
        "id": "fal:fal-ai/kling-video/v2/master/image-to-video",
        "provider": "fal",
        "name": "可灵 2.0 Master（Fal.ai 直连）",
        "badge": "图生视频 · 海外高速",
        "desc": "通过 Fal.ai Key 直连可灵 2.0 Master，适合首帧产品图动画化。",
    },
    {
        "id": "fal:fal-ai/minimax-video/image-to-video",
        "provider": "fal",
        "name": "海螺 MiniMax（Fal.ai 直连）",
        "badge": "流畅动态 · 表情生动",
        "desc": "通过 Fal.ai Key 直连 MiniMax，人物情绪与手部动作连贯自然。",
    },
]


def _kie_jobs_base() -> str:
    return os.getenv("KIE_API_BASE_URL", "https://api.kie.ai/api/v1/jobs").rstrip("/")


def _kie_upload_url() -> str:
    return os.getenv("KIE_UPLOAD_URL", "https://kieai.redpandaai.co/api/file-stream-upload")


def _get_api_key() -> str:
    key = os.getenv("KIE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("未检测到 KIE_API_KEY！请在工作台「AI 视频引擎 → API 密钥配置」中填入 Kie.ai Key。")
    return key


def _generate_via_fal(
    *,
    product: str,
    prompt: str,
    fal_model: str,
    ref_images: list[Path] | None = None,
    duration: int = 5,
    aspect_ratio: str = "9:16",
    scene_tag: str = "",
    poll_interval: int = 6,
    timeout_sec: int = 420,
) -> dict:
    """支持通过 Fal.ai Queue API 直连可灵 / MiniMax 等海外视频模型"""
    fal_key = os.getenv("FAL_KEY", "").strip()
    if not fal_key:
        raise RuntimeError("未检测到 FAL_KEY！请在工作台「AI 视频引擎 → API 密钥配置」中填入 Fal.ai Key。")

    headers = {"Authorization": f"Key {fal_key}", "Content-Type": "application/json"}
    payload: dict = {
        "prompt": prompt,
        "aspect_ratio": aspect_ratio,
        "duration": "5" if int(duration) <= 5 else "10",
    }
    if ref_images:
        import base64
        img_p = ref_images[0]
        mime = "image/png" if img_p.suffix.lower() == ".png" else "image/jpeg"
        b64 = base64.b64encode(img_p.read_bytes()).decode("ascii")
        payload["image_url"] = f"data:{mime};base64,{b64}"

    submit_url = f"https://queue.fal.run/{fal_model.lstrip('/')}"
    with httpx.Client(timeout=60.0) as client:
        r = client.post(submit_url, headers=headers, json=payload)
        r.raise_for_status()
        sub = r.json()
        status_url = sub.get("status_url")
        response_url = sub.get("response_url")
        req_id = sub.get("request_id", "fal")
        if not status_url or not response_url:
            raise RuntimeError(f"Fal.ai 提交任务未返回轮询地址：{sub}")

        t0 = time.time()
        while time.time() - t0 < timeout_sec:
            sr = client.get(status_url, headers=headers)
            sr.raise_for_status()
            st = (sr.json().get("status") or "").upper()
            if st == "COMPLETED":
                break
            if st in {"FAILED", "CANCELLED"}:
                raise RuntimeError(f"Fal.ai 生成失败：{sr.json()}")
            time.sleep(poll_interval)
        else:
            raise TimeoutError(f"Fal.ai 生成超时（>{timeout_sec}s）")

        rr = client.get(response_url, headers=headers)
        rr.raise_for_status()
        res_data = rr.json()
        video_url = ((res_data.get("video") or {}).get("url")) or res_data.get("video_url")
        if not video_url:
            raise RuntimeError(f"Fal.ai 完成但未返回视频地址：{res_data}")

        hook_dir = ROOT_DIR / "assets" / product / "01_AI_Hook"
        hook_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = fal_model.replace("/", "_").replace("-", "")[:14]
        prefix = f"{scene_tag.strip()}_" if scene_tag.strip() else ""
        out_mp4 = hook_dir / f"{prefix}AIHOOK_fal_{slug}_{ts}.mp4"
        vr = client.get(video_url, timeout=120.0, follow_redirects=True)
        vr.raise_for_status()
        out_mp4.write_bytes(vr.content)

    return {
        "task_id": req_id,
        "model": f"fal:{fal_model}",
        "video_url": video_url,
        "saved_path": str(out_mp4),
        "clip_name": out_mp4.name,
        "reference_urls": [],
    }


def upload_reference_image(image_path: Path, api_key: str) -> str:
    """上传本地产品参考图到 Kie.ai 临时图床（大图自动压缩至 1440px 内防超时），返回 downloadUrl"""
    if not image_path.exists():
        raise FileNotFoundError(f"参考图不存在：{image_path}")

    upload_path = image_path
    tmp_jpg: Path | None = None
    try:
        if image_path.stat().st_size > 1_800_000 or image_path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            from PIL import Image
            im = Image.open(image_path).convert("RGB")
            im.thumbnail((1440, 1440))
            tmp_jpg = image_path.parent / f"_compressed_{image_path.stem}.jpg"
            im.save(tmp_jpg, format="JPEG", quality=90, optimize=True)
            upload_path = tmp_jpg
    except Exception:
        upload_path = image_path

    headers = {"Authorization": f"Bearer {api_key}"}
    mime = "image/png" if upload_path.suffix.lower() == ".png" else "image/jpeg"
    last_err: Exception | None = None
    body: dict = {}
    try:
        for attempt in range(2):
            try:
                with upload_path.open("rb") as f:
                    files = {"file": (upload_path.name, f, mime)}
                    data = {"uploadPath": "tastake/product-refs", "fileName": upload_path.name}
                    with httpx.Client(timeout=60.0) as client:
                        resp = client.post(_kie_upload_url(), headers=headers, files=files, data=data)
                        if resp.status_code in (401, 403):
                            raise RuntimeError("Kie.ai 密钥无效或已过期（HTTP 401/403），请在工作台右上角「填入 AI 密钥」更换最新有效的 KIE_API_KEY！")
                        resp.raise_for_status()
                        body = resp.json()
                last_err = None
                break
            except RuntimeError:
                raise
            except Exception as exc:
                last_err = exc
                time.sleep(1.5)
        if last_err is not None:
            raise RuntimeError(f"产品参考图上传 Kie.ai 失败（请检查网络/代理或密钥）：{last_err}") from last_err
    finally:
        if tmp_jpg and tmp_jpg.exists():
            tmp_jpg.unlink(missing_ok=True)

    # 兼容 Kie.ai 返回结构：data.downloadUrl / data.fileUrl / downloadUrl
    d = body.get("data") if isinstance(body.get("data"), dict) else body
    url = d.get("downloadUrl") or d.get("fileUrl") or d.get("url")
    if not url:
        msg = body.get("msg") or body.get("message") or str(body)
        raise RuntimeError(f"参考图上传未返回可用地址（{msg}），请检查 KIE_API_KEY 是否有效或有余额。")
    return str(url)


def _extract_video_urls(task_info: dict) -> list[str]:
    urls: list[str] = []
    if isinstance(task_info.get("resultUrls"), list):
        urls.extend([u for u in task_info["resultUrls"] if isinstance(u, str)])
    rj = task_info.get("resultJson")
    if isinstance(rj, str) and rj.strip():
        try:
            parsed = json.loads(rj)
            if isinstance(parsed, dict):
                for key in ("resultUrls", "videoUrls", "urls", "videos"):
                    val = parsed.get(key)
                    if isinstance(val, list):
                        urls.extend([u for u in val if isinstance(u, str)])
                for key in ("videoUrl", "url"):
                    val = parsed.get(key)
                    if isinstance(val, str):
                        urls.append(val)
        except Exception:
            pass
    elif isinstance(rj, dict):
        for key in ("resultUrls", "videoUrls", "urls"):
            val = rj.get(key)
            if isinstance(val, list):
                urls.extend([u for u in val if isinstance(u, str)])
    return list(dict.fromkeys(urls))


def generate_kie_hook(
    product: str,
    prompt: str,
    ref_images: list[Path] | None = None,
    ref_urls: list[str] | None = None,
    model: str = "",
    duration: int = 4,
    aspect_ratio: str = "9:16",
    generate_audio: bool = True,
    scene_tag: str = "",
    category: str = "supplements",
    channel: str = "tiktok_shop",
    poll_interval: int = 8,
    timeout_sec: int = 420,
) -> dict:
    # 1. 多品类分渠道合规防火墙拦截
    findings = compliance_checker.check_text(prompt, category=category, channel=channel)
    fatal = [f for f in findings if "致命" in f["level"]]
    if fatal:
        raise ValueError(f"AI 提示词命中 [{category}/{channel}] 合规红线：{fatal[0]['matched']} -> {fatal[0]['reason']}")

    # 1.5 若选择了 Fal.ai 网关模型，直接走 Fal.ai Queue 通道
    if model.strip().startswith("fal:"):
        return _generate_via_fal(
            product=product,
            prompt=prompt,
            fal_model=model.strip()[4:],
            ref_images=ref_images,
            duration=duration,
            aspect_ratio=aspect_ratio,
            scene_tag=scene_tag,
            poll_interval=poll_interval,
            timeout_sec=timeout_sec,
        )

    api_key = _get_api_key()
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    uploaded_urls = list(ref_urls or [])
    for img_path in (ref_images or []):
        print(f"📤 正在上传真实产品参考图至 Kie.ai：{img_path.name} ...")
        u = upload_reference_image(img_path, api_key)
        print(f"✅ 参考图上传成功：{u}")
        uploaded_urls.append(u)

    chosen_model = model.strip() or os.getenv("KIE_DEFAULT_MODEL", "bytedance/seedance-2")
    if model.strip():
        candidate_models = [chosen_model]
    else:
        # 优先支持“真实产品包装参考图锁定 + 原生音画”的模型，自动容错回退
        candidate_models = [
            "bytedance/seedance-2",
            "bytedance/seedance-2-5",
            "magi-2/reference-to-video",
            "kling-3.0/video",
        ]

    def _build_payload(m: str) -> dict:
        if "seedance" in m:
            inp: dict = {
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "duration": int(duration),
                "resolution": "720p",
                "generate_audio": bool(generate_audio),
            }
            if uploaded_urls:
                inp["reference_image_urls"] = uploaded_urls
            return {"model": m, "input": inp}
        if "magi-2" in m:
            inp = {
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "duration": int(duration),
                "generate_audio": bool(generate_audio),
            }
            if uploaded_urls:
                if "image-to-video" in m:
                    inp["first_frame_url"] = uploaded_urls[0]
                else:
                    inp["reference_image_urls"] = uploaded_urls
            return {"model": m, "input": inp}
        if "veo" in m:
            inp = {
                "prompt": prompt,
                "aspectRatio": aspect_ratio,
                "model": m,
            }
            if uploaded_urls:
                inp["imageUrls"] = uploaded_urls
            return {"model": m, "input": inp}
        # Kling 3.0 / 其他通用视频模型（注意 Kling 的 image_urls 是首帧，纯场景脚本不传裁剪盒图做首帧）
        return {
            "model": m,
            "input": {
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "duration": str(int(duration)),
                "sound": bool(generate_audio),
                "mode": "pro",
                "multi_shots": False,
            },
        }

    create_data = {}
    used_model = ""
    with httpx.Client(timeout=60.0) as client:
        for m in candidate_models:
            payload = _build_payload(m)
            print(f"🚀 正在向 Kie.ai 提交任务（模型={m}, 时长={duration}s, 比例={aspect_ratio}, 原生音频={generate_audio}）...", flush=True)
            resp = client.post(f"{_kie_jobs_base()}/createTask", headers=headers, json=payload)
            if resp.status_code in (401, 403):
                raise RuntimeError("Kie.ai 密钥无效或已过期（HTTP 401/403），请在工作台「填入 AI 密钥」更换有效 KIE_API_KEY！")
            if resp.status_code == 402:
                raise RuntimeError("Kie.ai 账户积分余额不足（HTTP 402），请先充值后再生成 AI 视频开头！")
            resp.raise_for_status()
            create_data = resp.json()
            code_val = create_data.get("code")
            if code_val == 200 and (create_data.get("data") or {}).get("taskId"):
                used_model = m
                break
            if code_val in (401, 402, 403):
                raise RuntimeError(f"Kie.ai 鉴权或余额异常（code={code_val}：{create_data.get('msg') or create_data}），请检查 KIE_API_KEY 与余额！")
            print(f"⚠️ 模型 [{m}] 暂不可用或返回异常：{create_data}，尝试下一个备用模型...", flush=True)

    if not used_model:
        raise RuntimeError(f"Kie.ai 所有候选模型均创建失败：{create_data}")
    chosen_model = used_model

    task_id = create_data["data"]["taskId"]
    print(f"🎫 任务已受理！Task ID: {task_id}，正在轮询等待生成...")

    start_ts = time.time()
    task_info: dict = {}
    with httpx.Client(timeout=60.0) as client:
        while time.time() - start_ts < timeout_sec:
            r = client.get(f"{_kie_jobs_base()}/recordInfo", headers=headers, params={"taskId": task_id})
            r.raise_for_status()
            rd = r.json()
            if rd.get("code") != 200:
                print(f"⚠️ 轮询返回异常：{rd}")
                time.sleep(poll_interval)
                continue
            task_info = rd.get("data") or {}
            state = (task_info.get("state") or "").lower()
            elapsed = int(time.time() - start_ts)
            print(f"⏳ [{elapsed:03d}s] 当前状态: {state}", flush=True)
            if state == "success":
                break
            if state in {"fail", "failed", "error"}:
                raise RuntimeError(f"Kie.ai 视频生成失败：{task_info.get('failMsg') or task_info.get('failReason') or task_info}")
            time.sleep(poll_interval)
        else:
            raise TimeoutError(f"等待 Kie.ai 生成超时（>{timeout_sec}s），Task ID: {task_id}")

    video_urls = _extract_video_urls(task_info)
    if not video_urls:
        raise RuntimeError(f"任务显示成功但未找到视频 URL：{task_info}")

    video_url = video_urls[0]
    hook_dir = ROOT_DIR / "assets" / product / "01_AI_Hook"
    hook_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    model_slug = chosen_model.replace("/", "_").replace("-", "")[:14]
    prefix = f"{scene_tag.strip()}_" if scene_tag.strip() else ""
    out_mp4 = hook_dir / f"{prefix}AIHOOK_kie_{model_slug}_{ts}.mp4"

    print(f"⬇️ 正在下载 AI 开头钩子视频：{video_url}")
    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
        vr = client.get(video_url)
        vr.raise_for_status()
        out_mp4.write_bytes(vr.content)

    print(f"🎉 AI 开头钩子已入库独占池：{out_mp4}（大小 {out_mp4.stat().st_size / 1024 / 1024:.2f} MB）")
    return {
        "task_id": task_id,
        "model": chosen_model,
        "video_url": video_url,
        "saved_path": str(out_mp4),
        "clip_name": out_mp4.name,
        "reference_urls": uploaded_urls,
    }


def main():
    parser = argparse.ArgumentParser(description="TASTAKE Kie.ai AI 开头钩子视频生成器（支持全品类 SKU）")
    parser.add_argument("--product", required=True, help="产品代码（支持保健品/健康智能/数码等任意 SKU）")
    parser.add_argument("--category", choices=["supplements", "health_tech", "digital_tech"], default="supplements", help="品类合规模式")
    parser.add_argument("--channel", choices=["tiktok_shop", "meta_dtc"], default="tiktok_shop", help="渠道合规模式")
    parser.add_argument("--prompt", required=True, help="英文视频提示词（必须合规）")
    parser.add_argument("--ref-image", action="append", default=[], help="本地产品参考图路径（可传多张）")
    parser.add_argument("--model", default="", help="Kie.ai 模型名，默认 magi-2/reference-to-video")
    parser.add_argument("--duration", type=int, default=4, help="视频时长（秒，默认 4 秒匹配 15 秒黄金成片）")
    parser.add_argument("--scene", default="", help="场景标签前缀（如 S01_Kitchen / S02_Office / S03_Mall / S05_Bedside），自动写入文件名供混剪同场景衔接")
    parser.add_argument("--aspect-ratio", default="9:16", help="画面比例（默认 9:16 竖屏）")
    parser.add_argument("--no-audio", action="store_true", help="关闭原生音频生成")
    args = parser.parse_args()

    generate_kie_hook(
        product=args.product,
        prompt=args.prompt,
        ref_images=[Path(p) for p in args.ref_image],
        model=args.model,
        duration=args.duration,
        aspect_ratio=args.aspect_ratio,
        generate_audio=not args.no_audio,
        scene_tag=args.scene,
        category=args.category,
        channel=args.channel,
    )


if __name__ == "__main__":
    main()
