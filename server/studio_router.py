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
import shutil
import socket
import subprocess
import sys
import threading
import traceback
import uuid
import zipfile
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
import httpx  # noqa: E402
import kie_ai_hook  # noqa: E402
import package_release  # noqa: E402
import providers  # noqa: E402
import viral_cloner  # noqa: E402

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


@router.get("/easy", response_class=HTMLResponse)
def studio_easy_home():
    easy_file = STUDIO_DIR / "easy.html"
    if not easy_file.exists():
        raise HTTPException(status_code=404, detail="Easy Studio UI easy.html not found")
    return HTMLResponse(content=easy_file.read_text(encoding="utf-8"))


@router.get("/studio-assets/{filename}")
def serve_studio_asset(filename: str):
    safe = Path(filename).name
    target = STUDIO_DIR / safe
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Studio 资源不存在")
    return FileResponse(str(target))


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


@router.get("/media/clone/{clone_id}/{filename}")
def serve_clone_media(clone_id: str, filename: str):
    safe_dir = Path(clone_id).name
    safe_file = Path(filename).name
    target = ROOT_DIR / "output" / "_clone_analysis" / safe_dir / safe_file
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="爆款拉片资源不存在")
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


# -------------------- 0. 通版智能产品自动识别与脚本生成 --------------------

CATEGORY_KEYWORDS = {
    "supplements": [
        "磷虾", "鱼油", "软糖", "维生素", "益生菌", "保健", "补剂", "褪黑素", "专注", "pouch", "krill",
        "omega", "gummy", "gummies", "vitamin", "supplement", "probiotic", "collagen", "magnesium",
        "ashwagandha", "creatine", "protein", "capsule", "softgel", "sleep", "melatonin", "mint tablet",
    ],
    "health_tech": [
        "智能戒指", "监测戒指", "戒指", "手环", "手表", "助眠仪", "按摩", "筋膜枪", "理疗", "体态", "血压", "血氧", "红光",
        "健康监测", "智能健康", "健康智能", "smart ring", "massager", "massage", "red light", "posture", "tracker", "wearable",
        "wellness device", "sleep monitor", "heating pad", "neck massager", "tens",
    ],
    "digital_tech": [
        "充电", "磁吸", "耳机", "音响", "键盘", "鼠标", "支架", "数据线", "移动电源", "充电宝", "数码",
        "相机", "投影", "麦克风", "charger", "magsafe", "earbuds", "headphones", "power bank", "powerbank",
        "keyboard", "mouse", "speaker", "cable", "usb", "gadget", "desk tech", "mic", "projector",
    ],
}

CATEGORY_LABELS = {
    "supplements": "膳食保健品（FDA/TK 严格合规）",
    "health_tech": "健康智能硬件（防医疗器械误判）",
    "digital_tech": "数码 3C 产品（防商标侵权与实测风）",
    "general_ecom": "通用跨境好物（全类目合规）",
}

KNOWN_PRODUCT_ALIASES = [
    (["磷虾", "krill", "2+1", "红宝石"], "krill_oil", "南极磷虾油", "supplements"),
    (["专注", "focus", "pouch", "口含袋", "薄荷袋"], "focus_pouch", "Focus Pouch 专注小袋", "supplements"),
    (["睡眠", "双舱", "sleep", "gumm", "褪黑素"], "sleep_gummies", "活力&睡眠双舱软糖", "supplements"),
    (["智能戒指", "监测戒指", "健康戒指", "smart ring"], "smart_ring", "智能健康戒指", "health_tech"),
    (["按摩", "筋膜枪", "massager"], "smart_massager", "智能便携按摩仪", "health_tech"),
    (["磁吸", "充电宝", "快充", "magsafe", "charger"], "mag_charger", "磁吸快充数码配件", "digital_tech"),
    (["耳机", "earbud", "headphone"], "wireless_earbuds", "无线蓝牙耳机", "digital_tech"),
]


def _expand_script_for_duration(base_vo: str, category: str, channel: str, target_duration: int) -> str:
    """根据用户选择的 15 / 30 / 45 / 60 秒自动扩展合规英文口播段（保证直效逻辑完整、不注水）"""
    if target_duration <= 20:
        return base_vo
    cta_map = {
        "tiktok_shop": "Tap the orange TikTok Shop cart below before this batch sells out.",
        "meta_dtc": "Tap Shop Now below to unlock the bundle deal backed by our 30-day satisfaction guarantee.",
        "youtube": "Check the pinned link in the description below to explore the full bundle and specs.",
    }
    cta = cta_map.get(channel, cta_map["meta_dtc"])
    mid_30 = {
        "supplements": "What actually made me stick with it every single morning is the thoughtful packaging and clean feel—no awkward aftertaste, no giant bottles cluttering the counter, and verified cGMP manufacturing standards.",
        "health_tech": "After wearing it through workdays, workouts, and evenings, the biggest surprise is how lightweight and unobtrusive it feels while syncing clean daily lifestyle insights straight to your phone.",
        "digital_tech": "In real everyday testing, the build quality feels rock-solid, setup takes less than ten seconds, and it immediately replaces bulky gear in both your desk setup and travel bag.",
        "general_ecom": "Once you hold it in person, you immediately notice the thoughtful materials and clean finish—it solves an annoying daily friction point without adding clutter.",
    }
    mid_45 = {
        "supplements": "Even friends who used to forget their daily routine started keeping a pack in their work bag and gym tote because it takes literally five seconds with zero mess.",
        "health_tech": "Whether you are optimizing busy office days or winding down at night, multi-day battery life means you spend zero time babying another charger.",
        "digital_tech": "Instead of wrestling with tangled accessories before every flight or meeting, everything snaps together cleanly so you stay ready anywhere.",
        "general_ecom": "That is why thousands of repeat buyers keep one at home and grab a second one for their office or travel kit.",
    }
    mid_60 = "If you have been on the fence waiting for a cleaner, smarter upgrade that actually fits real life, this is the easiest switch you can make this month."

    # 去掉原句尾简短 CTA 再平滑拼接长版结构
    core = re.sub(r"(Tap the orange cart below\.|Tap Shop Now below[^.]*\.)$", "", base_vo).strip()
    parts = [core, mid_30.get(category, mid_30["general_ecom"])]
    if target_duration >= 45:
        parts.append(mid_45.get(category, mid_45["general_ecom"]))
    if target_duration >= 60:
        parts.append(mid_60)
    parts.append(cta)
    return " ".join(parts)


