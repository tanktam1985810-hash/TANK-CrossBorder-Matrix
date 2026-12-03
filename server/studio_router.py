#!/usr/bin/env python3
"""
TANK跨境矩阵 Web Studio 可视化工作台后端路由（FastAPI APIRouter）
- 标记 include_in_schema=False，确保扣子 OpenAPI 插件 Schema 保持 100% 纯净不变。
- 支持本机双击启动（127.0.0.1:8000/studio）与办公室局域网共享主机多电脑免安装直连！
"""

import csv
import json
import os
import re
import socket
import sys
import threading
import traceback
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

SERVER_DIR = Path(__file__).resolve().parent
ROOT_DIR = SERVER_DIR.parent
STUDIO_DIR = SERVER_DIR / "studio"
SCRIPTS_DIR = ROOT_DIR / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

import auto_slice_pool  # noqa: E402
import batch_mix  # noqa: E402
import compliance_checker  # noqa: E402
import grid_splitter  # noqa: E402
import kie_ai_hook  # noqa: E402
import package_release  # noqa: E402
import providers  # noqa: E402

router = APIRouter(include_in_schema=False)

# 内存异步任务表（适合单机 / 办公室共享主机实时轮询出片进度）
JOBS: dict[str, dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _detect_lan_ip() -> str:
    """优先返回真实局域网 IP（192.168.x.x / 10.x.x.x），跳过 VPN/Clash 虚拟网卡 198.18.x.x"""
    candidates: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith(("127.", "169.254.", "198.18.", "198.19.")):
                candidates.append(ip)
    except Exception:
        pass
    for prefix in ("192.168.", "10.", "172."):
        for ip in candidates:
            if ip.startswith(prefix):
                return ip
    if candidates:
        return candidates[0]
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if not ip.startswith(("198.18.", "198.19.")):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def _safe_slug(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", raw.strip()).strip("_")
    return cleaned or "custom_sku"


def _create_job(kind: str, title: str) -> str:
    job_id = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[job_id] = {
            "job_id": job_id,
            "kind": kind,
            "title": title,
            "status": "running",
            "created_at": datetime.now().strftime("%H:%M:%S"),
            "message": "任务已启动，正在处理中...",
            "result": None,
            "error": "",
        }
    return job_id


def _update_job(job_id: str, **kwargs):
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(kwargs)


def _list_rendered_videos(limit: int = 24) -> list[dict[str, Any]]:
    out_dir = ROOT_DIR / "output" / "rendered_mp4"
    if not out_dir.exists():
        return []
    files = sorted(
        [p for p in out_dir.iterdir() if p.is_file() and p.suffix.lower() == ".mp4"],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )[:limit]
    items = []
    for p in files:
        st = p.stat()
        items.append({
            "filename": p.name,
            "size_mb": round(st.st_size / 1024 / 1024, 2),
            "updated_at": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "play_url": f"/media/rendered/{p.name}",
            "download_url": f"/media/rendered/{p.name}?download=1",
        })
    return items


# -------------------- 页面与媒体流 --------------------

@router.get("/", response_class=RedirectResponse)
def studio_root_redirect():
    return RedirectResponse(url="/studio")


@router.get("/studio", response_class=HTMLResponse)
def studio_home():
    index_file = STUDIO_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Studio UI index.html not found")
    return HTMLResponse(content=index_file.read_text(encoding="utf-8"))


@router.get("/media/rendered/{filename}")
def serve_rendered_video(filename: str, download: int = 0):
    safe = Path(filename).name
    target = ROOT_DIR / "output" / "rendered_mp4" / safe
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="成片文件不存在")
    headers = {"Content-Disposition": f'attachment; filename="{safe}"'} if download else None
    return FileResponse(str(target), media_type="video/mp4", headers=headers)


@router.get("/media/hooks/{product}/{filename}")
def serve_hook_video(product: str, filename: str, download: int = 0):
    safe_prod = _safe_slug(product)
    safe_file = Path(filename).name
    for sub in ("01_AI_Hook", "01_Creator_Hook", "01_Hook"):
        target = ROOT_DIR / "assets" / safe_prod / sub / safe_file
        if target.exists() and target.is_file():
            headers = {"Content-Disposition": f'attachment; filename="{safe_file}"'} if download else None
            return FileResponse(str(target), media_type="video/mp4", headers=headers)
    raise HTTPException(status_code=404, detail="钩子素材不存在")


@router.get("/media/grid/{folder}/{filename}")
def serve_grid_image(folder: str, filename: str):
    safe_dir = Path(folder).name
    safe_file = Path(filename).name
    target = ROOT_DIR / "output" / "grid_splits" / safe_dir / safe_file
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="切图不存在")
    return FileResponse(str(target))


