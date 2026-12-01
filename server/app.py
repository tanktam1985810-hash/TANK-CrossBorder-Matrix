#!/usr/bin/env python3
"""
TASTAKE 智能体后端 API 服务（FastAPI）
同时支持：
  1. 国内版扣子（coze.cn）直接导入 OpenAPI 插件调用
  2. Dify / n8n / 本地大模型 Agent 直接调用
  3. 与本地 scripts/compliance_checker.py 和 scripts/batch_mix.py 完全共用一套逻辑
"""

import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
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
import studio_router  # noqa: E402
import viral_radar  # noqa: E402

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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 静态暴露已渲染 MP4 目录，方便扣子/飞书伙伴直接预览或下载成片
RENDERED_DIR = ROOT_DIR / "output" / "rendered_mp4"
RENDERED_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/files/rendered_mp4", StaticFiles(directory=str(RENDERED_DIR)), name="rendered_mp4")

# 挂载 TANK跨境矩阵 Web Studio 可视化工作台（include_in_schema=False，不影响扣子 OpenAPI 插件定义）
app.include_router(studio_router.router)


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
    count: int = Field(default=1, ge=1, le=30, description="本次批量生成不重复视频/草稿条数")
    engine: Literal["jianying", "ffmpeg", "plan"] = Field(
        default="ffmpeg",
        description="输出引擎：ffmpeg(直接渲染带字幕/配音竖屏MP4，云端推荐) / jianying(本地剪映草稿) / plan(去重排期表)",
    )
    vo_script: str = Field(
        default="",
        description="可选：英文口播稿（FFmpeg 模式将自动合成美式 TTS 配音并烧录同步 TikTok 风格字幕，系统会先过合规检查）",
    )
    tts_voice: str = Field(
        default="en-US-AriaNeural",
        description="英文配音音色：en-US-AriaNeural / en-US-JennyNeural / en-US-GuyNeural / en-US-AndrewNeural / elevenlabs",
    )
    burn_subtitles: bool = Field(default=True, description="是否自动在 TikTok 安全区烧录前3秒大字报与滚动英文字幕")
    demo_if_empty: bool = Field(default=True, description="当服务器暂未上传实拍素材时，是否自动使用占位演示素材跑通渲染")


class PerformanceReportRequest(BaseModel):
    video_id: str = Field(..., description="视频编号（如 TASTAKE_sleep_gummies_20261129_01）")
    product: ProductType = Field(..., description="产品代码：krill_oil / focus_pouch / sleep_gummies")
    account_name: str = Field(default="matrix_01", description="发布该视频的矩阵账号名")
    hook_text: str = Field(..., description="该视频前3秒大字报或核心钩子文案")
    vo_script: str = Field(default="", description="完整英文口播稿（爆款时自动沉淀进冠军库）")
    views_24h: int = Field(default=0, ge=0, description="发布 24 小时播放量")
    retention_3s: float = Field(default=0.0, ge=0.0, le=100.0, description="3秒完播率百分比（例如 38.5 表示 38.5%）")
    ctr: float = Field(default=0.0, ge=0.0, le=100.0, description="商品点击率百分比（例如 4.2）")
    orders: int = Field(default=0, ge=0, description="出单数")
    gpm: float = Field(default=0.0, ge=0.0, description="千次曝光成交额 GPM（美元）")
    notes: str = Field(default="", description="运营复盘备注（例如：哪个画面/评论区反响最好）")


class PublishQueueRequest(BaseModel):
    video_id: str = Field(..., description="视频编号（来自批量混剪接口返回的 video_id）")
    product: ProductType = Field(..., description="产品代码")
    video_path: str = Field(..., description="视频本地路径或下载链接")
    caption: str = Field(..., description="英文发布文案（系统会自动再跑一次合规防火墙）")
    hashtags: list[str] = Field(default_factory=lambda: ["#tiktokshop", "#wellnessroutine"], description="发布话题标签")
    account_group: str = Field(default="vertical_auto", description="目标分发矩阵分组（如 sleep_group / focus_group / krill_group）")
    schedule_time_est: str = Field(default="", description="可选：美东发布时间，例如 2026-11-29 21:00 EST")