def _auto_recognize_product(raw_text: str, channel: str = "tiktok_shop", variant: int = 0, target_duration: int = 15) -> dict[str, Any]:
    """根据用户随意输入的中文/英文产品名、卖点或脚本，自动识别 SKU、所属品类、合规模式与多角度 15 秒英文草稿"""
    text = (raw_text or "").strip()
    low = text.lower()

    # 1. 优先匹配本地已有配置或常见产品别名
    cfg = batch_mix.load_products_config()
    code = ""
    display_name = ""
    category = ""

    for kws, alias_code, alias_name, alias_cat in KNOWN_PRODUCT_ALIASES:
        if any(k in low for k in kws):
            code, display_name, category = alias_code, alias_name, alias_cat
            break

    if not code:
        for existing_code, meta in cfg.items():
            cname = (meta.get("name") or "").lower()
            if existing_code.lower() in low or (cname and cname.split(" ")[0] in low):
                code = existing_code
                display_name = meta.get("name", existing_code)
                category = meta.get("category", "general_ecom")
                break

    # 2. 自动推断所属品类
    if not category:
        scores = {cat: sum(1 for k in kws if k in low) for cat, kws in CATEGORY_KEYWORDS.items()}
        best_cat = max(scores, key=lambda k: scores[k])
        category = best_cat if scores[best_cat] > 0 else "general_ecom"

    # 3. 若是全新产品名，自动生成干净英文目录代号（支持中文输入自动转安全 ID）
    if not code:
        ascii_words = re.findall(r"[a-zA-Z0-9]+", text)
        if ascii_words:
            code = "_".join(ascii_words[:3]).lower()[:24]
        else:
            short_hash = uuid.uuid5(uuid.NAMESPACE_DNS, text or "default").hex[:6]
            code = f"{category.split('_')[0]}_{short_hash}"
        display_name = text.splitlines()[0][:24] if text else "通用新品"

    # 确保目录与配置自动就绪（零手动配置！）
    if code not in cfg:
        cfg[code] = {
            "name": display_name,
            "category": category,
            "default_channel": channel,
            "default_hooks": [f"Why everyone is obsessed with {display_name}"],
        }
        (ROOT_DIR / "products_config.json").write_text(
            json.dumps({"products": cfg}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        batch_mix.init_workspace([code])

    pdir = ROOT_DIR / "assets" / code
    total_clips = sum(
        len(batch_mix.list_media(pdir / st, batch_mix.VIDEO_EXTS))
        for st in ["01_Creator_Hook", "01_AI_Hook", "01_Hook", "02_Pain", "03_Product", "04_CTA", "05_Proof", "06_Offer"]
    )
    ai_unused = len([
        p for p in batch_mix.list_media(pdir / "01_AI_Hook", batch_mix.VIDEO_EXTS)
        if p.name not in batch_mix.load_usage_history(ROOT_DIR / "logs" / "used_combos.csv", code)["used_hooks_ever"]
    ])

    # 4. 每个品类提供 3 套高转化合规英文角度（痛点对比 / 日常融入 / 成分与实测验货），支持前端「换一版」轮换！
    cta = "Tap the orange cart below." if channel == "tiktok_shop" else "Tap Shop Now below with our 30-day guarantee."
    angle_bank = {
        "krill_oil": [
            ("痛点对比风", "Stop swallowing giant fishy pills",
             f"Every TasTake box packs thirty tear-and-go daily pouches with two chewable ruby-red krill oil softgels plus one fresh mint tablet, zero fishy burps. {cta}"),
            ("职场日常风", "Best desk wellness upgrade (2+1)",
             f"I used to skip my omega-three every morning until I kept one TasTake daily pack by my desk. Two ruby-red chewable softgels plus one mint tablet for clean breath. {cta}"),
            ("成分验货风", "Why I switched to ruby-red krill oil",
             f"Look at the back of TasTake Antarctic Krill Oil: phospholipids, EPA, DHA, and natural astaxanthin in thirty pocket-sized packs, cGMP certified. {cta}"),
        ],
        "focus_pouch": [
            ("算账平替风", "100% Nicotine-Free Desk Focus Swap",
             f"I ditched pricey afternoon coffee for this pocket-sized focus pouch. Twenty clean pouches per tin, 100% nicotine-free and caffeine-free for smooth daily focus. {cta}"),
            ("午后提神风", "Zero crash, zero nicotine, 20 pouches",
             f"When the 2pm desk slump hits, I just pop open my TasTake focus tin. Zero tobacco, zero nicotine, zero sugar, just crisp botanical focus anywhere. {cta}"),
            ("三口味开箱风", "Pick your flavor: Mint, Citrus, Wintergreen",
             f"Most tins only give you fifteen pouches—TasTake packs twenty clean, 100% nicotine-free focus pouches in three crisp flavors. {cta}"),
        ],
        "sleep_gummies": [
            ("双舱黑科技风", "One twist jar: day energy + calm night",
             f"Why keep two cluttered bottles? This dual-chamber twist jar holds thirty daytime vitality gummies on top and thirty melatonin-free nighttime gummies below. {cta}"),
            ("睡前仪式风", "My 10pm wind-down with zero grogginess",
             f"Phone face down, warm lamp on, and two tasty melatonin-free gummies from the bottom chamber so I wake up feeling clear and refreshed. {cta}"),
            ("差旅便携风", "Two routines, one sleek travel jar",
             f"Packing for trips got so much easier once I swapped two bulky bottles for one TasTake dual-chamber jar—daytime vitality on top, gentle nighttime wind-down below. {cta}"),
        ],
        "health_tech": [
            ("日常追踪风", "The smartest daily wellness upgrade",
             f"I stopped guessing my daily routine once I tried this sleek smart wellness gadget. Lightweight, super comfortable all day, and built for effortless lifestyle tracking. {cta}"),
            ("反套路真香风", "I thought smart wearables were all hype",
             f"Honestly I hated bulky gadgets until this ultra-light wellness tracker fit right into my day and night routine with multi-day battery life. {cta}"),
            ("送礼质感风", "The cleanest wellness gift of the year",
             f"Minimalist design, whisper-quiet comfort, and clean daily insights right on your phone—this is the one wellness upgrade I actually wear every day. {cta}"),
        ],
        "digital_tech": [
            ("桌面极简风", "One upgrade replacing three messy gadgets",
             f"Watch how clean my desk and travel bag look after switching to this compact tech upgrade. Fast, reliable, and built for everyday convenience without the clutter. {cta}"),
            ("出差便携风", "Why my travel tech pouch is half the size",
             f"I used to carry tangled cables everywhere. Now this single pocket-sized gadget handles my daily setup in seconds—clean, fast, and travel-ready. {cta}"),
            ("实测爽感风", "The desk gadget I use ten times a day",
             f"Snap it on and you are instantly ready to go. Solid build quality, clean minimalist finish, and genuinely saves time every single morning. {cta}"),
        ],
        "general_ecom": [
            ("真香口碑风", "Why everyone is switching to this",
             f"I honestly did not expect to use this every single day, yet here we are. Super clean design, effortless to carry, and worth every penny. {cta}"),
            ("痛点解决风", "Finally a cleaner everyday upgrade",
             f"I was tired of bulky, frustrating alternatives until I tried this sleek upgrade. Simple to use right out of the box and built to last. {cta}"),
            ("开箱种草风", "Unboxing my favorite find this month",
             f"Look at the build quality straight out of the box. Thoughtful details, zero clutter, and it instantly upgraded my daily routine. {cta}"),
        ],
    }

    bank = angle_bank.get(code) or angle_bank.get(category) or angle_bank["general_ecom"]
    angle_name, sug_banner, base_vo = bank[variant % len(bank)]
    sug_vo = _expand_script_for_duration(base_vo, category=category, channel=channel, target_duration=target_duration)

    # 若用户本身输入的就是一段英文口播（含较多英文字母），直接保留作为口播并做合规检测
    ascii_ratio = sum(1 for ch in text if ch.isascii() and ch.isalpha()) / max(1, len(text))
    is_english_script = ascii_ratio > 0.45 and len(text.split()) >= 8
    check_target = text if is_english_script else sug_vo
    findings = compliance_checker.check_text(check_target, category=category, channel=channel if channel != "youtube" else "meta_dtc")
    fatal = [f for f in findings if "致命" in f["level"]]

    return {
        "product_code": code,
        "display_name": display_name,
        "category": category,
        "category_label": CATEGORY_LABELS.get(category, category),
        "channel": channel,
        "target_duration": target_duration,
        "angle_name": angle_name,
        "variant": variant % len(bank),
        "total_clips": total_clips,
        "unused_ai_hooks": ai_unused,
        "is_english_script": is_english_script,
        "suggested_banner": sug_banner,
        "suggested_vo": text if is_english_script else sug_vo,
        "compliance_passed": len(fatal) == 0,
        "compliance_findings": findings,
    }


class StudioRecognizeReq(BaseModel):
    query: str = Field(..., min_length=1)
    channel: str = Field(default="tiktok_shop")
    variant: int = Field(default=0, ge=0, le=10)
    target_duration: int = Field(default=15, ge=10, le=90)


@router.post("/api/studio/recognize")
def studio_recognize(req: StudioRecognizeReq):
    return _auto_recognize_product(req.query, channel=req.channel, variant=req.variant, target_duration=req.target_duration)


@router.delete("/api/studio/rendered/{filename}")
def studio_delete_rendered(filename: str):
    safe = Path(filename).name
    target = ROOT_DIR / "output" / "rendered_mp4" / safe
    if not target.exists():
        raise HTTPException(status_code=404, detail="视频不存在")
    target.unlink()
    return {"deleted": True, "filename": safe}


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


# -------------------- 2. 一键批量全自动出片（TikTok / Meta / YouTube 16:9 / 口播剪辑 / 剪映草稿） --------------------

VOICE_ROTATION = ["female_energetic", "female_warm", "male_punchy", "male_calm"]


class StudioProduceReq(BaseModel):
    product: str = Field(..., min_length=1)
    query: str = Field(default="")
    count: int = Field(default=1, ge=1, le=30)
    engine: str = Field(default="ffmpeg")  # ffmpeg / jianying / plan
    ad_format: str = Field(default="tiktok_15s")  # tiktok_15s / meta_long / youtube_16_9 / talking_head
    aspect: str = Field(default="9:16")  # 9:16 / 4:5 / 1:1 / 16:9
    target_duration: int = Field(default=15, ge=0, le=120)
    hook_source: str = Field(default="auto")  # auto / creator / ai / real
    scene_tag: str = Field(default="")
    max_overlap: int = Field(default=0, ge=0, le=3)
    keep_hook_audio: bool = Field(default=True)
    hook_banner: str = Field(default="")
    vo_script: str = Field(default="")
    tts_voice: str = Field(default="female_energetic")
    auto_rotate_scripts: bool = Field(default=True)
    auto_rotate_voices: bool = Field(default=False)
    burn_subtitles: bool = Field(default=True)
    category: str = Field(default="")
    channel: str = Field(default="")
    draft_dir: str = Field(default="")
    demo_if_empty: bool = Field(default=False)
    talking_head_file: str = Field(default="")


@router.post("/api/studio/upload-talking-head")
async def studio_upload_talking_head(file: UploadFile = File(...)):
    """上传真人口播原片（A-Roll），返回文件名与实测时长，供「口播剪辑」模式自动穿插产品 B-Roll"""
    up_dir = ROOT_DIR / "output" / "_studio_uploads"
    up_dir.mkdir(parents=True, exist_ok=True)
    safe_fn = SAFE_NAME_RE.sub("_", Path(file.filename or "talking_head.mp4").name)
    saved = up_dir / f"TALK_{datetime.now().strftime('%H%M%S')}_{safe_fn}"
    saved.write_bytes(await file.read())
    dur, has_audio = batch_mix._probe_video_meta(saved)
    return {
        "filename": saved.name,
        "duration": round(dur, 1),
        "has_audio": has_audio,
        "size_mb": round(saved.stat().st_size / 1024 / 1024, 2),
    }


@router.post("/api/studio/produce")
def studio_produce(req: StudioProduceReq):
    meta = batch_mix.get_product_meta(req.product)
    eff_category = req.category or meta.get("category", "supplements")
    raw_channel = req.channel or ("meta_dtc" if req.ad_format in ("meta_long", "youtube_16_9") else meta.get("default_channel", "tiktok_shop"))
    compliance_channel = "meta_dtc" if raw_channel == "youtube" else raw_channel

    if req.vo_script.strip():
        findings = compliance_checker.check_text(req.vo_script, category=eff_category, channel=compliance_channel)
        fatal = [f for f in findings if "致命" in f["level"]]
        if fatal:
            raise HTTPException(
                status_code=422,
                detail=f"脚本命中 [{eff_category}/{compliance_channel}] 合规红线：{fatal[0]['matched']} -> {fatal[0]['reason']}",
            )

    job_id = _create_job("produce", f"视频生成：{req.product} × {req.count}条 ({req.ad_format} / {req.aspect} / {req.target_duration}s)")

    def _worker():
        try:
            # 专属通道：口播剪辑模式（支持单条与批量！自动轮换多条口播原片或生成多组不同产品 B-Roll 穿插变体）
            if req.ad_format == "talking_head":
                _update_job(job_id, message=f"正在定位口播原片并规划 {req.count} 条 B-Roll 穿插切镜节奏...")
                a_rolls: list[Path] = []
                if req.talking_head_file.strip():
                    cand = ROOT_DIR / "output" / "_studio_uploads" / Path(req.talking_head_file).name
                    if cand.exists():
                        a_rolls.append(cand)
                if not a_rolls:
                    pdir = ROOT_DIR / "assets" / req.product
                    for sub in ("01_Creator_Hook", "01_AI_Hook", "01_Hook"):
                        media = batch_mix.list_media(pdir / sub, batch_mix.VIDEO_EXTS)
                        if media:
                            a_rolls.extend(reversed(media))
                            break
                if not a_rolls:
                    raise FileNotFoundError("未找到口播原片！请点击「从本地文件夹导入口播原片」或拖入一段真人口播视频（.mp4/.mov）。")

                talk_items = []
                for idx in range(1, req.count + 1):
                    cur_a = a_rolls[(idx - 1) % len(a_rolls)]
                    _update_job(
                        job_id,
                        message=f"口播全自动混剪中 ({idx}/{req.count})：保留原声并穿插产品 B-Roll（{req.aspect}）...",
                    )
                    res_talk = batch_mix.export_talking_head_edit(
                        a_roll_path=cur_a,
                        product=req.product,
                        aspect=req.aspect,
                        target_duration=req.target_duration,
                        hook_banner=req.hook_banner,
                        subtitle_script=req.vo_script,
                        burn_subtitles=req.burn_subtitles,
                        scene_tag=req.scene_tag,
                        demo_if_empty=req.demo_if_empty,
                        variation_idx=idx,
                    )
                    mp4_name = f"{res_talk['video_id']}.mp4"
                    talk_items.append({
                        "video_id": res_talk["video_id"],
                        "hook_origin": "talking_head",
                        "clips": res_talk["clips"],
                        "play_url": f"/media/rendered/{mp4_name}",
                        "download_url": f"/media/rendered/{mp4_name}?download=1",
                    })
                _update_job(
                    job_id,
                    status="done",
                    message=f"口播批量混剪完成：共输出 {len(talk_items)} 条（{req.aspect} · 自动穿插产品 B-Roll）！",
                    result={"items": talk_items},
                )
                return

            _update_job(job_id, message=f"正在为 {req.count} 条视频执行防同质化与场景匹配选片...")
            effective_format = "meta_long" if (req.ad_format in ("meta_long", "youtube_16_9") or req.target_duration >= 30) else "tiktok_15s"
            combos = batch_mix.build_unique_combos(
                product=req.product,
                count=req.count,
                demo_if_empty=req.demo_if_empty,
                max_overlap=req.max_overlap,
                prefer_ai_hook=(req.hook_source != "real"),
                scene_tag=req.scene_tag,
                hook_source=req.hook_source,
                ad_format=effective_format,
                category=eff_category,
                channel=compliance_channel,
            )

            if req.engine == "jianying":
                draft_dir = req.draft_dir.strip() or os.getenv("JIANYING_DRAFT_DIR", "").strip() or (
                    str(Path(os.environ.get("LOCALAPPDATA", "")) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft")
                )
                _update_job(job_id, message=f"正在批量写入 {len(combos)} 份剪映草稿（{req.aspect}）：{draft_dir} ...")
                batch_mix.export_jianying_or_capcut(combos, "jianying", draft_dir, aspect=req.aspect)
            elif req.engine == "ffmpeg":
                total_n = len(combos)
                rot_query = (req.query or meta.get("name") or req.product).strip()
                base_voice_idx = VOICE_ROTATION.index(req.tts_voice) if req.tts_voice in VOICE_ROTATION else 0

                for idx, item in enumerate(combos, 1):
                    cur_vo = req.vo_script
                    cur_banner = req.hook_banner
                    cur_voice = req.tts_voice

                    # 批量自动化模式：第 2 条起自动轮换多角度合规卖点脚本 + 可选轮换配音音色，避免全批同词撞车！
                    if total_n > 1 and idx >= 2 and req.auto_rotate_scripts:
                        try:
                            alt = _auto_recognize_product(
                                rot_query,
                                channel=raw_channel,
                                variant=(idx - 1) % 3,
                                target_duration=req.target_duration,
                            )
                            if alt.get("compliance_passed") and alt.get("suggested_vo"):
                                cur_vo = alt["suggested_vo"]
                                cur_banner = alt.get("suggested_banner") or cur_banner
                        except Exception:
                            pass
                    if total_n > 1 and req.auto_rotate_voices:
                        cur_voice = VOICE_ROTATION[(base_voice_idx + idx - 1) % len(VOICE_ROTATION)]

                    _update_job(
                        job_id,
                        message=f"批量全自动渲染中 ({idx}/{total_n})：{item['video_id']}（{req.aspect} · {req.target_duration}s）...",
                    )
                    batch_mix.export_ffmpeg(
                        [item],
                        vo_script=cur_vo,
                        tts_voice=cur_voice,
                        burn_subtitles=req.burn_subtitles,
                        keep_hook_audio=req.keep_hook_audio,
                        hook_banner_override=cur_banner,
                        aspect=req.aspect,
                        category=eff_category,
                        channel=compliance_channel,
                        target_duration=req.target_duration,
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



# -------------------- 3. 多模型 AI 视频引擎工坊 & API 配置中心 --------------------

def _mask_secret(val: str) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}••••{s[-4:]}"


def _write_env_updates(updates: dict[str, str]):
    """安全更新项目根目录 .env 并立即热更新当前进程 os.environ（无需重启服务）"""
    env_path = ROOT_DIR / ".env"
    existing_lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    applied: set[str] = set()
    out_lines: list[str] = []

    for line in existing_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            out_lines.append(line)
            continue
        k = line.split("=", 1)[0].strip()
        if k in updates:
            val = updates[k].strip()
            out_lines.append(f"{k}={val}")
            os.environ[k] = val
            applied.add(k)
        else:
            out_lines.append(line)

    for k, val in updates.items():
        if k not in applied:
            clean_val = val.strip()
            out_lines.append(f"{k}={clean_val}")
            os.environ[k] = clean_val

    env_path.write_text("\n".join(out_lines).rstrip() + "\n", encoding="utf-8")


@router.get("/api/studio/ai-config")
def studio_get_ai_config():
    """读取已配置的 AI 视频与脚本大模型状态（严格脱敏，绝不明文泄露密钥）"""
    kie = os.getenv("KIE_API_KEY", "").strip()
    fal = os.getenv("FAL_KEY", "").strip()
    gem = os.getenv("GEMINI_API_KEY", "").strip()
    oai = os.getenv("OPENAI_API_KEY", "").strip()
    return {
        "video_models": kie_ai_hook.AI_VIDEO_MODELS,
        "kie_configured": bool(kie),
        "kie_masked": _mask_secret(kie),
        "kie_default_model": os.getenv("KIE_DEFAULT_MODEL", "bytedance/seedance-2").strip() or "bytedance/seedance-2",
        "kie_base_url": os.getenv("KIE_API_BASE_URL", "https://api.kie.ai/api/v1/jobs").strip(),
        "fal_configured": bool(fal),
        "fal_masked": _mask_secret(fal),
        "gemini_configured": bool(gem),
        "gemini_masked": _mask_secret(gem),
        "gemini_model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        "openai_configured": bool(oai),
        "openai_masked": _mask_secret(oai),
        "openai_base_url": os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip(),
        "openai_model": os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
    }


class StudioAiConfigReq(BaseModel):
    kie_api_key: str = Field(default="")
    kie_default_model: str = Field(default="")
    kie_base_url: str = Field(default="")
    fal_key: str = Field(default="")
    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="")
    openai_api_key: str = Field(default="")
    openai_base_url: str = Field(default="")
    openai_model: str = Field(default="")


@router.post("/api/studio/ai-config")
def studio_save_ai_config(req: StudioAiConfigReq):
    """网页端安全保存 AI 视频与大模型 API Key 至本地 .env，实时生效免重启"""
    updates: dict[str, str] = {}
    if req.kie_api_key.strip():
        updates["KIE_API_KEY"] = req.kie_api_key.strip()
    if req.kie_default_model.strip():
        updates["KIE_DEFAULT_MODEL"] = req.kie_default_model.strip()
    if req.kie_base_url.strip():
        updates["KIE_API_BASE_URL"] = req.kie_base_url.strip()
    if req.fal_key.strip():
        updates["FAL_KEY"] = req.fal_key.strip()
    if req.gemini_api_key.strip():
        updates["GEMINI_API_KEY"] = req.gemini_api_key.strip()
    if req.gemini_model.strip():
        updates["GEMINI_MODEL"] = req.gemini_model.strip()
    if req.openai_api_key.strip():
        updates["OPENAI_API_KEY"] = req.openai_api_key.strip()
    if req.openai_base_url.strip():
        updates["OPENAI_BASE_URL"] = req.openai_base_url.strip()
    if req.openai_model.strip():
        updates["OPENAI_MODEL"] = req.openai_model.strip()

    if updates:
        _write_env_updates(updates)
    return {"saved": True, "updated_keys": list(updates.keys()), "config": studio_get_ai_config()}


class StudioAiTestReq(BaseModel):
    provider: str = Field(default="kie")  # kie / fal / gemini / openai


@router.post("/api/studio/ai-test")
def studio_test_ai_provider(req: StudioAiTestReq):
    """快速验证指定 AI 模型网关的 API Key 连通性"""
    prov = req.provider.strip().lower()
    try:
        with httpx.Client(timeout=15.0) as client:
            if prov == "kie":
                key = os.getenv("KIE_API_KEY", "").strip()
                if not key:
                    return {"ok": False, "message": "未配置 KIE_API_KEY"}
                base = os.getenv("KIE_API_BASE_URL", "https://api.kie.ai/api/v1/jobs").rstrip("/")
                r = client.get(f"{base}/recordInfo", headers={"Authorization": f"Bearer {key}"}, params={"taskId": "ping_test"})
                if r.status_code in (401, 403):
                    return {"ok": False, "message": f"Kie.ai 鉴权失败（HTTP {r.status_code}），请检查 Key 是否过期"}
                return {"ok": True, "message": f"Kie.ai 网关连通正常（HTTP {r.status_code}），可用于 Seedance 2.0 / MAGI-2 / 可灵 3.0"}
            if prov == "fal":
                key = os.getenv("FAL_KEY", "").strip()
                if not key:
                    return {"ok": False, "message": "未配置 FAL_KEY"}
                r = client.get("https://rest.alpha.fal.ai/tokens/", headers={"Authorization": f"Key {key}"})
                if r.status_code in (401, 403):
                    return {"ok": False, "message": f"Fal.ai 鉴权失败（HTTP {r.status_code}）"}
                return {"ok": True, "message": f"Fal.ai 网关连通正常（HTTP {r.status_code}）"}
            if prov == "gemini":
                key = os.getenv("GEMINI_API_KEY", "").strip()
                if not key:
                    return {"ok": False, "message": "未配置 GEMINI_API_KEY"}
                r = client.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={key}")
                if r.status_code != 200:
                    return {"ok": False, "message": f"Gemini API 返回 HTTP {r.status_code}，请检查 Key 或网络代理"}
                return {"ok": True, "message": "Google Gemini API 连通正常，已启用 AI 爆款拉片深度改写！"}
            if prov == "openai":
                key = os.getenv("OPENAI_API_KEY", "").strip()
                if not key:
                    return {"ok": False, "message": "未配置 OPENAI_API_KEY"}
                base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
                r = client.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"})
                if r.status_code in (401, 403):
                    return {"ok": False, "message": f"OpenAI 兼容接口鉴权失败（HTTP {r.status_code}）"}
                return {"ok": True, "message": f"OpenAI 兼容网关连通正常（HTTP {r.status_code}）"}
        return {"ok": False, "message": f"未知网关：{prov}"}
    except Exception as exc:
        return {"ok": False, "message": f"连接异常：{exc}"}


@router.post("/api/studio/ai-hook")
async def studio_generate_ai_hook(
    product: str = Form(...),
    prompt: str = Form(...),
    model: str = Form(""),
    scene_tag: str = Form("S01_Kitchen"),
    duration: int = Form(4),
    aspect_ratio: str = Form("9:16"),
    count: int = Form(1),
    auto_mix_after: bool = Form(False),
    target_duration: int = Form(15),
    vo_script: str = Form(""),
    hook_banner: str = Form(""),
    category: str = Form("supplements"),
    channel: str = Form("tiktok_shop"),
    ref_image: UploadFile | None = File(None),
):
    cc_channel = "meta_dtc" if channel == "youtube" else channel
    findings = compliance_checker.check_text(prompt, category=category, channel=cc_channel)
    fatal = [f for f in findings if "致命" in f["level"]]
    if fatal:
        raise HTTPException(
            status_code=422,
            detail=f"AI 提示词命中 [{category}/{cc_channel}] 合规红线：{fatal[0]['matched']} -> {fatal[0]['reason']}",
        )

    batch_n = max(1, min(5, int(count)))
    saved_ref: Path | None = None
    if ref_image and ref_image.filename:
        ref_dir = ROOT_DIR / "output" / "_studio_uploads"
        ref_dir.mkdir(parents=True, exist_ok=True)
        safe_fn = SAFE_NAME_RE.sub("_", Path(ref_image.filename).name)
        saved_ref = ref_dir / f"{datetime.now().strftime('%H%M%S')}_{safe_fn}"
        saved_ref.write_bytes(await ref_image.read())

    chosen_model_label = model.strip() or os.getenv("KIE_DEFAULT_MODEL", "bytedance/seedance-2")
    job_id = _create_job("ai_hook", f"AI 视频生成：{product} × {batch_n} ({chosen_model_label}, {duration}s)")

    def _worker():
        try:
            generated_hooks = []
            for idx in range(1, batch_n + 1):
                _update_job(
                    job_id,
                    message=f"正在调用 [{chosen_model_label}] 生成第 {idx}/{batch_n} 条 AI 视频镜头（约 1~3 分钟）...",
                )
                res = kie_ai_hook.generate_kie_hook(
                    product=product,
                    prompt=prompt,
                    model=model.strip(),
                    ref_images=[saved_ref] if saved_ref else [],
                    duration=duration,
                    aspect_ratio=aspect_ratio,
                    generate_audio=True,
                    scene_tag=scene_tag,
                    category=category,
                    channel=cc_channel,
                )
                clip_name = res["clip_name"]
                generated_hooks.append({
                    "clip_name": clip_name,
                    "model": res["model"],
                    "play_url": f"/media/hooks/{product}/{clip_name}",
                    "download_url": f"/media/hooks/{product}/{clip_name}?download=1",
                })

            mixed_items = []
            if auto_mix_after:
                _update_job(job_id, message=f"AI 开头已入库 {len(generated_hooks)} 条！正在全自动联动实拍素材混剪成片...")
                eff_fmt = "meta_long" if (aspect_ratio in ("4:5", "16:9") or target_duration >= 30) else "tiktok_15s"
                combos = batch_mix.build_unique_combos(
                    product=product,
                    count=len(generated_hooks),
                    demo_if_empty=True,
                    max_overlap=1,
                    prefer_ai_hook=True,
                    scene_tag=scene_tag,
                    hook_source="ai",
                    ad_format=eff_fmt,
                    category=category,
                    channel=cc_channel,
                )
                batch_mix.export_ffmpeg(
                    combos,
                    vo_script=vo_script,
                    tts_voice="female_energetic",
                    burn_subtitles=True,
                    keep_hook_audio=True,
                    hook_banner_override=hook_banner,
                    aspect=aspect_ratio,
                    category=category,
                    channel=cc_channel,
                    target_duration=target_duration,
                )
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                records = []
                for item in combos:
                    mp4_name = f"{item['video_id']}.mp4"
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
                        "hook_text": hook_banner.strip() or item["hook_text"],
                        "speed": item["speed"],
                        "engine": f"ffmpeg:ai_mix:{aspect_ratio}",
                    })
                    mixed_items.append({
                        "video_id": item["video_id"],
                        "play_url": f"/media/rendered/{mp4_name}",
                        "download_url": f"/media/rendered/{mp4_name}?download=1",
                        "clips": [c.name for c in item["clips"]],
                    })
                batch_mix.append_used_log(ROOT_DIR / "logs" / "used_combos.csv", records)

            first_show = mixed_items[0] if mixed_items else generated_hooks[0]
            msg = (
                f"AI+混剪一条龙完成：已生成 {len(generated_hooks)} 条 AI 开头并自动混剪出 {len(mixed_items)} 条完整成片！"
                if mixed_items
                else f"成功生成 {len(generated_hooks)} 条 AI 开头并入库 01_AI_Hook 独占池！"
            )
            _update_job(
                job_id,
                status="done",
                message=msg,
                result={
                    "clip_name": generated_hooks[0]["clip_name"],
                    "model": generated_hooks[0]["model"],
                    "play_url": first_show["play_url"],
                    "download_url": first_show["download_url"],
                    "hooks": generated_hooks,
                    "mixed_items": mixed_items,
                    "items": mixed_items,
                },
            )
        except Exception as exc:
            _update_job(job_id, status="error", message=str(exc), error=traceback.format_exc()[-600:])

    threading.Thread(target=_worker, daemon=True).start()
    return {"job_id": job_id, "status": "running"}