# -------------------- 驾驶舱总览与异步任务查询 --------------------

@router.get("/api/studio/overview")
def studio_overview():
    cfg = batch_mix.load_products_config()
    log_file = ROOT_DIR / "logs" / "used_combos.csv"
    products_info = []

    for code, meta in cfg.items():
        pdir = ROOT_DIR / "assets" / code
        history = batch_mix.load_usage_history(log_file, code, recent_window=6)
        used_hooks = history["used_hooks_ever"]

        stage_counts = {}
        for st in ["01_Creator_Hook", "01_AI_Hook", "01_Hook", "02_Pain", "03_Product", "04_CTA", "05_Proof", "06_Offer"]:
            files = batch_mix.list_media(pdir / st, batch_mix.VIDEO_EXTS)
            stage_counts[st] = len(files)

        ai_files = batch_mix.list_media(pdir / "01_AI_Hook", batch_mix.VIDEO_EXTS)
        unused_ai = [p.name for p in ai_files if p.name not in used_hooks]
        creator_files = [p.name for p in batch_mix.list_media(pdir / "01_Creator_Hook", batch_mix.VIDEO_EXTS)]

        products_info.append({
            "code": code,
            "name": meta.get("name", code),
            "category": meta.get("category", "supplements"),
            "default_channel": meta.get("default_channel", "tiktok_shop"),
            "stage_counts": stage_counts,
            "unused_ai_hooks": unused_ai,
            "creator_hooks": creator_files,
            "total_clips": sum(stage_counts.values()),
            "produced_history": history["product_total"],
        })

    lan_ip = _detect_lan_ip()
    port = int(os.getenv("SERVER_PORT", "8000"))
    return {
        "brand": "TANK跨境矩阵",
        "lan_url": f"http://{lan_ip}:{port}/studio",
        "local_url": f"http://127.0.0.1:{port}/studio",
        "kie_configured": bool(os.getenv("KIE_API_KEY", "").strip()),
        "quota": providers.get_quota_status(),
        "products": products_info,
        "rendered_videos": _list_rendered_videos(24),
        "recent_jobs": list(reversed(list(JOBS.values())))[:12],
    }


