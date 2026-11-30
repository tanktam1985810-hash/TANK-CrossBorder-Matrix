#!/usr/bin/env python3
"""
TASTAKE 美区 TikTok 图文轮播（Photo Mode）全自动批产引擎
严格落地「素材分桶 + 差异化主题矩阵 + 独立 Hook/CTA + 统一美式高转化版式 + 前置合规防火墙」：
  - 版式 A (brand_dark)   : 深绿/暗夜蓝高级纯色底 + 白黄双色粗体大字 + 居中圆角产品条/单品卡 + 底部 SWIPE 引导条（复刻保健品多品合集爆款版式）
  - 版式 B (blur_scene)   : 上下模糊延展场景底 + 顶部主题色条 + 粗描边白黄大字 + 居中高光阴影产品卡片 + 底部 SWIPE 引导条（复刻美区高CTR大字报版式）

用法示例：
  python scripts/carousel_maker.py --init
  python scripts/carousel_maker.py --product bundle_stack --count 2 --demo-if-empty
  python scripts/carousel_maker.py --product focus_pouch --style blur_scene --count 3 --demo-if-empty
"""

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))
import compliance_checker  # noqa: E402

PRODUCTS = ["krill_oil", "focus_pouch", "sleep_gummies", "bundle_stack"]
BUCKETS = ["01_clean_product", "02_scene_demo", "03_info_card"]
IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

W, H = 1080, 1920

# 品牌配色板（美区保健品高信任度视觉体系）
PALETTES = {
    "krill_oil": {
        "bg": (78, 32, 28),        # 100% 匹配 TasTake 磷虾油实拍礼盒高奢酒红色
        "accent": (185, 56, 48),   # 红宝石点缀
        "gold": (245, 208, 118),   # 礼盒香槟金高亮字
        "label": "TASTAKE 2+1 KRILL OIL DAILY PACK",
    },
    "focus_pouch": {
        "bg": (11, 46, 51),        # 深青绿极简科技底
        "accent": (20, 184, 166),  # 薄荷青点缀
        "gold": (253, 224, 71),    # 醒目亮黄字
        "label": "100% NICOTINE-FREE FOCUS",
    },
    "sleep_gummies": {
        "bg": (18, 22, 54),        # 静谧午夜蓝底
        "accent": (139, 92, 246),  # 柔和薰衣草紫
        "gold": (253, 224, 71),    # 暖星光黄字
        "label": "DUAL-CHAMBER DAY & NIGHT GUMMIES",
    },
    "bundle_stack": {
        "bg": (14, 77, 69),        # PDF 第8页同款经典高端保健品深祖母绿
        "accent": (234, 179, 8),   # 琥珀金
        "gold": (245, 208, 118),   # 香槟金高亮字
        "label": "TASTAKE 24-HOUR STACK",
    },
}

