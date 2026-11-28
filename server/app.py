#!/usr/bin/env python3
"""
TASTAKE 智能体后端 API 服务（FastAPI）
同时支持：
  1. 国内版扣子（coze.cn）直接导入 OpenAPI 插件调用
  2. Dify / n8n / 本地大模型 Agent 直接调用
  3. 与本地 scripts/compliance_checker.py 和 scripts/batch_mix.py 完全共用一套逻辑
"""

import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
SERVER_DIR = Path(__file__).resolve().parent

sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(SERVER_DIR))

load_dotenv(ROOT_DIR / ".env")

import batch_mix  # noqa: E402
import compliance_checker  # noqa: E402
import providers  # noqa: E402

DEFAULT_JIANYING_DIR = str(
    Path(os.environ.get("LOCALAPPDATA", "")) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft"
)

app = FastAPI(
    title="TASTAKE TikTok 带货视频智能体插件 API",
    description=(
        "专为 TASTAKE 美区保健品（南极磷虾油 / Focus Pouch / 睡眠软糖）打造的自动化带货视频插件后端："
        "支持合规红线检测、3×3×3 内容裂变规划、MAGI-2/Seedance 2.5 AI 钩子生成、模块化批量混剪（剪映草稿/FFmpeg成片）以及发布队列推送。"
    ),
    version="1.0.0",
)

# 静态暴露已渲染 MP4 目录，方便扣子/飞书伙伴直接预览或下载成片
RENDERED_DIR = ROOT_DIR / "output" / "rendered_mp4"
RENDERED_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/files/rendered_mp4", StaticFiles(directory=str(RENDERED_DIR)), name="rendered_mp4")


def verify_token(authorization: str | None = Header(default=None)):
    expected = os.getenv("API_AUTH_TOKEN", "").strip()
    if not expected:
        return
    if not authorization or authorization.replace("Bearer ", "").strip() != expected:
        raise HTTPException(status_code=401, detail="无效的 API_AUTH_TOKEN，请检查扣子插件鉴权 Header 配置。")


# -------------------- 请求体模型 --------------------

ProductType = Literal["krill_oil", "focus_pouch", "sleep_gummies"]


class ComplianceRequest(BaseModel):
    text: str = Field(..., description="待检查的英文脚本、大字报标题、字幕或 AI 画面提示词")


class FissionPlanRequest(BaseModel):
    product: ProductType = Field(..., description="产品代码：krill_oil(南极磷虾油) / focus_pouch(专注Pouch) / sleep_gummies(睡眠软糖)")
    count: int = Field(default=3, ge=1, le=30, description="需要裂变的创意变体数量（1~30）")
    preferred_model: Literal["magi2", "seedance"] = Field(default="magi2", description="目标 AI 钩子模型：magi2 或 seedance")


class GenerateHookRequest(BaseModel):
    product: ProductType = Field(..., description="产品代码：krill_oil / focus_pouch / sleep_gummies")
    provider: Literal["magi2", "seedance", "mock"] = Field(default="magi2", description="视频生成模型：magi2 / seedance / mock")
    prompt: str = Field(..., description="英文视频生成提示词（建议先过合规检查）")
    duration_sec: int = Field(default=4, ge=3, le=10, description="AI 钩子时长（推荐 4~5 秒）")
    reference_image_urls: list[str] = Field(default_factory=list, description="可选：TASTAKE 产品高清参考图链接，用于锁定瓶身不变形")


class BatchProduceRequest(BaseModel):
    product: ProductType = Field(..., description="产品代码：krill_oil / focus_pouch / sleep_gummies")
    count: int = Field(default=3, ge=1, le=30, description="本次批量生成不重复视频/草稿条数")
    engine: Literal["jianying", "ffmpeg", "plan"] = Field(
        default="ffmpeg",
        description="输出引擎：jianying(生成本地剪映草稿) / ffmpeg(直接渲染竖屏MP4) / plan(只生成去重排期表)",
    )