# -------------------- 3.5 素材拍摄指导中心 & 爆款链接模仿复刻 --------------------

SHOOTING_GUIDES_BY_CATEGORY = {
    "supplements": {
        "label": "膳食保健品（磷虾油 / 软糖 / 专注小袋）",
        "golden_rule": "绝不出现治愈/药效/FDA认证字样！核心拍『感官爽感 + 撕开即食便携 + 对比旧大药丸的麻烦』。",
        "stages": [
            {"stage": "01_Hook", "title": "黄金前 3 秒钩子", "target": 6, "dur": "3~4秒", "framing": "近景/第一视角", "shots": ["手撕独立小袋瞬间特写（听清脆撕开声）", "把笨重大药瓶推开，换上精致随身小袋", "红宝石软胶囊倾倒在干净白瓷碟的高光慢动作"]},
            {"stage": "02_Pain", "title": "痛点场景代入", "target": 6, "dur": "3~4秒", "framing": "中景生活化", "shots": ["桌上凌乱的 4-5 个大塑料瓶，手拿一把大药丸皱眉", "午后办公桌犯困/通勤包塞不下大瓶子的真实瞬间", "拍完鱼油皱眉暗示鱼腥反胃（不靠夸张病态表演）"]},
            {"stage": "03_Product", "title": "核心产品与质地展示", "target": 8, "dur": "3~5秒", "framing": "4K 微距特写", "shots": ["清晰展示外盒正面 Logo + 2+1 / 双舱结构特写", "单手顺滑滑入口袋或随身化妆包（突出便携）", "咀嚼软胶囊 / 薄荷清口片放在掌心的清晰特写"]},
            {"stage": "04_CTA", "title": "结尾定格与下单引导", "target": 5, "dur": "3~4秒", "framing": "桌面定格/手持", "shots": ["整盒 + 拆开的几小袋整齐铺在阳光白桌面慢推镜头", "手指轻点包装盒后微笑点头，留出底部字幕安全区"]},
            {"stage": "05_Proof", "title": "高频复购/实测信任", "target": 5, "dur": "3~5秒", "framing": "自然窗光实拍", "shots": ["日历/晨间咖啡旁每天一袋的连续打卡仪式感", "车内杯架 / 健身包 / 登机随身袋多场景露出"]},
            {"stage": "06_Offer", "title": "礼盒/多盒套装促销", "target": 4, "dur": "3~4秒", "framing": "俯拍平铺", "shots": ["3 盒囤货装整齐排列开箱特写（适配 Meta 独立站长广告）", "快速翻看整盒 30 袋独立分装的数量感"]},
        ],
    },
    "health_tech": {
        "label": "健康智能硬件（智能戒指 / 筋膜枪 / 助眠仪）",
        "golden_rule": "绝不宣称医疗级诊断/替代医院仪器！核心拍『轻薄佩戴无感 + 手机 App 丝滑数据联动 + 高级工业设计』。",
        "stages": [
            {"stage": "01_Hook", "title": "黄金前 3 秒视觉冲击", "target": 6, "dur": "3~4秒", "framing": "极近微距", "shots": ["把笨重运动手表摘下放到一旁，单手戴上极简钛金属戒指", "水龙头冲洗或洗手防水实测瞬间（强视觉吸睛）"]},
            {"stage": "02_Pain", "title": "传统穿戴痛点", "target": 5, "dur": "3~4秒", "framing": "中景自然光", "shots": ["睡觉戴大手表硌手腕、半夜亮屏刺眼、天天找充电线"]},
            {"stage": "03_Product", "title": "质感与 App 联动演示", "target": 8, "dur": "3~5秒", "framing": "微距 + 屏拍", "shots": ["360° 慢转展示金属拉丝质感与内圈光学传感器", "手指轻触设备后，手机 App 丝滑刷新每日状态曲线"]},
            {"stage": "04_CTA", "title": "场景收口定格", "target": 5, "dur": "3~4秒", "framing": "桌面美学", "shots": ["充电仓合盖清脆声 + 整套开箱配件高级摆拍"]},
            {"stage": "05_Proof", "title": "全天候实测画面", "target": 5, "dur": "3~5秒", "framing": "多场景快切", "shots": ["打字办公、健身举铁、睡前翻书三个场景丝滑切换"]},
            {"stage": "06_Offer", "title": "礼盒与多色选择", "target": 4, "dur": "3~4秒", "framing": "俯拍开箱", "shots": ["不同配色/尺码同框展示 + 精致磁吸充电盒开箱"]},
        ],
    },
    "digital_tech": {
        "label": "数码 3C 配件（磁吸快充 / 桌面好物 / 耳机）",
        "golden_rule": "突出『咔嗒一声机械爽感 + 桌面从杂乱到极简的强烈对比 + 出差一机多充』！",
        "stages": [
            {"stage": "01_Hook", "title": "前 3 秒爽感钩子", "target": 6, "dur": "3~4秒", "framing": "特写 + 收音", "shots": ["磁吸『咔嗒』吸附瞬间 + 手机屏幕立刻弹出充电动画", "把一团打结的数据线扫出桌面，放上巴掌大折叠快充"]},
            {"stage": "02_Pain", "title": "杂乱桌面痛点", "target": 5, "dur": "3~4秒", "framing": "俯拍对比", "shots": ["酒店床头只有一个插座，手机手表耳机抢着充电的尴尬"]},
            {"stage": "03_Product", "title": "折叠变形与核心细节", "target": 8, "dur": "3~5秒", "framing": "多角度微距", "shots": ["单手展开/折叠阻尼感特写 + 同时充 3 台设备实拍", "装进牛仔裤口袋或登机收纳包展示超薄厚度"]},
            {"stage": "04_CTA", "title": "极简桌面定格", "target": 5, "dur": "3~4秒", "framing": "45° 斜拍", "shots": ["MacBook + 咖啡 + 正在充电的磁吸支架高颜值桌搭"]},
            {"stage": "05_Proof", "title": "实测吸力与便携", "target": 5, "dur": "3~5秒", "framing": "实测手持", "shots": ["吸住手机轻晃测试稳固度 + 横屏追剧支架模式演示"]},
            {"stage": "06_Offer", "title": "套装与配件全家福", "target": 4, "dur": "3~4秒", "framing": "开箱俯拍", "shots": ["主体 + 编织线 + 收纳袋开箱展示"]},
        ],
    },
    "general_ecom": {
        "label": "通用跨境好物（家居 / 美妆 / 户外 / 宠物）",
        "golden_rule": "前 3 秒先给结果对比，中段 2.5~3 秒一换景，保证光线明亮干净、主体占画面 60% 以上。",
        "stages": [
            {"stage": "01_Hook", "title": "前 3 秒视觉抓手", "target": 6, "dur": "3~4秒", "framing": "近景强对比", "shots": ["使用前后的直接视觉对比 / 最解压的核心功能瞬间"]},
            {"stage": "02_Pain", "title": "日常痛点重现", "target": 5, "dur": "3~4秒", "framing": "第一视角", "shots": ["旧产品难用、占地方、清理麻烦的真实 3 秒画面"]},
            {"stage": "03_Product", "title": "细节做工与使用步骤", "target": 8, "dur": "3~5秒", "framing": "多景别组合", "shots": ["开箱质感 + 关键材质微距 + 单手操作演示"]},
            {"stage": "04_CTA", "title": "高颜值定格转化", "target": 5, "dur": "3~4秒", "framing": "中近景", "shots": ["产品放在干净明亮的真实居家环境中定格展示"]},
            {"stage": "05_Proof", "title": "实测耐久与真实场景", "target": 5, "dur": "3~5秒", "framing": "手持实拍", "shots": ["不同房间/户外实际使用，增强真实 UGC 信任感"]},
            {"stage": "06_Offer", "title": "多件组合与礼盒装", "target": 4, "dur": "3~4秒", "framing": "俯拍开箱", "shots": ["完整包装与赠品配件同框，提升客单转化"]},
        ],
    },
}