# 差异化主题矩阵：每个主题拥有完全独立的 Hook 封面、3 页差异化 Body（纯净产品/场景/信息卡）、独立社会认同 CTA
THEMES: dict[str, list[dict]] = {
    "bundle_stack": [
        {
            "theme_id": "24h_wellness_stack",
            "style": "brand_dark",
            "caption": "3 essentials. One clean 24-hour routine. Morning Krill Oil, 2PM 100% Nicotine-Free Focus Pouch, and 10PM Sleep Gummies. #tiktokshop #wellnessroutine #tastake",
            "slides": [
                {"bucket": "01_clean_product", "top_white": "3 ESSENTIALS.", "top_gold": "ONE 24-HOUR ROUTINE.", "sub": "the TASTAKE daily wellness stack", "body": "Morning vitality, 2PM clean focus (0% nicotine), and calm bedtime support — built to work together.", "footer": "SWIPE TO SEE WHAT'S INSIDE >>"},
                {"bucket": "02_scene_demo", "top_white": "8:00 AM", "top_gold": "ANTARCTIC KRILL OIL", "sub": "zero fishy burps · tiny ruby-red softgels", "body": "Start your morning with phospholipid Omega-3 & natural Astaxanthin to support heart, brain, and joint wellness.", "footer": "SWIPE FOR 2:00 PM >>"},
                {"bucket": "02_scene_demo", "top_white": "2:00 PM", "top_gold": "NICOTINE-FREE FOCUS POUCH", "sub": "100% nicotine-free · 0% tobacco · 0g sugar", "body": "Skip the $6 sugary energy drink crash. Clean pocket-sized focus support for desk, study, or gym.", "footer": "SWIPE FOR 10:00 PM >>"},
                {"bucket": "03_info_card", "top_white": "10:00 PM", "top_gold": "SLEEP GUMMIES", "sub": "tasty bedtime ritual · no morning grogginess", "body": "Phone down, dim the lights, chew 2 tasty gummies 30 minutes before bed to support restful sleep.", "footer": "SWIPE FOR THE BUNDLE >>"},
                {"bucket": "01_clean_product", "top_white": "WHY THOUSANDS", "top_gold": "UPGRADED THEIR STACK", "sub": "clean ingredients · daily consistency made easy", "body": "Grab the individual bottles or save with the TASTAKE bundle in the orange TikTok Shop cart below.", "footer": "TAP THE ORANGE CART BELOW"},
            ],
        },
        {
            "theme_id": "ditch_3_bad_habits",
            "style": "blur_scene",
            "caption": "3 daily habits I swapped in 2026: giant fishy pills, $6 afternoon energy drinks, and chalky sleep tablets. #tiktokshopfinds #dailyroutine",
            "slides": [
                {"bucket": "02_scene_demo", "top_white": "3 HABITS I DROPPED", "top_gold": "IN MY DAILY ROUTINE", "sub": "and the clean swaps that actually stuck", "body": "No giant horse pills, no $6 sugar crash, no groggy mornings.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "SWAP #1:", "top_gold": "GIANT FISHY PILLS", "sub": "-> tiny ruby-red Antarctic Krill Oil", "body": "Easy to swallow, zero fishy aftertaste, clean phospholipid Omega-3 support.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "SWAP #2:", "top_gold": "$6 ENERGY DRINKS", "sub": "-> 100% Nicotine-Free Focus Pouches", "body": "Zero sugar, zero tobacco, zero 4PM crash — right in your pocket.", "footer": "SWIPE >>"},
                {"bucket": "03_info_card", "top_white": "SWAP #3:", "top_gold": "CHALKY NIGHT PILLS", "sub": "-> tasty TASTAKE Sleep Gummies", "body": "Gentle wind-down support so you wake up feeling refreshed.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "START WITH ONE", "top_gold": "OR GRAB THE STACK", "sub": "fast shipping directly on TikTok Shop", "body": "All three are linked right below in the orange shopping cart.", "footer": "TAP THE ORANGE CART BELOW"},
            ],
        },
    ],
    "krill_oil": [
        {
            "theme_id": "krill_2plus1_mint_pack",
            "style": "brand_dark",
            "caption": "2 chewable ruby-red Antarctic Krill Oil softgels + 1 mint tablet inside every grab-and-go daily pack. Fresh finish, zero bulky bottles, cGMP certified. #krilloil #omega3 #tiktokshop #tastake",
            "slides": [
                {"bucket": "01_clean_product", "top_white": "2+1 DAILY PACK.", "top_gold": "ZERO FISHY AFTERTASTE.", "sub": "TasTake Antarctic Krill Oil Chewable Daily Pack", "body": "2 ruby-red chewable krill oil softgels + 1 mint tablet inside every pocket pack.", "footer": "SWIPE TO SEE WHAT'S INSIDE >>"},
                {"bucket": "02_scene_demo", "top_white": "TOSS ONE IN", "top_gold": "YOUR POCKET & GO", "sub": "30 individual daily packs per box", "body": "No giant dusty bottles on the counter. Built for busy workdays and travel.", "footer": "SWIPE >>"},
                {"bucket": "03_info_card", "top_white": "CHEWABLE KRILL OIL", "top_gold": "+ BUILT-IN MINT", "sub": "phospholipids · EPA & DHA · natural Astaxanthin", "body": "The mint tablet right inside helps keep your breath fresh after taking Omega-3.", "footer": "SWIPE >>"},
                {"bucket": "02_scene_demo", "top_white": "TINY RUBY-RED", "top_gold": "CHEWABLE SOFTGELS", "sub": "cGMP certified · Wellness for a freer life", "body": "Easy to chew, clean Antarctic Omega-3 support for heart, brain, and daily vitality.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "30 DAYS OF", "top_gold": "EFFORTLESS OMEGA-3", "sub": "grab the 30-pack box in TikTok Shop", "body": "Tap the orange shopping cart below to try the 2+1 daily pack switch.", "footer": "TAP THE ORANGE CART BELOW"},
            ],
        },
        {
            "theme_id": "krill_pocket_swap",
            "style": "blur_scene",
            "caption": "Why I ditched giant fishy horse pills for these 2+1 pocket Krill Oil + Mint daily packs! #morningroutine #krilloil #tiktokshopfinds #tastake",
            "slides": [
                {"bucket": "02_scene_demo", "top_white": "WHY I DITCHED", "top_gold": "GIANT FISHY PILLS", "sub": "meet the 2+1 Krill Oil + Mint Daily Pack", "body": "2 chewable ruby-red softgels + 1 mint tablet sealed fresh for every day.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "POCKET-SIZED", "top_gold": "30 DAILY PACKS", "sub": "TasTake · Wellness for a freer life", "body": "Keep one in your jeans pocket, laptop bag, or desk drawer — zero skipped days.", "footer": "SWIPE >>"},
                {"bucket": "03_info_card", "top_white": "PHOSPHOLIPIDS", "top_gold": "EPA · DHA · ASTAXANTHIN", "sub": "cGMP certified daily supplement", "body": "Clean daily Omega-3 support without dreading fishy burps 20 minutes later.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "UPGRADE YOUR", "top_gold": "DAILY OMEGA-3", "sub": "30 grab-and-go packs per box", "body": "Linked directly in the orange TikTok Shop cart right below.", "footer": "TAP THE ORANGE CART BELOW"},
            ],
        },
    ],
    "focus_pouch": [
        {
            "theme_id": "focus_no_6_coffee",
            "style": "blur_scene",
            "caption": "My $180/month energy drink habit vs. 100% Nicotine-Free Focus Pouches. Zero sugar, zero crash. #focuspouch #nicotinefree #tiktokshop",
            "slides": [
                {"bucket": "02_scene_demo", "top_white": "$6 ENERGY DRINKS", "top_gold": "OR THIS POCKET TIN?", "sub": "100% NICOTINE-FREE · 0% TOBACCO", "body": "Skip the 40g of sugar and brutal 4PM crash.", "footer": "SWIPE >>"},
                {"bucket": "03_info_card", "top_white": "WAIT... WHAT ARE", "top_gold": "FOCUS POUCHES?", "sub": "zero nicotine · zero tobacco · zero sugar", "body": "A clean, pocket-sized way to support smooth daily focus without lugging cans.", "footer": "SWIPE >>"},
                {"bucket": "02_scene_demo", "top_white": "BUILT FOR", "top_gold": "2:30 PM DESK SLUMPS", "sub": "office · study · gaming · long drives", "body": "No mixing powders, no coffee jitters, ready in seconds.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "PICK YOUR FAVORITE", "top_gold": "FLAVOR BELOW", "sub": "100% Nicotine-Free · Fast TikTok Shop Shipping", "body": "Grab a single tin or multi-pack deal in the orange cart below.", "footer": "TAP THE ORANGE CART BELOW"},
            ],
        },
        {
            "theme_id": "focus_10h_workday",
            "style": "brand_dark",
            "caption": "Clean 10-hour workday focus with 0% nicotine and 0g sugar. #productivity #desksetup #nicotinefree",
            "slides": [
                {"bucket": "01_clean_product", "top_white": "CLEANEST DESK", "top_gold": "ESSENTIAL OF 2026", "sub": "100% NICOTINE-FREE FOCUS POUCH", "body": "Smooth daily focus support without shaky hands or afternoon crashes.", "footer": "SWIPE TO SEE WHY >>"},
                {"bucket": "02_scene_demo", "top_white": "NO JITTERS.", "top_gold": "NO SUGAR CRASH.", "sub": "0% tobacco · 0% nicotine · 0g sugar", "body": "Fits in your pocket, desk drawer, or gym bag.", "footer": "SWIPE >>"},
                {"bucket": "03_info_card", "top_white": "10-HOUR WORKDAY", "top_gold": "SECRET WEAPON", "sub": "clean focus whenever you need to lock in", "body": "Discreet, crisp flavor, zero liquid spills near your laptop.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "TRY YOUR FIRST", "top_gold": "TIN TODAY", "sub": "100% Nicotine-Free · Linked Below", "body": "Tap the orange cart to grab the starter multi-pack deal.", "footer": "TAP THE ORANGE CART BELOW"},
            ],
        },
    ],
    "sleep_gummies": [
        {
            "theme_id": "sleep_3am_ritual",
            "style": "brand_dark",
            "caption": "Still awake at 3:04 AM? My 30-minute wind-down ritual with tasty Sleep Gummies and zero morning grogginess. #sleepgummies #nightroutine #tiktokshop",
            "slides": [
                {"bucket": "02_scene_demo", "top_white": "STILL AWAKE AT", "top_gold": "3:04 AM?", "sub": "my 30-minute bedtime wind-down ritual", "body": "When your brain won't stop replaying 2016, try this calmer reset.", "footer": "SWIPE FOR THE 3 STEPS >>"},
                {"bucket": "02_scene_demo", "top_white": "STEP 1 & 2:", "top_gold": "PHONE DOWN, LIGHTS DIM", "sub": "no doomscrolling in bed", "body": "Put your phone across the room and switch on a warm amber lamp.", "footer": "SWIPE FOR STEP 3 >>"},
                {"bucket": "01_clean_product", "top_white": "STEP 3:", "top_gold": "2 TASTY SLEEP GUMMIES", "sub": "soft, bouncy, zero chalky pills", "body": "Supports calm, restful sleep so you wake up feeling refreshed.", "footer": "SWIPE >>"},
                {"bucket": "03_info_card", "top_white": "WAKE UP REFRESHED.", "top_gold": "NO GROGGINESS.", "sub": "gentle nightly routine support", "body": "Skip heavy tablets that leave you dragging through your whole morning.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "SAVE THIS FOR", "top_gold": "TONIGHT'S ROUTINE", "sub": "TikTok Shop bundle deal live now", "body": "Tap the orange shopping cart below to try TASTAKE Sleep Gummies.", "footer": "TAP THE ORANGE CART BELOW"},
            ],
        },
        {
            "theme_id": "sleep_no_groggy_morning",
            "style": "blur_scene",
            "caption": "Tired of sleeping 8 hours and waking up feeling exhausted? Switch from chalky tablets to tasty Sleep Gummies. #bedtimeroutine #tiktokshopfinds",
            "slides": [
                {"bucket": "02_scene_demo", "top_white": "SLEEP 8 HOURS,", "top_gold": "STILL WAKE UP TIRED?", "sub": "why I ditched heavy nighttime pills", "body": "A gentler, tastier way to wind down before bed.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "TASTES LIKE", "top_gold": "A BEDTIME TREAT", "sub": "TASTAKE Sleep Gummies", "body": "Easy to chew, delicious flavor, made for nightly consistency.", "footer": "SWIPE >>"},
                {"bucket": "03_info_card", "top_white": "CALM NIGHTS.", "top_gold": "CLEAR MORNINGS.", "sub": "supports restful sleep without the fog", "body": "Take 2 gummies 30 minutes before bed as part of your evening ritual.", "footer": "SWIPE >>"},
                {"bucket": "01_clean_product", "top_white": "TRY THEM", "top_gold": "TONIGHT", "sub": "check the multi-bottle deal below", "body": "Linked right here in the orange TikTok Shop cart.", "footer": "TAP THE ORANGE CART BELOW"},
            ],
        },
    ],
}


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        # Windows 高清无衬线粗体（最接近 PDF 第7/8页美式 Impact/Arial Black 视觉风格）
        r"C:\Windows\Fonts\impact.ttf" if bold and size >= 60 else r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        # Linux Ubuntu 字体回退
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    lines, cur = [], []
    for w in words:
        trial = " ".join(cur + [w])
        bbox = draw.textbbox((0, 0), trial, font=font)
        if cur and (bbox[2] - bbox[0]) > max_width:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return lines


def _draw_centered_outlined(draw: ImageDraw.ImageDraw, text: str, y: int, font, fill, stroke_fill=(0, 0, 0), stroke_width=4) -> int:
    lines = _wrap_text(draw, text, font, max_width=W - 140)
    cur_y = y
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font, stroke_width=stroke_width)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        x = (W - tw) // 2
        draw.text((x, cur_y), line, font=font, fill=fill, stroke_width=stroke_width, stroke_fill=stroke_fill)
        cur_y += th + 18
    return cur_y


def _make_demo_product_card(product: str, bucket: str, out_path: Path):
    """未放入真实产品图时的专业占位产品卡片，方便今天先验收排版效果"""
    pal = PALETTES[product]
    card = Image.new("RGB", (900, 900), (248, 250, 252))
    d = ImageDraw.Draw(card)
    # 画一个简洁立体的瓶身/盒装剪影示意
    d.rounded_rectangle([80, 80, 820, 820], radius=36, fill=(241, 245, 249), outline=pal["accent"], width=6)
    d.rounded_rectangle([290, 220, 610, 660], radius=48, fill=pal["bg"], outline=pal["gold"], width=6)
    d.rounded_rectangle([340, 165, 560, 235], radius=16, fill=(30, 41, 59))
    f_big = _load_font(46, bold=True)
    f_sm = _load_font(28, bold=False)
    for idx, txt in enumerate(["TASTAKE", product.upper().replace("_", " "), f"[{bucket}]", "Replace with real photo"]):
        font = f_big if idx == 0 else f_sm
        color = pal["gold"] if idx == 0 else ((255, 255, 255) if idx < 3 else (100, 116, 139))
        bbox = d.textbbox((0, 0), txt, font=font)
        tw = bbox[2] - bbox[0]
        yy = 340 + idx * 65 if idx < 3 else 715
        d.text(((900 - tw) // 2, yy), txt, font=font, fill=color)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    card.save(out_path, format="PNG")


def init_carousel_buckets():
    base = ROOT_DIR / "assets" / "carousel_buckets"
    for p in PRODUCTS:
        for b in BUCKETS:
            (base / p / b).mkdir(parents=True, exist_ok=True)
    print(f"✅ 已初始化图文分桶素材库：{base}")
    print("请设计师/运营将真实照片按类型归类放进 01_clean_product / 02_scene_demo / 03_info_card！")


def _pick_bucket_image(product: str, bucket: str, idx: int, demo_if_empty: bool) -> Path:
    folder = ROOT_DIR / "assets" / "carousel_buckets" / product / bucket
    folder.mkdir(parents=True, exist_ok=True)
    imgs = sorted([p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMG_EXTS])
    if not imgs:
        if not demo_if_empty:
            raise FileNotFoundError(f"缺少图文素材：请在 {folder} 放入至少 1 张真实产品/场景图（.png/.jpg）！")
        demo = folder / f"DEMO_{product}_{bucket}.png"
        _make_demo_product_card(product, bucket, demo)
        imgs = [demo]
    return imgs[idx % len(imgs)]


def _fit_cover(im: Image.Image, target_w: int, target_h: int) -> Image.Image:
    src_ratio = im.width / im.height
    tgt_ratio = target_w / target_h
    if src_ratio > tgt_ratio:
        new_h = target_h
        new_w = int(target_h * src_ratio)
    else:
        new_w = target_w
        new_h = int(target_w / src_ratio)
    resized = im.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _paste_rounded_card(canvas: Image.Image, img_path: Path, box_w: int, box_h: int, center_y: int, radius: int = 32):
    photo = _fit_cover(Image.open(img_path).convert("RGB"), box_w, box_h)
    mask = Image.new("L", (box_w, box_h), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, box_w, box_h], radius=radius, fill=255)

    x = (W - box_w) // 2
    y = center_y - box_h // 2

    # 阴影底框
    shadow = Image.new("RGBA", (box_w + 24, box_h + 24), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([12, 12, box_w + 12, box_h + 12], radius=radius, fill=(0, 0, 0, 120))
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
    canvas_rgba = canvas.convert("RGBA")
    canvas_rgba.alpha_composite(shadow, (x - 12, y - 4))
    canvas.paste(canvas_rgba.convert("RGB"))

    canvas.paste(photo, (x, y), mask)


def render_slide(product: str, slide: dict, img_path: Path, style: str, out_path: Path):
    pal = PALETTES[product]

    if style == "blur_scene":
        # 版式 B：上下模糊延展场景底 + 顶部主题色条 + 居中实拍高光卡片（PDF 第7/8页高CTR风）
        bg_photo = _fit_cover(Image.open(img_path).convert("RGB"), W, H)
        canvas = bg_photo.filter(ImageFilter.GaussianBlur(28))
        # 叠一层深色半透明压暗，保证白黄大字极高对比度
        overlay = Image.new("RGBA", (W, H), (10, 15, 25, 135))
        canvas = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
        draw = ImageDraw.Draw(canvas)
        # 顶部 18px 品牌色条
        draw.rectangle([0, 0, W, 18], fill=pal["accent"])
        y = 145
        y = _draw_centered_outlined(draw, slide["top_white"], y, _load_font(78, True), (255, 255, 255), stroke_width=6)
        y = _draw_centered_outlined(draw, slide["top_gold"], y + 4, _load_font(78, True), pal["gold"], stroke_width=6)
        if slide.get("sub"):
            _draw_centered_outlined(draw, slide["sub"], y + 12, _load_font(34, False), (226, 232, 240), stroke_width=3)
        _paste_rounded_card(canvas, img_path, box_w=860, box_h=780, center_y=960, radius=32)
        draw = ImageDraw.Draw(canvas)
        _draw_centered_outlined(draw, slide["body"], 1410, _load_font(38, True), (255, 255, 255), stroke_width=4)
    else:
        # 版式 A：深绿/午夜蓝/深红纯色高级保健品风（PDF 第8页左图同款）
        canvas = Image.new("RGB", (W, H), pal["bg"])
        draw = ImageDraw.Draw(canvas)
        draw.rectangle([0, 0, W, 16], fill=pal["gold"])
        y = 190
        y = _draw_centered_outlined(draw, slide["top_white"], y, _load_font(82, True), (255, 255, 255), stroke_width=0)
        y = _draw_centered_outlined(draw, slide["top_gold"], y + 6, _load_font(74, True), pal["gold"], stroke_width=0)
        if slide.get("sub"):
            _draw_centered_outlined(draw, slide["sub"], y + 18, _load_font(34, False), (203, 213, 225), stroke_width=0)
        _paste_rounded_card(canvas, img_path, box_w=860, box_h=720, center_y=980, radius=28)
        draw = ImageDraw.Draw(canvas)
        _draw_centered_outlined(draw, slide["body"], 1405, _load_font(36, False), (241, 245, 249), stroke_width=0)

    # 底部黑色引导条（避开 TikTok 最底端操作栏，置于 H-170 ~ H-90 清晰区）
    draw.rectangle([0, H - 175, W, H - 95], fill=(8, 10, 16))
    f_foot = _load_font(32, True)
    foot_txt = slide.get("footer", "SWIPE >>")
    bbox = draw.textbbox((0, 0), foot_txt, font=f_foot)
    draw.text(((W - (bbox[2] - bbox[0])) // 2, H - 154), foot_txt, font=f_foot, fill=pal["gold"])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")


def produce_carousels(product: str, count: int = 2, style_override: str = "", demo_if_empty: bool = False) -> list[dict]:
    theme_pool = THEMES[product]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_root = ROOT_DIR / "output" / "carousels"
    manifest_rows = []

    for i in range(count):
        theme = theme_pool[i % len(theme_pool)]
        style = style_override or theme["style"]

        # 前置合规防火墙：渲染前检查整套图文的全部文字 + 发布文案
        all_text = theme["caption"] + "\n" + "\n".join(
            f"{s['top_white']} {s['top_gold']} {s.get('sub', '')} {s['body']}" for s in theme["slides"]
        )
        findings = compliance_checker.check_text(all_text)
        fatal = [f for f in findings if "致命" in f["level"]]
        if fatal:
            raise ValueError(f"图文主题 [{theme['theme_id']}] 命中合规红线词：{fatal[0]['matched']} -> {fatal[0]['reason']}")

        deck_id = f"CAROUSEL_{product}_{theme['theme_id']}_{ts}_{i+1:02d}"
        deck_dir = out_root / deck_id
        deck_dir.mkdir(parents=True, exist_ok=True)

        slide_files = []
        for s_idx, slide in enumerate(theme["slides"], start=1):
            img_path = _pick_bucket_image(product, slide["bucket"], i + s_idx - 1, demo_if_empty=demo_if_empty)
            out_slide = deck_dir / f"slide_{s_idx:02d}.png"
            render_slide(product, slide, img_path, style=style, out_path=out_slide)
            slide_files.append(out_slide.name)

        (deck_dir / "post_caption.txt").write_text(theme["caption"] + "\n", encoding="utf-8")
        manifest_rows.append({
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "deck_id": deck_id,
            "product": product,
            "theme_id": theme["theme_id"],
            "style": style,
            "slides_count": len(slide_files),
            "folder": str(deck_dir),
            "caption": theme["caption"],
        })
        print(f"🖼️ 已批量生成图文轮播：{deck_id}（{len(slide_files)} 张 1080x1920，版式：{style}）")

    manifest_csv = out_root / f"publish_manifest_{product}_{ts}.csv"
    with manifest_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(manifest_rows[0].keys()))
        writer.writeheader()
        writer.writerows(manifest_rows)
    print(f"📄 已导出图文发布清单：{manifest_csv}")
    return manifest_rows


def main():
    parser = argparse.ArgumentParser(description="TASTAKE 美区 TikTok 图文轮播 (Photo Mode) 批量生成引擎")
    parser.add_argument("--init", action="store_true", help="初始化三桶素材目录结构")
    parser.add_argument("--product", choices=PRODUCTS, default="bundle_stack", help="产品线（含 bundle_stack 三品24小时合集）")
    parser.add_argument("--count", type=int, default=2, help="本次批量生成图文套数（默认 2 套）")
    parser.add_argument("--style", choices=["", "brand_dark", "blur_scene"], default="", help="可选：强制指定版式风格")
    parser.add_argument("--demo-if-empty", action="store_true", help="无真实图片时自动生成演示产品卡验收版式")
    args = parser.parse_args()

    if args.init:
        init_carousel_buckets()
        return

    produce_carousels(args.product, count=args.count, style_override=args.style, demo_if_empty=args.demo_if_empty)


if __name__ == "__main__":
    main()