# -------------------- 响应体模型（严格显式 type: object，兼容扣子 OpenAPI 3.0 校验） --------------------

class HealthResponse(BaseModel):
    status: str = Field(..., description="服务状态")
    service: str = Field(..., description="服务名称")
    time: str = Field(..., description="服务器当前时间")
    magi2_mode: str = Field(..., description="MAGI-2 当前模式：live 或 mock")
    seedance_mode: str = Field(..., description="Seedance 2.5 当前模式：live 或 mock")
    publish_api_mode: str = Field(..., description="发布软件 API 当前模式：live 或 mock")
    daily_ai_hooks_used: int = Field(..., description="今日已用 AI 钩子熔断额度")
    daily_ai_hooks_limit: int = Field(..., description="今日 AI 钩子熔断上限")
    daily_batch_videos_used: int = Field(..., description="今日已用批量出片额度")
    daily_batch_videos_limit: int = Field(..., description="今日批量出片熔断上限")


class ComplianceFinding(BaseModel):
    level: str = Field(..., description="风险级别")
    category: str = Field(..., description="风险类别")
    matched: str = Field(..., description="命中的高危词")
    reason: str = Field(..., description="违规原因")
    suggestion: str = Field(..., description="安全合规替换建议")


class ComplianceResponse(BaseModel):
    passed: bool = Field(..., description="是否全部合规通过")
    blocked: bool = Field(..., description="是否存在致命红线词需要拦截")
    risk_count: int = Field(..., description="风险/提醒条数")
    findings: list[ComplianceFinding] = Field(default_factory=list, description="详细风险列表")


class FissionVariant(BaseModel):
    variant_no: int = Field(..., description="变体序号")
    product: str = Field(..., description="产品代码")
    target_model: str = Field(..., description="目标视频模型")
    angle: str = Field(..., description="创意切入角度")
    persona: str = Field(..., description="口吻人设")
    hook_text: str = Field(..., description="前3秒英文大字报标题")
    ai_hook_prompt: str = Field(..., description="MAGI-2 / Seedance 2.5 英文提示词")
    vo_outline: str = Field(..., description="完整带货脚本大纲")


class FissionPlanResponse(BaseModel):
    product: str = Field(..., description="产品代码")
    count: int = Field(..., description="生成变体数量")
    variants: list[FissionVariant] = Field(default_factory=list, description="裂变方案列表")


class GenerateHookResponse(BaseModel):
    mode: str = Field(..., description="运行模式：live 或 mock")
    provider: str = Field(..., description="使用的模型提供方")
    status: str = Field(..., description="任务状态")
    saved_path: str = Field(default="", description="本地入库路径")
    clip_name: str = Field(default="", description="生成的片段文件名")
    message: str = Field(..., description="执行说明")


class ProducedItem(BaseModel):
    video_id: str = Field(..., description="视频唯一编号")
    hook_clip: str = Field(..., description="使用的开头素材文件名")
    hook_text: str = Field(..., description="前3秒大字报标题")
    engine: str = Field(..., description="使用的渲染引擎")
    output_path: str = Field(..., description="输出路径")
    preview_url_path: str = Field(default="", description="成片预览相对链接")


class BatchProduceResponse(BaseModel):
    product: str = Field(..., description="产品代码")
    engine: str = Field(..., description="输出引擎")
    produced_count: int = Field(..., description="成功生成的条数")
    items: list[ProducedItem] = Field(default_factory=list, description="生成结果列表")


class PublishQueueResponse(BaseModel):
    mode: str = Field(..., description="运行模式：live 或 mock")
    status: str = Field(..., description="入队状态")
    draft_only: bool = Field(..., description="是否为待审草稿模式")
    queue_file: str = Field(default="", description="本地队列文件路径")
    queue_size: int = Field(default=0, description="当前队列总条数")
    message: str = Field(..., description="执行说明")