SCENE_TAGS_GUIDE = [
    {"tag": "S01_Kitchen", "name": "阳光厨房白桌", "tip": "自然窗光 + 干净白色/木质台面，最适合保健品与生活好物"},
    {"tag": "S02_Office", "name": "现代办公桌", "tip": "笔记本 + 冰美式 + 极简桌面，最适合 3C 与白领提神产品"},
    {"tag": "S03_Mall", "name": "商场货架开箱", "tip": "欧美真实超市/零售货架氛围，配合 AI 惊喜发现开头无缝衔接"},
    {"tag": "S04_CarGym", "name": "通勤车内/健身房", "tip": "方向盘/杯架/运动包实拍，强化随身便携与高效节奏"},
    {"tag": "S05_Bedside", "name": "暖光卧室床头", "tip": "2700K 暖光台灯氛围，最适合助眠软糖与健康穿戴晚间场景"},
    {"tag": "S06_Macro", "name": "万能微距特写", "tip": "纯色干净背景拍质地/倒出/开盖，可无缝插进任何场景视频"},
]


@router.get("/api/studio/shooting-guide")
def studio_shooting_guide(product: str = "krill_oil", category: str = ""):
    """动态输出当前产品的实拍素材拍摄指导单 + 实时缺镜诊断进度"""
    safe_prod = _safe_slug(product)
    meta = batch_mix.get_product_meta(safe_prod)
    eff_cat = category.strip() or meta.get("category", "general_ecom")
    tpl = SHOOTING_GUIDES_BY_CATEGORY.get(eff_cat) or SHOOTING_GUIDES_BY_CATEGORY["general_ecom"]

    pdir = ROOT_DIR / "assets" / safe_prod
    stages_out = []
    total_have = 0
    total_target = 0
    for st in tpl["stages"]:
        files = batch_mix.list_media(pdir / st["stage"], batch_mix.VIDEO_EXTS)
        have = len(files)
        target = st["target"]
        total_have += min(have, target)
        total_target += target
        stages_out.append({
            **st,
            "have": have,
            "missing": max(0, target - have),
            "ready": have >= target,
            "sample_files": [f.name for f in files[-3:]],
        })

    ai_cnt = len(batch_mix.list_media(pdir / "01_AI_Hook", batch_mix.VIDEO_EXTS))
    creator_cnt = len(batch_mix.list_media(pdir / "01_Creator_Hook", batch_mix.VIDEO_EXTS))
    readiness = round((total_have / max(1, total_target)) * 100)

    return {
        "product_code": safe_prod,
        "product_name": meta.get("name", safe_prod),
        "category": eff_cat,
        "category_label": tpl["label"],
        "golden_rule": tpl["golden_rule"],
        "readiness_pct": readiness,
        "ai_hook_count": ai_cnt,
        "creator_hook_count": creator_cnt,
        "camera_specs": [
            "分辨率与帧率：手机开启 4K 30fps（慢动作特写开 60fps），彻底关闭美颜滤镜保持原生清晰度",
            "单镜时长：每段实拍稳拍 3.5~5 秒，首尾各多留 0.5 秒定格（或直接拍 30 秒长镜交给系统防虚焦自动拆条）",
            "安全区规范：主体尽量居中偏中上，底部留出 25% 字幕与小黄车安全区，右侧留出 15% 点赞图标安全区",
            "文件名加场景前缀（如 S01_Kitchen_01.mp4），系统混剪时会自动同场景匹配，AI 开头与实拍无缝丝滑过渡",
        ],
        "scene_tags": SCENE_TAGS_GUIDE,
        "stages": stages_out,
    }