class PublishQueueRequest(BaseModel):
    video_id: str = Field(..., description="视频编号（来自批量混剪接口返回的 video_id）")
    product: ProductType = Field(..., description="产品代码")
    video_path: str = Field(..., description="视频本地路径或下载链接")
    caption: str = Field(..., description="英文发布文案（系统会自动再跑一次合规防火墙）")
    hashtags: list[str] = Field(default_factory=lambda: ["#tiktokshop", "#wellnessroutine"], description="发布话题标签")
    account_group: str = Field(default="vertical_auto", description="目标分发矩阵分组（如 sleep_group / focus_group / krill_group）")
    schedule_time_est: str | None = Field(default=None, description="可选：美东发布时间，例如 2026-11-29 21:00 EST")


# -------------------- 裂变模板预设 --------------------

FISSION_SEEDS: dict[str, list[dict[str, str]]] = {
    "krill_oil": [
        {
            "angle": "大号黄鱼油 vs 红宝石磷虾油视觉反差",
            "persona": "暴躁吐槽换代型",
            "hook_text": "Stop forcing yourself to swallow horse pills 🛑",
            "ai_prompt": "Vertical 9:16 photorealistic TikTok UGC shot in sunlit American kitchen. Oversized cloudy yellow fish oil pill pushed away, revealing two tiny glowing ruby-red krill oil softgels beside referenced TASTAKE bottle. Native sound: crisp tap, voice saying 'Why are we still swallowing giant fishy pills?'",
            "vo_outline": "Hook -> Hate fishy burps -> Switch to TASTAKE Phospholipid Krill Oil (tiny ruby-red softgels, supports heart & joint wellness) -> Tap orange cart.",
        },
        {
            "angle": "红宝石胶囊慢动作倾泻 ASMR",
            "persona": "极简质感种草型",
            "hook_text": "Zero fishy burps—finally an Omega-3 I actually take ✨",
            "ai_prompt": "Vertical 9:16 ultra-macro slow-motion UGC shot. Glowing ruby-red krill oil softgels pour from referenced TASTAKE bottle into a clear glass dish in warm morning sunlight. Native sound: satisfying capsule ASMR rattle.",
            "vo_outline": "ASMR Hook -> Small easy-to-swallow softgels with natural Astaxanthin -> Clean daily Omega-3 routine -> Linked below.",
        },
        {
            "angle": "30+ 极简晨间台面扫空",
            "persona": "自律生活方式型",
            "hook_text": "My only non-negotiable 30+ morning habit ☀️",
            "ai_prompt": "Vertical 9:16 POV iPhone shot sweeping cluttered supplement bottles off a modern bathroom counter, leaving only the referenced TASTAKE Antarctic Krill Oil bottle in natural daylight.",
            "vo_outline": "Simplify routine -> Consistency beats 10 dusty bottles -> TASTAKE Krill Oil supports daily vitality -> Check bundle deal.",
        },
    ],
    "focus_pouch": [
        {
            "angle": "横扫 $6 冰美式空杯与能量饮料墙",
            "persona": "算账对比吐槽型",
            "hook_text": "100% Nicotine-Free Focus Swap ⚡️ (No $6 Coffee)",
            "ai_prompt": "Vertical 9:16 American desk POV shot. Messy $6 iced coffee cups swept aside cleanly, revealing the referenced sleek TASTAKE Nicotine-Free Focus Pouch tin snapping open crisply next to a laptop. Native sound: sharp tin snap, voice saying 'Still spending $6 every afternoon just to crash at 4pm?'",
            "vo_outline": "Coffee cost & 4pm crash -> TASTAKE Focus Pouch: 100% Nicotine-Free, 0% Tobacco, Zero Sugar -> Smooth daily focus support in your pocket -> Orange cart.",
        },
        {
            "angle": "下午 2:30 桌面模糊变清晰视觉隐喻",
            "persona": "职场效率 POV 型",
            "hook_text": "The cleanest desk essential of 2026 (0% Nicotine)",
            "ai_prompt": "Vertical 9:16 home office UGC shot. Desk clock flips to 2:30 PM, hazy drowsy lighting snaps into crisp bright daylight as a hand opens the referenced TASTAKE Nicotine-Free Focus Pouch tin beside a mechanical keyboard.",
            "vo_outline": "2:30pm desk slump -> No jitters, no sugar, 100% nicotine-free -> Stay locked in for work or study -> Grab a tin below.",
        },
        {
            "angle": "电竞/深夜学习高频开盒 ASMR",
            "persona": "猎奇好物开箱型",
            "hook_text": "Zero crash, zero jitters, 0% nicotine 🔥",
            "ai_prompt": "Vertical 9:16 dynamic close-up on an aesthetic gaming and study desk. Hand slides referenced TASTAKE Nicotine-Free Focus Pouch tin across dark desk mat and pops the lid with crisp ASMR click.",
            "vo_outline": "ASMR lid pop -> Pocket-sized focus without sugary cans -> 100% nicotine-free & tobacco-free -> Pick your flavor in cart.",
        },
    ],
    "sleep_gummies": [
        {
            "angle": "凌晨 2:14 刷手机 → 切治愈暖光台灯",
            "persona": "熬夜共鸣闺蜜型",
            "hook_text": "POV: It's 2am and your brain won't quiet down 🧠",
            "ai_prompt": "Vertical 9:16 atmospheric American bedroom POV shot. Phone screen glows '2:14 AM' on nightstand, shifting smoothly into warm golden bedside lamp lighting up referenced TASTAKE Sleep Gummies bottle. Native sound: soothing chime.",
            "vo_outline": "2am racing thoughts -> Hate groggy pills -> 2 tasty TASTAKE Sleep Gummies 30 min before bed -> Support restful sleep, wake up refreshed -> Orange cart.",
        },
        {
            "angle": "软糖微距云朵般 Q 弹回弹 ASMR",
            "persona": "食欲质感仪式感型",
            "hook_text": "My favorite 10pm wind-down ritual 🌙✨",
            "ai_prompt": "Vertical 9:16 hyper-realistic macro slow-motion shot. Two vibrant sugar-dusted sleep gummies bounce softly onto a white ceramic dish beside referenced TASTAKE Sleep Gummies bottle under cozy warm evening lamp light.",
            "vo_outline": "Too tasty to be a bedtime supplement -> Phone down, lights dim, 2 gummies -> Gentle wind-down support with zero morning grogginess -> Linked below.",
        },
        {
            "angle": "告别沉重白药片 + 清晨阳光窗帘",
            "persona": "次日清醒体验型",
            "hook_text": "No more waking up feeling groggy ☀️",
            "ai_prompt": "Vertical 9:16 smooth lifestyle transition clip. Chalky white tablets pushed aside, revealing warm cozy nightstand with referenced TASTAKE Sleep Gummies bottle, transitioning to bright fresh morning sunlight through sheer curtains.",
            "vo_outline": "Tired of heavy mornings -> Gentle tasty gummy swap -> Supports calm restful sleep -> Grab the TikTok Shop deal below.",
        },
    ],
}