class PerformanceReportResponse(BaseModel):
    recorded: bool = Field(..., description="是否成功录入复盘日志")
    promoted_to_winner: bool = Field(..., description="是否达到爆款门槛（出单>=3 或 24h播放>=3000）并自动沉淀进冠军库")
    tier: str = Field(..., description="自动评级：S_爆款冠军 / A_潜力可放大 / B_常规测试 / C_建议淘汰")
    winner_count: int = Field(..., description="当前历史爆款冠军库总条数")
    message: str = Field(..., description="复盘结论与下一步裂变建议")


class WinnerItem(BaseModel):
    video_id: str = Field(..., description="爆款视频编号")
    product: str = Field(..., description="产品代码")
    hook_text: str = Field(..., description="爆款前3秒大字报/钩子")
    vo_script: str = Field(default="", description="爆款完整口播稿")
    views_24h: int = Field(..., description="24小时播放量")
    retention_3s: float = Field(..., description="3秒完播率%")
    orders: int = Field(..., description="出单数")
    gpm: float = Field(..., description="GPM美元")
    recorded_at: str = Field(..., description="录入时间")


class WinnersListResponse(BaseModel):
    product_filter: str = Field(..., description="筛选的产品（all 表示全部）")
    total_winners: int = Field(..., description="命中的爆款冠军条数")
    winners: list[WinnerItem] = Field(default_factory=list, description="按出单数和播放量降序排列的爆款列表")


class ViralSearchRequest(BaseModel):
    product: ProductType = Field(..., description="产品代码：krill_oil / focus_pouch / sleep_gummies")
    keyword: str = Field(default="", description="可选英文搜索词（留空则自动使用该产品美区高转化关键词）")
    limit: int = Field(default=5, ge=1, le=20, description="返回爆款视频条数")


class ViralVideoItem(BaseModel):
    title: str = Field(..., description="视频标题或描述")
    creator: str = Field(..., description="创作者账号")
    source: str = Field(..., description="数据来源（tikhub_live / curated_us_gmv_benchmark / team_deconstructed_library）")
    views: int = Field(..., description="播放量")
    likes: int = Field(..., description="点赞量")
    hook_type: str = Field(..., description="前3秒钩子类型")
    hook_line: str = Field(..., description="核心爆款钩子英文台词")
    structure: str = Field(..., description="4段黄金结构摘要")
    url: str = Field(default="", description="原视频链接（如有）")


class ViralSearchResponse(BaseModel):
    mode: str = Field(..., description="检索模式：live_tikhub 或 curated_benchmark")
    product: str = Field(..., description="产品代码")
    keyword: str = Field(..., description="实际检索关键词")
    total: int = Field(..., description="返回条数")
    videos: list[ViralVideoItem] = Field(default_factory=list, description="美区爆款视频与结构列表")


class ViralDeconstructRequest(BaseModel):
    product: ProductType = Field(..., description="要复刻到的 TASTAKE 目标产品：krill_oil / focus_pouch / sleep_gummies")
    tiktok_url: str = Field(default="", description="可选：美区 TikTok 爆款视频链接（服务器自动提取公开标题与数据）")
    raw_transcript: str = Field(default="", description="可选：手动粘贴的竞品爆款英文口播稿或字幕")
    notes: str = Field(default="", description="可选：你观察到的爆款画面亮点备注")


class ViralDeconstructResponse(BaseModel):
    product: str = Field(..., description="目标产品")
    fetched_title: str = Field(..., description="提取到的原视频标题")
    fetched_author: str = Field(..., description="原作者")
    fetched_views: int = Field(..., description="原视频播放量")
    hook_type: str = Field(..., description="识别出的爆款钩子公式类型")
    removed_risky_words: list[str] = Field(default_factory=list, description="已自动识别并洗掉的竞品违规词")
    safe_hook_text: str = Field(..., description="洗稿后的美区合规前3秒钩子大字报")
    structure_summary: str = Field(..., description="4段黄金带货结构地图")
    grid_4panel_plan: str = Field(..., description="TASTAKE 2.0 宫格分镜方案（2x2高清4宫格+后段实拍）")
    magi2_seedance_prompt: str = Field(..., description="可直接用于 MAGI-2 / Seedance 2.5 的英文提示词")
    recommended_cta: str = Field(..., description="推荐结尾促单 CTA")
    saved_to_library: bool = Field(..., description="是否已自动归档进竞品拆解库")
    library_total: int = Field(..., description="拆解库累计条数")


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