@router.post("/api/studio/clone-analyze")
async def studio_clone_analyze(
    url: str = Form(""),
    product: str = Form("krill_oil"),
    query: str = Form(""),
    category: str = Form(""),
    channel: str = Form("tiktok_shop"),
    ref_video: UploadFile | None = File(None),
):
    """爆款视频链接 / 本地参考视频一键拉片解析 + 复刻脚本与分镜方案生成"""
    if not url.strip() and not (ref_video and ref_video.filename):
        raise HTTPException(status_code=400, detail="请粘贴爆款视频链接（TikTok/YouTube/Reels/小红书/抖音），或上传本地参考视频 MP4。")

    safe_prod = _safe_slug(product)
    meta = batch_mix.get_product_meta(safe_prod)
    eff_cat = category.strip() or meta.get("category", "general_ecom")
    prod_name = (query.strip() or meta.get("name") or safe_prod)

    saved_local: Path | None = None
    if ref_video and ref_video.filename:
        up_dir = ROOT_DIR / "output" / "_studio_uploads"
        up_dir.mkdir(parents=True, exist_ok=True)
        safe_fn = SAFE_NAME_RE.sub("_", Path(ref_video.filename).name)
        saved_local = up_dir / f"CLONE_{datetime.now().strftime('%H%M%S')}_{safe_fn}"
        saved_local.write_bytes(await ref_video.read())

    job_id = _create_job("clone", f"爆款拉片复刻：{url[:36] or (ref_video.filename if ref_video else '参考视频')}")

    def _worker():
        try:
            _update_job(job_id, message="正在下载并拉片拆解爆款视频镜头与关键帧（约 10~30 秒）...")
            rec = _auto_recognize_product(prod_name, channel=channel, variant=0, target_duration=15)
            plan = viral_cloner.analyze_and_build_clone_plan(
                product_code=rec["product_code"],
                product_name=rec["display_name"],
                category=eff_cat or rec["category"],
                channel=channel,
                fallback_banner=rec["suggested_banner"],
                fallback_vo=rec["suggested_vo"],
                url=url.strip(),
                local_video_path=saved_local,
            )
            # 按原片实际时长再精确扩写本地兜底口播，保证字数和原片严丝合缝
            td = plan["pacing"]["target_duration"]
            if td != 15 and plan["remake"]["llm_engine"].startswith("本地"):
                rec_td = _auto_recognize_product(prod_name, channel=plan["remake"]["recommended_mode"] if plan["remake"]["recommended_mode"] == "youtube" else channel, variant=0, target_duration=td)
                plan["remake"]["vo_script"] = rec_td["suggested_vo"]
                plan["remake"]["hook_banner"] = rec_td["suggested_banner"]

            _update_job(
                job_id,
                status="done",
                message=f"拉片拆解完成！共识别 {plan['pacing']['shot_count']} 个爆款镜头（{plan['meta']['duration']}s · {plan['meta']['aspect']}），复刻脚本与分镜已就绪！",
                result=plan,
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
    batch_mix.purge_demo_assets(safe_prod)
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


# -------------------- 4.5 一键选择与自动导入本地素材文件夹 + 批量成片打包 --------------------

STAGE_NAMES = ("01_Creator_Hook", "01_AI_Hook", "01_Hook", "02_Pain", "03_Product", "04_CTA", "05_Proof", "06_Offer")
BALANCED_STAGES = ("01_Hook", "02_Pain", "03_Product", "04_CTA")


def _infer_clip_stage(video_path: Path, rr_index: int, import_mode: str = "smart") -> str:
    if import_mode == "talking_head":
        return "01_Creator_Hook"
    parent_name = video_path.parent.name
    if parent_name in STAGE_NAMES:
        return parent_name
    low = video_path.stem.lower()
    if any(k in low for k in ("creator", "talking", "talk", "口播", "达人", "真人")):
        return "01_Creator_Hook"
    if any(k in low for k in ("aihook", "ai_hook", "seedance", "magi", "kling")):
        return "01_AI_Hook"
    if any(k in low for k in ("hook", "开头", "引子", "开箱")):
        return "01_Hook"
    if any(k in low for k in ("pain", "痛点", "对比", "困扰", "吐槽")):
        return "02_Pain"
    if any(k in low for k in ("proof", "实测", "反馈", "好评", "对比测试")):
        return "05_Proof"
    if any(k in low for k in ("offer", "礼盒", "优惠", "促销", "套装")):
        return "06_Offer"
    if any(k in low for k in ("cta", "下单", "结尾", "小黄车", "行动")):
        return "04_CTA"
    if any(k in low for k in ("product", "产品", "特写", "细节", "展示", "demo")):
        return "03_Product"
    return BALANCED_STAGES[rr_index % len(BALANCED_STAGES)]


@router.get("/api/studio/suggest-local-folders")
def studio_suggest_local_folders():
    """快速扫描本机 Downloads / Desktop / Videos 下的真实视频素材文件夹，供 1 秒零拷贝直扫导入"""
    home = Path.home()
    roots = [home / "Downloads", home / "Desktop", home / "Videos"]
    found: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _scan_dir(d: Path, depth: int):
        if depth > 2 or not d.exists() or not d.is_dir():
            return
        if d.name.startswith(".") or d.name in {"TASTAKE_TK_Workflow", "TANK_CrossBorder_Matrix", "node_modules", "__pycache__"}:
            return
        try:
            vids = [p for p in d.iterdir() if p.is_file() and p.suffix.lower() in batch_mix.VIDEO_EXTS]
            if vids:
                key = str(d.resolve())
                if key not in seen:
                    seen.add(key)
                    found.append({"name": d.name, "path": str(d), "video_count": len(vids)})
            if depth < 2:
                for sub in sorted(d.iterdir(), key=lambda x: x.name.lower()):
                    if sub.is_dir():
                        _scan_dir(sub, depth + 1)
        except Exception:
            pass

    for r in roots:
        _scan_dir(r, 0)
    found.sort(key=lambda x: x["video_count"], reverse=True)
    return {"folders": found[:10]}


@router.post("/api/studio/upload-folder-clip")
async def studio_upload_folder_clip(
    product: str = Form(...),
    rel_path: str = Form(""),
    rr_index: int = Form(0),
    auto_slice_long: bool = Form(True),
    scene_tag: str = Form(""),
    mode: str = Form("smart"),
    file: UploadFile = File(...),
):
    """配合浏览器原生 webkitdirectory 文件夹选择器：支持整文件夹自动分类入库 + 长片自动防虚焦拆条"""
    safe_prod = _safe_slug(product)
    batch_mix.init_workspace([safe_prod])
    rel = Path(rel_path.replace("\\", "/")) if rel_path.strip() else Path(file.filename or "clip.mp4")
    clean_name = SAFE_NAME_RE.sub("_", rel.name)
    prefix = f"{scene_tag.strip()}_" if scene_tag.strip() and not clean_name.lower().startswith(scene_tag.strip().lower()) else ""
    final_name = f"{prefix}{clean_name}"

    stage = _infer_clip_stage(rel, rr_index=rr_index, import_mode=mode)
    prod_dir = ROOT_DIR / "assets" / safe_prod
    dest_dir = prod_dir / stage
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file = dest_dir / final_name

    # 先落盘到临时目录探测时长，决定直接归档还是防虚焦自动拆条
    tmp_dir = ROOT_DIR / "output" / "_studio_uploads" / f"dir_up_{uuid.uuid4().hex[:8]}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_file = tmp_dir / final_name
    try:
        tmp_file.write_bytes(await file.read())
        dur, _ = batch_mix._probe_video_meta(tmp_file)
        if mode == "smart" and auto_slice_long and dur > 14.0 and stage not in ("01_Creator_Hook", "01_AI_Hook"):
            sliced = auto_slice_pool.slice_pool(
                src_dir=tmp_dir,
                product=safe_prod,
                max_slices=12,
                clip_dur=4.2,
                min_sharpness=55.0,
            )
            return {
                "status": "sliced",
                "filename": final_name,
                "duration": round(dur, 1),
                "added": sliced,
                "stage": "auto_sliced",
            }
        if dest_file.exists():
            return {"status": "duplicate", "filename": final_name, "stage": stage, "added": 0}
        shutil.move(str(tmp_file), str(dest_file))
        batch_mix.purge_demo_assets(safe_prod)
        return {
            "status": "imported",
            "filename": final_name,
            "duration": round(dur, 1),
            "stage": stage,
            "added": 1,
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@router.post("/api/studio/pick-local-folder")
def studio_pick_local_folder(title: str = "选择本地素材文件夹（自动递归扫描视频）"):
    """调用 Windows 原生置顶文件夹选择弹窗，让用户直接点选本地素材目录"""
    if os.name != "nt":
        return {"picked": False, "path": "", "message": "当前运行在非 Windows 服务端环境，请手动输入路径或使用浏览器拖拽上传。"}
    safe_title = title.replace("'", "").replace('"', "").replace("\n", " ")[:60]
    ps_code = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$owner = New-Object System.Windows.Forms.Form; "
        "$owner.TopMost = $true; $owner.StartPosition = 'CenterScreen'; "
        "$dlg = New-Object System.Windows.Forms.FolderBrowserDialog; "
        f"$dlg.Description = '{safe_title}'; "
        "$dlg.ShowNewFolderButton = $false; "
        "$res = $dlg.ShowDialog($owner); "
        "$owner.Dispose(); "
        "if ($res -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $dlg.SelectedPath }"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_code],
            capture_output=True,
            text=True,
            timeout=120,
        )
        chosen = (proc.stdout or "").strip()
        return {"picked": bool(chosen), "path": chosen}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"打开本地文件夹弹窗失败：{exc}")