@router.get("/api/studio/jobs/{job_id}")
def studio_job_status(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    return job


# -------------------- 1. 合规检测 --------------------

class StudioComplianceReq(BaseModel):
    text: str = Field(..., min_length=1)
    category: str = Field(default="supplements")
    channel: str = Field(default="tiktok_shop")


@router.post("/api/studio/compliance")
def studio_compliance_check(req: StudioComplianceReq):
    findings = compliance_checker.check_text(req.text, category=req.category, channel=req.channel)
    fatal = [f for f in findings if "致命" in f["level"]]
    return {
        "passed": len(fatal) == 0,
        "fatal_count": len(fatal),
        "total_findings": len(findings),
        "findings": findings,
    }


# -------------------- 2. 一键出片（TikTok 15s / Meta 30-60s / 剪映草稿） --------------------

class StudioProduceReq(BaseModel):
    product: str = Field(..., min_length=1)
    count: int = Field(default=1, ge=1, le=15)
    engine: str = Field(default="ffmpeg")  # ffmpeg / jianying / plan
    ad_format: str = Field(default="tiktok_15s")  # tiktok_15s / meta_long
    aspect: str = Field(default="9:16")  # 9:16 / 4:5 / 1:1
    hook_source: str = Field(default="auto")  # auto / creator / ai / real
    scene_tag: str = Field(default="")
    max_overlap: int = Field(default=0, ge=0, le=3)
    keep_hook_audio: bool = Field(default=True)
    hook_banner: str = Field(default="")
    vo_script: str = Field(default="")
    tts_voice: str = Field(default="female_energetic")
    burn_subtitles: bool = Field(default=True)
    category: str = Field(default="")
    channel: str = Field(default="")
    draft_dir: str = Field(default="")


@router.post("/api/studio/produce")
def studio_produce(req: StudioProduceReq):
    meta = batch_mix.get_product_meta(req.product)
    eff_category = req.category or meta.get("category", "supplements")
    eff_channel = req.channel or ("meta_dtc" if req.ad_format == "meta_long" else meta.get("default_channel", "tiktok_shop"))

    if req.vo_script.strip():
        findings = compliance_checker.check_text(req.vo_script, category=eff_category, channel=eff_channel)
        fatal = [f for f in findings if "致命" in f["level"]]
        if fatal:
            raise HTTPException(
                status_code=422,
                detail=f"脚本命中 [{eff_category}/{eff_channel}] 合规红线：{fatal[0]['matched']} -> {fatal[0]['reason']}",
            )

    job_id = _create_job("produce", f"批量出片：{req.product} × {req.count}条 ({req.ad_format} / {req.aspect})")

    def _worker():
        try:
            _update_job(job_id, message="正在执行防同质化与场景匹配选片...")
            combos = batch_mix.build_unique_combos(
                product=req.product,
                count=req.count,
                max_overlap=req.max_overlap,
                prefer_ai_hook=(req.hook_source != "real"),
                scene_tag=req.scene_tag,
                hook_source=req.hook_source,
                ad_format=req.ad_format,
                category=eff_category,
                channel=eff_channel,
            )

            if req.engine == "jianying":
                draft_dir = req.draft_dir.strip() or os.getenv("JIANYING_DRAFT_DIR", "").strip() or (
                    str(Path(os.environ.get("LOCALAPPDATA", "")) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft")
                )
                _update_job(job_id, message=f"正在写入剪映草稿目录：{draft_dir} ...")
                batch_mix.export_jianying_or_capcut(combos, "jianying", draft_dir)
            elif req.engine == "ffmpeg":
                _update_job(job_id, message=f"正在渲染 {len(combos)} 条 {req.aspect} 成片（TTS配音 + 安全区字幕 + 响度均衡）...")
                batch_mix.export_ffmpeg(
                    combos,
                    vo_script=req.vo_script,
                    tts_voice=req.tts_voice,
                    burn_subtitles=req.burn_subtitles,
                    keep_hook_audio=req.keep_hook_audio,
                    hook_banner_override=req.hook_banner,
                    aspect=req.aspect,
                    category=eff_category,
                    channel=eff_channel,
                )

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            records = []
            produced_items = []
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
                    "hook_text": req.hook_banner.strip() or item["hook_text"],
                    "speed": item["speed"],
                    "engine": f"{req.engine}:{req.ad_format}:{req.aspect}",
                })
                mp4_name = f"{item['video_id']}.mp4"
                produced_items.append({
                    "video_id": item["video_id"],
                    "hook_origin": item.get("hook_origin", "real"),
                    "clips": [c.name for c in item["clips"]],
                    "play_url": f"/media/rendered/{mp4_name}" if req.engine == "ffmpeg" else "",
                    "download_url": f"/media/rendered/{mp4_name}?download=1" if req.engine == "ffmpeg" else "",
                })

            batch_mix.append_used_log(ROOT_DIR / "logs" / "used_combos.csv", records)
            _update_job(
                job_id,
                status="done",
                message=f"成功生成 {len(produced_items)} 条不重复成片！",
                result={"items": produced_items},
            )
        except Exception as exc:
            _update_job(job_id, status="error", message=str(exc), error=traceback.format_exc()[-600:])

    threading.Thread(target=_worker, daemon=True).start()
    return {"job_id": job_id, "status": "running"}


# -------------------- 3. Kie.ai AI 开头钩子工坊 --------------------