# -------------------- API 路由 --------------------

@app.get("/health", summary="健康检查与外部接口状态", operation_id="healthCheck")
def health_check():
    return {
        "status": "ok",
        "service": "TASTAKE Agent Backend",
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "integrations": {
            "magi2_mode": "live" if (os.getenv("MAGI2_API_BASE_URL") and os.getenv("MAGI2_API_KEY")) else "mock",
            "seedance_mode": "live" if (os.getenv("SEEDANCE_API_BASE_URL") and os.getenv("SEEDANCE_API_KEY")) else "mock",
            "publish_api_mode": "live" if (os.getenv("PUBLISH_API_BASE_URL") and os.getenv("PUBLISH_API_KEY")) else "mock",
            "jianying_draft_dir_exists": Path(os.getenv("JIANYING_DRAFT_DIR") or DEFAULT_JIANYING_DIR).exists(),
        },
    }


@app.post(
    "/api/v1/compliance/check",
    summary="美区保健品合规红线自检",
    operation_id="checkCompliance",
    dependencies=[Depends(verify_token)],
)
def api_check_compliance(req: ComplianceRequest):
    findings = compliance_checker.check_text(req.text)
    has_fatal = any("致命" in f["level"] for f in findings)
    return {
        "passed": len(findings) == 0,
        "blocked": has_fatal,
        "risk_count": len(findings),
        "findings": findings,
    }