class StudioImportFolderReq(BaseModel):
    product: str = Field(..., min_length=1)
    src_folder: str = Field(..., min_length=2)
    auto_slice_long: bool = Field(default=True)
    max_slices: int = Field(default=24, ge=4, le=80)
    scene_tag: str = Field(default="")
    mode: str = Field(default="smart")  # smart / talking_head


@router.post("/api/studio/import-local-folder")
def studio_import_local_folder(req: StudioImportFolderReq):
    """一键扫描本地文件夹，智能归类短视频并自动防虚焦拆条长原片"""
    src = Path(req.src_folder.strip().strip('"').strip("'"))
    if not src.exists() or not src.is_dir():
        raise HTTPException(status_code=400, detail=f"找不到该本地文件夹：{src}")

    safe_prod = _safe_slug(req.product)
    batch_mix.init_workspace([safe_prod])
    job_id = _create_job("import_folder", f"本地目录自动导入：{src.name} -> {safe_prod}")

    def _worker():
        try:
            videos = sorted(
                [p for p in src.rglob("*") if p.is_file() and p.suffix.lower() in batch_mix.VIDEO_EXTS],
                key=lambda p: p.name.lower(),
            )
            if not videos:
                raise FileNotFoundError(f"文件夹 {src} 内未找到任何视频文件（支持 .mp4/.mov/.mkv/.m4v/.avi）")

            _update_job(job_id, message=f"已扫描到 {len(videos)} 个本地视频，正在智能分析时长与自动分类入库...")
            prod_dir = ROOT_DIR / "assets" / safe_prod
            imported_direct = 0
            skipped_dup = 0
            long_files: list[Path] = []
            stage_summary: dict[str, int] = {}
            prefix = f"{req.scene_tag.strip()}_" if req.scene_tag.strip() else ""

            for i, vid in enumerate(videos):
                dur, _ = batch_mix._probe_video_meta(vid)
                # 智能模式且开启长片拆条：超过 14 秒的实拍原片交给防虚焦拆条器
                if req.mode == "smart" and req.auto_slice_long and dur > 14.0 and vid.parent.name not in ("01_Creator_Hook", "01_AI_Hook"):
                    long_files.append(vid)
                    continue

                stage = _infer_clip_stage(vid, rr_index=i, import_mode=req.mode)
                dest_dir = prod_dir / stage
                dest_dir.mkdir(parents=True, exist_ok=True)
                clean_name = SAFE_NAME_RE.sub("_", vid.name)
                if prefix and not clean_name.lower().startswith(prefix.lower()):
                    clean_name = f"{prefix}{clean_name}"
                dest_file = dest_dir / clean_name

                if dest_file.exists():
                    skipped_dup += 1
                    continue
                shutil.copy2(vid, dest_file)
                imported_direct += 1
                stage_summary[stage] = stage_summary.get(stage, 0) + 1
                if imported_direct % 4 == 0:
                    _update_job(job_id, message=f"正在自动导入本地素材 ({imported_direct}/{len(videos)})...")

            sliced_cnt = 0
            if long_files:
                _update_job(
                    job_id,
                    message=f"已直接入库 {imported_direct} 段短视频；正在对 {len(long_files)} 条长原片执行防虚焦自动拆条...",
                )
                tmp_stage = ROOT_DIR / "output" / "_studio_uploads" / f"slice_src_{job_id}"
                tmp_stage.mkdir(parents=True, exist_ok=True)
                try:
                    for lf in long_files:
                        shutil.copy2(lf, tmp_stage / lf.name)
                    sliced_cnt = auto_slice_pool.slice_pool(
                        src_dir=tmp_stage,
                        product=safe_prod,
                        max_slices=req.max_slices,
                        clip_dur=4.2,
                        min_sharpness=55.0,
                    )
                finally:
                    shutil.rmtree(tmp_stage, ignore_errors=True)

            total_added = imported_direct + sliced_cnt
            detail_parts = [f"直接入库 {imported_direct} 段"]
            if sliced_cnt:
                detail_parts.append(f"长视频防虚焦拆条新增 {sliced_cnt} 段")
            if skipped_dup:
                detail_parts.append(f"跳过已存在 {skipped_dup} 段")

            _update_job(
                job_id,
                status="done",
                message=f"本地素材目录导入完成：共新增 {total_added} 段到 [{safe_prod}]（{'，'.join(detail_parts)}）！",
                result={
                    "product": safe_prod,
                    "scanned": len(videos),
                    "imported_direct": imported_direct,
                    "sliced": sliced_cnt,
                    "skipped_dup": skipped_dup,
                    "total_added": total_added,
                    "stage_summary": stage_summary,
                },
            )
        except Exception as exc:
            _update_job(job_id, status="error", message=str(exc), error=traceback.format_exc()[-600:])

    threading.Thread(target=_worker, daemon=True).start()
    return {"job_id": job_id, "status": "running"}