@router.post("/api/studio/ai-hook")
async def studio_generate_ai_hook(
    product: str = Form(...),
    prompt: str = Form(...),
    scene_tag: str = Form("S01_Kitchen"),
    duration: int = Form(4),
    aspect_ratio: str = Form("9:16"),
    category: str = Form("supplements"),
    channel: str = Form("tiktok_shop"),
    ref_image: UploadFile | None = File(None),
):
    findings = compliance_checker.check_text(prompt, category=category, channel=channel)
    fatal = [f for f in findings if "致命" in f["level"]]
    if fatal:
        raise HTTPException(
            status_code=422,
            detail=f"AI 提示词命中 [{category}/{channel}] 合规红线：{fatal[0]['matched']} -> {fatal[0]['reason']}",
        )

    saved_ref: Path | None = None
    if ref_image and ref_image.filename:
        ref_dir = ROOT_DIR / "output" / "_studio_uploads"
        ref_dir.mkdir(parents=True, exist_ok=True)
        safe_fn = SAFE_NAME_RE.sub("_", Path(ref_image.filename).name)
        saved_ref = ref_dir / f"{datetime.now().strftime('%H%M%S')}_{safe_fn}"
        saved_ref.write_bytes(await ref_image.read())

    job_id = _create_job("ai_hook", f"AI 钩子生成：{product} ({scene_tag}, {duration}s)")

    def _worker():
        try:
            _update_job(job_id, message="正在上传参考图并提交 Kie.ai Seedance 2.0 / MAGI-2 生成（通常需 2~4 分钟）...")
            res = kie_ai_hook.generate_kie_hook(
                product=product,
                prompt=prompt,
                ref_images=[saved_ref] if saved_ref else [],
                duration=duration,
                aspect_ratio=aspect_ratio,
                generate_audio=True,
                scene_tag=scene_tag,
                category=category,
                channel=channel,
            )
            clip_name = res["clip_name"]
            _update_job(
                job_id,
                status="done",
                message=f"AI 开头钩子已入库独占池：{clip_name}",
                result={
                    "clip_name": clip_name,
                    "model": res["model"],
                    "play_url": f"/media/hooks/{product}/{clip_name}",
                    "download_url": f"/media/hooks/{product}/{clip_name}?download=1",
                },
            )
        except Exception as exc:
            _update_job(job_id, status="error", message=str(exc), error=traceback.format_exc()[-600:])

    threading.Thread(target=_worker, daemon=True).start()
    return {"job_id": job_id, "status": "running"}


# -------------------- 4. 网页拖拽上传素材 & 原片自动拆条 --------------------

@router.post("/api/studio/upload-clip")
async def studio_upload_clip(
    product: str = Form(...),
    stage: str = Form(...),
    scene_tag: str = Form(""),
    file: UploadFile = File(...),
):
    allowed_stages = {"01_Creator_Hook", "01_AI_Hook", "01_Hook", "02_Pain", "03_Product", "04_CTA", "05_Proof", "06_Offer"}
    if stage not in allowed_stages:
        raise HTTPException(status_code=400, detail=f"无效分段目录：{stage}")
    safe_prod = _safe_slug(product)
    raw_name = SAFE_NAME_RE.sub("_", Path(file.filename or "clip.mp4").name)
    prefix = f"{scene_tag.strip()}_" if scene_tag.strip() and not raw_name.lower().startswith(scene_tag.strip().lower()) else ""
    dest_dir = ROOT_DIR / "assets" / safe_prod / stage
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file = dest_dir / f"{prefix}{raw_name}"
    dest_file.write_bytes(await file.read())
    return {
        "uploaded": True,
        "product": safe_prod,
        "stage": stage,
        "filename": dest_file.name,
        "size_mb": round(dest_file.stat().st_size / 1024 / 1024, 2),
    }


class StudioSliceReq(BaseModel):
    product: str = Field(..., min_length=1)
    src_folder: str = Field(..., min_length=2)
    max_slices: int = Field(default=24, ge=1, le=80)
    min_sharpness: float = Field(default=55.0, ge=10.0, le=500.0)


@router.post("/api/studio/slice-folder")
def studio_slice_folder(req: StudioSliceReq):
    src = Path(req.src_folder.strip().strip('"').strip("'"))
    if not src.exists():
        raise HTTPException(status_code=400, detail=f"主机上找不到该文件夹：{src}")
    job_id = _create_job("slice", f"4K 原片智能拆条：{req.product} (最多 {req.max_slices} 段)")

    def _worker():
        try:
            _update_job(job_id, message="正在逐条扫描原片并执行防虚焦清晰度筛查...")
            created = auto_slice_pool.slice_pool(
                src_dir=src,
                product=req.product,
                max_slices=req.max_slices,
                clip_dur=4.2,
                min_sharpness=req.min_sharpness,
            )
            _update_job(job_id, status="done", message=f"智能扩库完成：成功新增 {created} 段高清切片！", result={"created": created})
        except Exception as exc:
            _update_job(job_id, status="error", message=str(exc), error=traceback.format_exc()[-600:])

    threading.Thread(target=_worker, daemon=True).start()
    return {"job_id": job_id, "status": "running"}


# -------------------- 5. 动态新增多品类 SKU --------------------

class StudioAddProductReq(BaseModel):
    code: str = Field(..., min_length=2)
    name: str = Field(..., min_length=1)
    category: str = Field(default="digital_tech")  # supplements / health_tech / digital_tech
    default_channel: str = Field(default="meta_dtc")