# -------------------- 爆款数据回流闭环存储 --------------------

PERF_CSV = ROOT_DIR / "logs" / "performance_log.csv"
WINNERS_JSON = ROOT_DIR / "logs" / "winners.json"
WINNERS_MD = ROOT_DIR / "templates" / "06_TASTAKE_历史爆款冠军库.md"


def _load_winners() -> list[dict]:
    if not WINNERS_JSON.exists():
        return []
    try:
        return json.loads(WINNERS_JSON.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def _save_winners_and_markdown(winners: list[dict]):
    WINNERS_JSON.parent.mkdir(parents=True, exist_ok=True)
    winners_sorted = sorted(winners, key=lambda x: (x.get("orders", 0), x.get("views_24h", 0)), reverse=True)
    WINNERS_JSON.write_text(json.dumps(winners_sorted, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# TASTAKE 历史爆款冠军库（数据回流自动沉淀）",
        "",
        "> 本文件由 `POST /api/v1/analytics/report` 在出单 ≥ 3 单或 24h 播放 ≥ 3000 时自动沉淀生成，可直接同步回扣子知识库用于爆款裂变！",
        "",
        "| 产品 | 视频编号 | 出单数 | 24h播放 | 3s留存% | GPM($) | 爆款前3秒大字报 / Hook | 录入时间 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |",
    ]
    for w in winners_sorted[:50]:
        lines.append(
            f"| `{w['product']}` | `{w['video_id']}` | **{w['orders']}** | {w['views_24h']} | "
            f"{w['retention_3s']}% | ${w['gpm']} | {w['hook_text']} | {w['recorded_at']} |"
        )
    WINNERS_MD.parent.mkdir(parents=True, exist_ok=True)
    WINNERS_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


# -------------------- API 路由 --------------------

@app.get("/health", summary="健康检查与费用熔断状态", operation_id="healthCheck", response_model=HealthResponse)
def health_check():
    quota = providers.get_quota_status()
    return {
        "status": "ok",
        "service": "TASTAKE Agent Backend",
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "magi2_mode": "live" if (os.getenv("MAGI2_API_BASE_URL") and os.getenv("MAGI2_API_KEY")) else "mock",
        "seedance_mode": "live" if (os.getenv("SEEDANCE_API_BASE_URL") and os.getenv("SEEDANCE_API_KEY")) else "mock",
        "publish_api_mode": "live" if (os.getenv("PUBLISH_API_BASE_URL") and os.getenv("PUBLISH_API_KEY")) else "mock",
        **quota,
    }


@app.post(
    "/api/v1/compliance/check",
    summary="美区保健品合规红线自检",
    operation_id="checkCompliance",
    response_model=ComplianceResponse,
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
    summary="生成 3×3×3 爆款裂变脚本与 AI 钩子提示词方案（自动优先融合历史爆款冠军）",
    operation_id="generateFissionPlan",
    response_model=FissionPlanResponse,
    dependencies=[Depends(verify_token)],
)
def api_fission_plan(req: FissionPlanRequest):
    # 自动回流：如果冠军库已有该产品的已验证出单爆款，优先放在裂变前列！
    product_winners = [w for w in _load_winners() if w.get("product") == req.product]
    seeds = list(FISSION_SEEDS[req.product])
    for w in product_winners[:2]:
        seeds.insert(0, {
            "angle": f"🏆 历史爆款冠军二创（原视频 {w['video_id']}：出单 {w['orders']} 单 / 播放 {w['views_24h']}）",
            "persona": "已验证出单冠军模板裂变",
            "hook_text": w["hook_text"],
            "ai_prompt": FISSION_SEEDS[req.product][0]["ai_prompt"],
            "vo_outline": w.get("vo_script") or FISSION_SEEDS[req.product][0]["vo_outline"],
        })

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
    summary="调用 MAGI-2 / Seedance 2.5（或 Mock）生成前 4 秒 AI 钩子并自动入库（含每日费用熔断锁）",
    operation_id="generateAiHook",
    response_model=GenerateHookResponse,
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
        return {
            "mode": result.get("mode", "mock"),
            "provider": result.get("provider", req.provider),
            "status": result.get("status", "ready"),
            "saved_path": result.get("saved_path", ""),
            "clip_name": result.get("clip_name", ""),
            "message": result.get("message", "ok"),
        }
    except providers.DailyQuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post(
    "/api/v1/videos/batch-produce",
    summary="4 段式防重模块化批量混剪（支持自动英文 TTS 配音 + TikTok 安全区字幕烧录）",
    operation_id="batchProduceVideos",
    response_model=BatchProduceResponse,
    dependencies=[Depends(verify_token)],
)
def api_batch_produce(req: BatchProduceRequest):
    # 配音口播先过合规防火墙
    if req.vo_script.strip():
        findings = compliance_checker.check_text(req.vo_script)
        fatal = [f for f in findings if "致命" in f["level"]]
        if fatal:
            raise HTTPException(
                status_code=422,
                detail={"message": "配音口播脚本命中美区合规红线，已拦截！", "findings": fatal},
            )

    try:
        providers.consume_daily_quota("batch_videos", amount=req.count, is_mock=False)
        combos = batch_mix.build_unique_combos(req.product, req.count, demo_if_empty=req.demo_if_empty)
    except providers.DailyQuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    draft_dir = os.getenv("JIANYING_DRAFT_DIR", "").strip() or DEFAULT_JIANYING_DIR

    try:
        if req.engine == "jianying":
            batch_mix.export_jianying_or_capcut(combos, "jianying", draft_dir)
        elif req.engine == "ffmpeg":
            batch_mix.export_ffmpeg(
                combos,
                vo_script=req.vo_script,
                tts_voice=req.tts_voice,
                burn_subtitles=req.burn_subtitles,
            )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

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
            "vo_clip": item["vo"].name if item["vo"] else ("auto_tts" if req.vo_script.strip() else ""),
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
            "preview_url_path": f"/files/rendered_mp4/{item['video_id']}.mp4" if req.engine == "ffmpeg" else "",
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
    response_model=PublishQueueResponse,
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
        res = providers.push_to_publish_software(
            video_id=req.video_id,
            product=req.product,
            video_path=req.video_path,
            caption=req.caption,
            hashtags=req.hashtags,
            account_group=req.account_group,
            schedule_time_est=req.schedule_time_est or None,
        )
        return {
            "mode": res.get("mode", "mock"),
            "status": res.get("status", "pending_review"),
            "draft_only": bool(res.get("draft_only", True)),
            "queue_file": res.get("queue_file", ""),
            "queue_size": int(res.get("queue_size", 0)),
            "message": res.get("message", "ok"),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post(
    "/api/v1/analytics/report",
    summary="回传视频 24 小时投放数据并自动沉淀爆款冠军库（爆款数据回流闭环）",
    operation_id="reportVideoPerformance",
    response_model=PerformanceReportResponse,
    dependencies=[Depends(verify_token)],
)
def api_report_performance(req: PerformanceReportRequest):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # 自动分层评级
    if req.orders >= 3 or (req.views_24h >= 5000 and req.retention_3s >= 35.0):
        tier = "S_爆款冠军"
        promoted = True
        advice = "强烈建议 24 小时内围绕此 Hook 裂变 5~10 条变体铺满垂直组账号，并同步放进 Spark Ads / 达人脚本！"
    elif req.orders >= 1 or req.views_24h >= 3000 or req.retention_3s >= 32.0:
        tier = "A_潜力可放大"
        promoted = req.views_24h >= 3000
        advice = "开头留存或转化达标，建议保留前 3 秒 Hook，替换中后段实拍展示与更强 CTA 再测 3 条。"
    elif req.views_24h >= 500:
        tier = "B_常规测试"
        promoted = False
        advice = "流量正常但未爆发，检查前 3 秒大字报痛点是否够尖锐，或切换其他人群视角。"
    else:
        tier = "C_建议淘汰"
        promoted = False
        advice = "播放偏低，检查是否画面查重或账号未打稳垂直标签，建议淘汰该开头模板。"

    # 写入 CSV 全量复盘日志
    PERF_CSV.parent.mkdir(parents=True, exist_ok=True)
    exists = PERF_CSV.exists()
    fieldnames = [
        "recorded_at", "video_id", "product", "account_name", "tier",
        "views_24h", "retention_3s", "ctr", "orders", "gpm", "hook_text", "notes",
    ]
    with PERF_CSV.open("a", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not exists:
            writer.writeheader()
        writer.writerow({
            "recorded_at": now_str,
            "video_id": req.video_id,
            "product": req.product,
            "account_name": req.account_name,
            "tier": tier,
            "views_24h": req.views_24h,
            "retention_3s": req.retention_3s,
            "ctr": req.ctr,
            "orders": req.orders,
            "gpm": req.gpm,
            "hook_text": req.hook_text,
            "notes": req.notes,
        })

    winners = _load_winners()
    if promoted:
        # 去重更新
        winners = [w for w in winners if w.get("video_id") != req.video_id]
        winners.append({
            "video_id": req.video_id,
            "product": req.product,
            "hook_text": req.hook_text,
            "vo_script": req.vo_script,
            "views_24h": req.views_24h,
            "retention_3s": req.retention_3s,
            "orders": req.orders,
            "gpm": req.gpm,
            "recorded_at": now_str,
        })
        _save_winners_and_markdown(winners)

    return {
        "recorded": True,
        "promoted_to_winner": promoted,
        "tier": tier,
        "winner_count": len(winners),
        "message": f"[{tier}] 数据已入库。{advice}",
    }


@app.get(
    "/api/v1/analytics/winners",
    summary="查询历史爆款冠军库（供智能体优先裂变高出单模板）",
    operation_id="getWinningTemplates",
    response_model=WinnersListResponse,
    dependencies=[Depends(verify_token)],
)
def api_get_winners(product: str = "all", limit: int = 10):
    winners = _load_winners()
    if product and product != "all":
        winners = [w for w in winners if w.get("product") == product]
    winners = sorted(winners, key=lambda x: (x.get("orders", 0), x.get("views_24h", 0)), reverse=True)[:limit]
    return {
        "product_filter": product or "all",
        "total_winners": len(winners),
        "winners": winners,
    }


@app.post(
    "/api/v1/viral/search",
    summary="美区 TikTok 爆款视频雷达（支持 TikHub 实时抓榜 + 内置高 GMV 保健品爆款结构库）",
    operation_id="searchViralTikToks",
    response_model=ViralSearchResponse,
    dependencies=[Depends(verify_token)],
)
def api_search_viral(req: ViralSearchRequest):
    return viral_radar.search_viral_tiktoks(product=req.product, keyword=req.keyword, limit=req.limit)


@app.post(
    "/api/v1/viral/deconstruct",
    summary="输入 TikTok 爆款链接或口播文案，自动拆解 4 段结构 + 合规洗稿 + 生成 TASTAKE 2.0 宫格分镜与 MAGI-2 提示词",
    operation_id="deconstructViralVideo",
    response_model=ViralDeconstructResponse,
    dependencies=[Depends(verify_token)],
)
def api_deconstruct_viral(req: ViralDeconstructRequest):
    return viral_radar.deconstruct_viral_video(
        product=req.product,
        tiktok_url=req.tiktok_url,
        raw_transcript=req.raw_transcript,
        notes=req.notes,
    )


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("SERVER_HOST", "0.0.0.0")
    port = int(os.getenv("SERVER_PORT", "8000"))
    uvicorn.run("app:app", host=host, port=port, reload=False)