@app.post(
    "/api/v1/fission/plan",
    summary="生成 3×3×3 爆款裂变脚本与 AI 钩子提示词方案",
    operation_id="generateFissionPlan",
    dependencies=[Depends(verify_token)],
)
def api_fission_plan(req: FissionPlanRequest):
    seeds = FISSION_SEEDS[req.product]
    variants = []
    for i in range(req.count):
        base = seeds[i % len(seeds)]
        variants.append({
            "variant_no": i + 1,
            "product": req.product,
            "target_model": req.preferred_model,
            "angle": base["angle"],
            "persona": base["persona"],
            "hook_text": base["hook_text"],
            "ai_hook_prompt": base["ai_prompt"],
            "vo_outline": base["vo_outline"],
        })
    return {
        "product": req.product,
        "count": len(variants),
        "variants": variants,
    }


@app.post(
    "/api/v1/hooks/generate",
    summary="调用 MAGI-2 / Seedance 2.5（或 Mock）生成前 4 秒 AI 钩子并自动入库",
    operation_id="generateAiHook",
    dependencies=[Depends(verify_token)],
)
def api_generate_hook(req: GenerateHookRequest):
    # 生成前强制过合规防火墙，避免花冤枉钱生成违规画面
    findings = compliance_checker.check_text(req.prompt)
    fatal = [f for f in findings if "致命" in f["level"]]
    if fatal:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "AI 钩子提示词命中美区合规红线，已自动拦截，请按建议修改后重试。",
                "findings": fatal,
            },
        )

    try:
        result = providers.generate_ai_hook(
            product=req.product,
            provider=req.provider,
            prompt=req.prompt,
            duration_sec=req.duration_sec,
            reference_image_urls=req.reference_image_urls,
        )
        return result
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post(
    "/api/v1/videos/batch-produce",
    summary="4 段式防重模块化批量混剪（输出剪映草稿 / FFmpeg 竖屏成片 / 排期表）",
    operation_id="batchProduceVideos",
    dependencies=[Depends(verify_token)],
)
def api_batch_produce(req: BatchProduceRequest):
    try:
        combos = batch_mix.build_unique_combos(req.product, req.count)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    draft_dir = os.getenv("JIANYING_DRAFT_DIR", "").strip() or DEFAULT_JIANYING_DIR

    if req.engine == "jianying":
        batch_mix.export_jianying_or_capcut(combos, "jianying", draft_dir)
    elif req.engine == "ffmpeg":
        batch_mix.export_ffmpeg(combos)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    records = []
    results = []
    for item in combos:
        mp4_path = RENDERED_DIR / f"{item['video_id']}.mp4"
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
            "engine": req.engine,
        })
        results.append({
            "video_id": item["video_id"],
            "hook_clip": item["clips"][0].name,
            "hook_text": item["hook_text"],
            "engine": req.engine,
            "output_path": str(mp4_path) if req.engine == "ffmpeg" else str(Path(draft_dir) / item["video_id"]),
            "preview_url_path": f"/files/rendered_mp4/{item['video_id']}.mp4" if req.engine == "ffmpeg" else None,
        })

    batch_mix.append_used_log(ROOT_DIR / "logs" / "used_combos.csv", records)
    return {
        "product": req.product,
        "engine": req.engine,
        "produced_count": len(results),
        "items": results,
    }


@app.post(
    "/api/v1/publish/queue",
    summary="推送视频至多账号发布软件待审队列（强制二次合规校验）",
    operation_id="queueVideoForPublish",
    dependencies=[Depends(verify_token)],
)
def api_publish_queue(req: PublishQueueRequest):
    findings = compliance_checker.check_text(req.caption)
    fatal = [f for f in findings if "致命" in f["level"]]
    if fatal:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "发布文案命中美区保健品违禁词，已拦截禁止推入发布队列！",
                "findings": fatal,
            },
        )
    try:
        return providers.push_to_publish_software(
            video_id=req.video_id,
            product=req.product,
            video_path=req.video_path,
            caption=req.caption,
            hashtags=req.hashtags,
            account_group=req.account_group,
            schedule_time_est=req.schedule_time_est,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("SERVER_HOST", "0.0.0.0")
    port = int(os.getenv("SERVER_PORT", "8000"))
    uvicorn.run("app:app", host=host, port=port, reload=False)