@router.post("/api/studio/add-product")
def studio_add_product(req: StudioAddProductReq):
    code = _safe_slug(req.code).lower()
    cfg_path = ROOT_DIR / "products_config.json"
    data = {"products": batch_mix.load_products_config()}
    data["products"][code] = {
        "name": req.name.strip(),
        "category": req.category,
        "default_channel": req.default_channel,
        "default_hooks": [f"Why everyone is switching to {req.name.strip()}"],
    }
    cfg_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    batch_mix.init_workspace([code])
    return {"added": True, "code": code, "product": data["products"][code]}


# -------------------- 6. 达人授权台账管理 --------------------

@router.get("/api/studio/creator-rights")
def studio_get_creator_rights():
    rights_csv = ROOT_DIR / "logs" / "creator_rights.csv"
    if not rights_csv.exists():
        batch_mix.init_workspace()
    rows = []
    today = date.today()
    with rights_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            exp = (row.get("expires_on") or "").strip()
            expired = False
            if exp:
                try:
                    expired = date.fromisoformat(exp) < today
                except ValueError:
                    pass
            row["expired"] = expired
            rows.append(row)
    return {"rows": rows}


class StudioCreatorRightReq(BaseModel):
    clip_filename: str = Field(..., min_length=1)
    creator_handle: str = Field(..., min_length=1)
    product: str = Field(default="krill_oil")
    authorized_channels: str = Field(default="tiktok_shop+meta_dtc")
    expires_on: str = Field(..., min_length=8)
    spark_or_whitelisting_code: str = Field(default="")
    notes: str = Field(default="")