@router.post("/api/studio/open-output-folder")
def studio_open_output_folder():
    """在本地 Windows 资源管理器中一键打开成片目录"""
    out_dir = ROOT_DIR / "output" / "rendered_mp4"
    out_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        try:
            os.startfile(str(out_dir))
            return {"opened": True, "path": str(out_dir)}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"无法打开文件夹：{exc}")
    return {"opened": False, "path": str(out_dir)}


@router.get("/api/studio/batch-zip")
def studio_batch_zip(files: str = ""):
    """将本批生成的多条成片一键打包成单个 ZIP 供批量下载"""
    names = [Path(x.strip()).name for x in files.split(",") if x.strip()]
    if not names:
        raise HTTPException(status_code=400, detail="未指定要打包的视频文件")
    out_dir = ROOT_DIR / "output" / "rendered_mp4"
    valid_paths = [out_dir / n for n in names if (out_dir / n).exists() and (out_dir / n).is_file()]
    if not valid_paths:
        raise HTTPException(status_code=404, detail="指定的成片文件均不存在")

    zip_dir = ROOT_DIR / "output" / "_releases"
    zip_dir.mkdir(parents=True, exist_ok=True)
    zip_name = f"TANK_Batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{len(valid_paths)}pcs.zip"
    zip_path = zip_dir / zip_name
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
        for vp in valid_paths:
            zf.write(vp, vp.name)
    return FileResponse(str(zip_path), media_type="application/zip", filename=zip_name)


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