@router.post("/api/studio/creator-rights")
def studio_add_creator_right(req: StudioCreatorRightReq):
    rights_csv = ROOT_DIR / "logs" / "creator_rights.csv"
    if not rights_csv.exists():
        batch_mix.init_workspace()
    fieldnames = ["clip_filename", "creator_handle", "product", "authorized_channels", "expires_on", "spark_or_whitelisting_code", "notes"]
    with rights_csv.open("a", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writerow(req.model_dump())
    return {"saved": True}


# -------------------- 7. 宫格图一键切图 --------------------

@router.post("/api/studio/grid-split")
async def studio_grid_split(
    rows: int = Form(2),
    cols: int = Form(2),
    file: UploadFile = File(...),
):
    up_dir = ROOT_DIR / "output" / "_studio_uploads"
    up_dir.mkdir(parents=True, exist_ok=True)
    safe_fn = SAFE_NAME_RE.sub("_", Path(file.filename or "grid.png").name)
    src_img = up_dir / f"{datetime.now().strftime('%H%M%S')}_{safe_fn}"
    src_img.write_bytes(await file.read())

    out_folder_name = f"split_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    out_dir = ROOT_DIR / "output" / "grid_splits" / out_folder_name
    out_paths = grid_splitter.split_grid_image(src_img, rows=rows, cols=cols, out_dir=out_dir)
    return {
        "count": len(out_paths),
        "images": [f"/media/grid/{out_folder_name}/{p.name}" for p in out_paths],
    }


# -------------------- 8. 公司专属下载中心（免 GitHub、带口令保护） --------------------

def _expected_download_key() -> str:
    return os.getenv("TEAM_DOWNLOAD_KEY", "tank2026").strip()


@router.get("/download", response_class=HTMLResponse)
def studio_download_page():
    ver = package_release.get_version_tag()
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>TANK跨境矩阵 · 团队安装包下载中心</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
      background: #f5f6fa;
      color: #0f172a;
      min-height: 100vh;
      display: grid;
      place-items: center;
      padding: 24px;
    }}
    .card {{
      width: 100%;
      max-width: 520px;
      background: #ffffff;
      border: 1px solid #e6e9f0;
      border-radius: 22px;
      padding: 34px 32px;
      box-shadow: 0 18px 46px rgba(15, 23, 42, 0.08);
    }}
    .top {{ display: flex; align-items: center; gap: 12px; margin-bottom: 18px; }}
    .logo {{
      width: 40px; height: 40px; border-radius: 12px;
      background: linear-gradient(135deg, #111827, #4f46e5);
      color: #fff; display: grid; place-items: center; font-size: 19px; font-weight: 800;
    }}
    h1 {{ font-size: 20px; font-weight: 800; letter-spacing: -0.2px; }}
    .ver {{ font-size: 12px; color: #64748b; margin-top: 2px; }}
    .desc {{ font-size: 13.5px; color: #475569; line-height: 1.65; margin-bottom: 22px; }}
    label {{ display: block; font-size: 12.5px; font-weight: 700; color: #334155; margin-bottom: 7px; }}
    input {{
      width: 100%; padding: 12px 14px; border: 1.5px solid #d5dce6; border-radius: 12px;
      font-size: 14px; outline: none; margin-bottom: 12px;
    }}
    input:focus {{ border-color: #4f46e5; }}
    button {{
      width: 100%; padding: 13px 18px; border: none; border-radius: 12px;
      background: linear-gradient(135deg, #111827, #4f46e5);
      color: #fff; font-size: 15px; font-weight: 700; cursor: pointer;
      box-shadow: 0 8px 20px rgba(79, 70, 229, 0.24);
    }}
    button:hover {{ filter: brightness(1.06); }}
    .err {{ display: none; margin-top: 10px; font-size: 12.5px; color: #b91c1c; background: #fef2f2; border: 1px solid #fecaca; padding: 9px 12px; border-radius: 10px; }}
    .steps {{
      margin-top: 24px; padding-top: 20px; border-top: 1px solid #eef1f6;
      display: flex; flex-direction: column; gap: 10px; font-size: 13px; color: #334155;
    }}
    .step {{ display: flex; gap: 10px; align-items: flex-start; line-height: 1.55; }}
    .num {{
      width: 22px; height: 22px; border-radius: 7px; background: #eef2ff; color: #4f46e5;
      font-size: 12px; font-weight: 800; display: inline-grid; place-items: center; flex-shrink: 0; margin-top: 1px;
    }}
    code {{ background: #f1f5f9; padding: 2px 6px; border-radius: 6px; font-size: 12px; color: #0f172a; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="top">
      <div class="logo">T</div>
      <div>
        <h1>TANK跨境矩阵 · 同事安装包</h1>
        <div class="ver">最新版本：{ver} · Windows 10/11 免梯子国内高速版</div>
      </div>
    </div>
    <p class="desc">团队内部专用下载通道（免访问 GitHub）。内置合规防火墙、4K 自动拆条、TikTok 15s / Meta 长广告零重叠混剪与一键更新器。</p>
    <label for="dlKey">团队下载口令</label>
    <input id="dlKey" type="password" placeholder="请输入负责人提供的团队口令" onkeydown="if(event.key==='Enter') startDownload()" />
    <button onclick="startDownload()">⬇️ 下载最新版安装包 (.zip)</button>
    <div id="errBox" class="err"></div>

    <div class="steps">
      <div class="step"><span class="num">1</span><div>下载后右键解压到纯英文路径，例如 <code>D:\\TANK_CrossBorder_Matrix</code></div></div>
      <div class="step"><span class="num">2</span><div>双击 <code>0_剪辑电脑首次安装点我.bat</code>（国内清华源高速安装，免重启，看到全绿体检即可用）</div></div>
      <div class="step"><span class="num">3</span><div>日常双击 <code>2_点我批量生成剪映草稿或成片.bat</code> 或 <code>00_点我打开TANK跨境矩阵工作台.bat</code>；以后更新双击 <code>9_点我一键更新到最新版.bat</code></div></div>
    </div>
  </div>
  <script>
    async function startDownload() {{
      const key = document.getElementById("dlKey").value.trim();
      const err = document.getElementById("errBox");
      err.style.display = "none";
      if (!key) {{ err.textContent = "请输入团队下载口令"; err.style.display = "block"; return; }}
      const url = "/download/tank-matrix.zip?key=" + encodeURIComponent(key);
      try {{
        const check = await fetch(url, {{ method: "HEAD" }});
        if (!check.ok) {{
          err.textContent = check.status === 403 ? "口令不正确，请向负责人确认后再试。" : "下载服务暂不可用（HTTP " + check.status + "）";
          err.style.display = "block";
          return;
        }}
        window.location.href = url;
      }} catch (e) {{
        err.textContent = "网络异常：" + e.message;
        err.style.display = "block";
      }}
    }}
  </script>
</body>
</html>"""
    return HTMLResponse(content=html)


@router.api_route("/download/tank-matrix.zip", methods=["GET", "HEAD"])
def studio_download_zip(key: str = ""):
    expected = _expected_download_key()
    if expected and key.strip() != expected:
        raise HTTPException(status_code=403, detail="团队下载口令无效（Invalid download key）")
    zip_path, _, _ = package_release.build_clean_zip()
    return FileResponse(
        str(zip_path),
        media_type="application/zip",
        filename="TANK_CrossBorder_Matrix_TeamPack.zip",
    )
