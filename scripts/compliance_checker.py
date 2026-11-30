#!/usr/bin/env python3
"""
TASTAKE 美区 TikTok Shop 保健品脚本合规违禁词自检工具
支持扫描单个文本文件、CSV 表格，或交互式粘贴英文脚本直接检测。
"""

import argparse
import csv
import re
import sys
from pathlib import Path

# 高危违禁词规则：(正则, 风险等级, 类别, 风险原因, 合规替换建议)
COMPLIANCE_RULES = [
    # --- 通用医疗疗效宣称（FDA / FTC / TTS 致命红线）---
    (r"\b(cure|cures|cured|curing)\b", "🔴 致命", "通用医疗宣称", "严禁宣称治愈疾病", "改为 support / promote / help maintain"),
    (r"\b(treat|treats|treated|treating|treatment)\b", "🔴 致命", "通用医疗宣称", "严禁宣称治疗疾病", "改为 support daily wellness / designed for"),
    (r"\b(prevent|prevents|prevented|preventing|prevention)\b", "🔴 致命", "通用医疗宣称", "严禁宣称预防疾病", "改为 support healthy... / help maintain..."),
    (r"\b(heal|heals|healed|healing)\b", "🔴 致命", "通用医疗宣称", "医疗修复宣称易判违规", "改为 support recovery / support daily comfort"),
    (r"\bfda\s*approved\b", "🔴 致命", "虚假资质宣称", "膳食补充剂无 FDA 批准！", "改为 Made in an FDA-registered facility / GMP certified"),
    (r"\b(100%\s*works|guaranteed\s*results|instant\s*relief|works\s*instantly|miracle)\b", "🔴 致命", "绝对化夸大", "严禁绝对化效果与瞬间见效承诺", "改为 part of my daily routine / I noticed a difference"),
    (r"\b(replace[sd]?\s*(your\s*)?(meds|medication|prescription)|stop\s*taking\s*your\s*(meds|pills))\b", "🔴 致命", "替代药物宣称", "严禁引导停药或替代处方药", "改为 a gentle daily supplement option"),
    (r"\b(zero|no)\s*side\s*effects\b", "🟠 高危", "绝对安全宣称", "避免绝对化安全承诺", "改为 clean ingredients / gentle formula"),
    (r"\bbefore\s*(and|&)\s*after\b", "🟠 高危", "前后对比风险", "健康类目易触发夸大前后对比审核", "改用使用习惯/产品形态对比"),

    # --- 磷虾油专属疾病雷区 ---
    (r"\b(heart\s*disease|cardiovascular\s*disease|heart\s*attack|stroke)\b", "🔴 致命", "磷虾油疾病词", "涉及心血管疾病名称", "改为 supports heart & cardiovascular wellness"),
    (r"\b(lower[s]?\s*cholesterol|reduce[s]?\s*blood\s*pressure|hypertension|unclog[s]?\s*arteries)\b", "🔴 致命", "磷虾油病理指标", "涉及具体临床指标干预", "改为 supports daily heart wellness / Omega-3 support"),
    (r"\b(arthritis|rheumatoid|joint\s*pain|chronic\s*pain|inflammation)\b", "🔴 致命", "磷虾油疾病/炎症词", "严禁宣称缓解关节炎或消除炎症/疼痛", "改为 supports joint comfort & mobility"),
    (r"\b(alzheimer['’]?s?|dementia)\b", "🔴 致命", "磷虾油疾病词", "严禁关联老年痴呆症", "改为 supports brain & cognitive wellness"),

    # --- Focus Pouch 专属雷区（烟草/尼古丁误判 + ADHD）---
    (r"\b(zyn|snus|dip\s*pouch|lip\s*pillow|upper\s*decky|nic\s*hit|buzz)\b", "🔴 致命", "Focus Pouch 烟草误判", "极易触发 TikTok 烟草/尼古丁机审封禁！", "删除烟草暗语，改为 clean focus pouch / pocket-sized focus"),
    (r"\b(quit\s*(nicotine|smoking|vaping)|stop\s*(smoking|vaping)|tobacco\s*alternative|nicotine\s*alternative)\b", "🔴 致命", "Focus Pouch 戒烟宣称", "“戒烟/替烟”直接触发受限商品审核", "直接正面写 100% Nicotine-Free, Zero Tobacco, Clean Focus"),
    (r"\b(adhd|adderall|ritalin|attention\s*disorder)\b", "🔴 致命", "Focus Pouch 疾病/处方药", "严禁关联 ADHD 或精神类处方药", "改为 supports clean daily focus / helps stay locked in"),
    (r"\bbrain\s*fog\b", "🟠 高危", "Focus Pouch 症状擦边", "部分机审会把 brain fog 归为医疗症状", "改为 afternoon slump / midday fatigue / stay sharp"),

    # --- 睡眠软糖专属雷区 ---
    (r"\b(insomnia|sleep\s*disorder|sleep\s*apnea)\b", "🔴 致命", "睡眠软糖疾病词", "严禁提及失眠症等诊断名词", "改为 supports restful sleep / helps you wind down"),
    (r"\b(anxiety|depression|panic\s*attack|stress\s*disorder)\b", "🔴 致命", "睡眠软糖精神疾病词", "严禁宣称缓解焦虑症/抑郁症", "改为 calm evening routine / unwind after a busy day"),
    (r"\b(ambien|sleeping\s*pills?|sedative|knock[s]?\s*(you\s*)?out)\b", "🔴 致命", "睡眠软糖药物/强效词", "严禁对标安眠药或夸大昏睡效果", "改为 gentle bedtime support / smooth transition to sleep"),

    # --- 发布关：TikTok Shop 站外引流红线（极易直接断车封号！） ---
    (r"\b(link\s*in\s*(my\s*)?bio|check\s*(my\s*)?bio|dm\s*me|message\s*me\s*to\s*buy|whatsapp|telegram)\b", "🔴 致命", "发布关-站外引流红线", "TikTok Shop 挂车内容严禁引导站外私聊或 Bio 跳转！", "改为 tap the orange TikTok Shop cart below"),
    (r"\b(amazon|walmart|shopify|order\s*on\s*(our|my)\s*website|buy\s*on\s*(our|my)\s*site)\b", "🔴 致命", "发布关-站外电商平台", "严禁在挂车视频提及站外购买渠道", "改为 grab yours right here on TikTok Shop"),

    # --- 素材关：编造数据 / 未经证实百分比 / 虚假评价 ---
    (r"\b(clinically\s*proven|doctor\s*recommended|9[0-9]%\s*of\s*(users|people|customers)|100%\s*satisfaction)\b", "🟠 高危", "素材关-未经证实数据宣称", "严禁编造临床数据、百分比或医生背书，无官方实证极易下架", "改为个人真实体验描述或包装实印资质（如 GMP / Third-party tested）"),
]

# Focus Pouch 专项正检提醒：如果文本提到了 pouch，检查是否忘了标 nicotine-free
POUCH_PATTERN = re.compile(r"\bpouch(es)?\b", re.IGNORECASE)
NICOTINE_FREE_PATTERN = re.compile(r"\b(nicotine[\s-]*free|0%\s*nicotine|zero\s*nicotine|no\s*nicotine)\b", re.IGNORECASE)


def check_text(text: str) -> list[dict]:
    findings = []
    for pattern, level, category, reason, suggestion in COMPLIANCE_RULES:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            findings.append({
                "level": level,
                "category": category,
                "matched": match.group(0),
                "reason": reason,
                "suggestion": suggestion,
            })

    # 如果是 Focus Pouch 脚本但全文没出现 Nicotine-Free，给出安全提醒
    if POUCH_PATTERN.search(text) and not NICOTINE_FREE_PATTERN.search(text):
        findings.append({
            "level": "🟡 建议补充",
            "category": "Focus Pouch 防误判保护",
            "matched": "(检测到 pouch 但未声明无尼古丁)",
            "reason": "TikTok 机审极易把 Pouch 误判为尼古丁袋",
            "suggestion": "强烈建议在字幕/文案显眼处加上 '100% Nicotine-Free / Zero Tobacco'",
        })

    return findings


def print_report(label: str, findings: list[dict]) -> bool:
    if not findings:
        print(f"✅ [{label}] 合规自检通过，未发现高危词。")
        return True
    print(f"\n⚠️  [{label}] 发现 {len(findings)} 处合规风险/提醒：")
    for idx, f in enumerate(findings, 1):
        print(f"  {idx}. {f['level']} [{f['category']}] 命中: \"{f['matched']}\"")
        print(f"     原因: {f['reason']}")
        print(f"     建议: {f['suggestion']}")
    return False


def scan_file(file_path: Path) -> int:
    if not file_path.exists():
        print(f"❌ 文件不存在: {file_path}")
        return 1

    has_risk = False
    if file_path.suffix.lower() == ".csv":
        with file_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row_idx, row in enumerate(reader, start=2):
                combined = " ".join(str(v) for v in row.values() if v)
                findings = check_text(combined)
                if not print_report(f"CSV 第 {row_idx} 行", findings):
                    has_risk = True
    else:
        content = file_path.read_text(encoding="utf-8")
        # 按空行分段检测，方便定位
        blocks = [b.strip() for b in re.split(r"\n\s*\n", content) if b.strip()]
        if len(blocks) <= 1:
            if not print_report(file_path.name, check_text(content)):
                has_risk = True
        else:
            for idx, block in enumerate(blocks, 1):
                first_line = block.splitlines()[0][:40]
                if not print_report(f"段落 {idx} ({first_line}...)", check_text(block)):
                    has_risk = True

    print("\n" + "=" * 50)
    if has_risk:
        print("❌ 自检结束：存在违规词风险，请修改后再交付剪辑/发布！")
        return 2
    print("🎉 自检结束：全部内容均未触发违禁词库！")
    return 0


def main():
    parser = argparse.ArgumentParser(description="TASTAKE 美区 TikTok Shop 保健品脚本合规检查工具")
    parser.add_argument("input", nargs="?", help="待检测的脚本文件路径（支持 .txt / .md / .csv）")
    parser.add_argument("--text", "-t", help="直接传入一段英文文本进行快速检测")
    args = parser.parse_args()

    if args.text:
        ok = print_report("命令行文本", check_text(args.text))
        sys.exit(0 if ok else 2)

    if args.input:
        sys.exit(scan_file(Path(args.input)))

    # 无参数时进入交互模式，方便社媒编辑直接粘贴检测
    print("=" * 55)
    print("TASTAKE 美区保健品脚本合规检查器（输入空行两次开始检测，输入 q 退出）")
    print("=" * 55)
    while True:
        print("\n请粘贴英文脚本/文案：")
        lines = []
        while True:
            try:
                line = input()
            except EOFError:
                return
            if line.strip().lower() == "q" and not lines:
                return
            if line == "":
                if lines and lines[-1] == "":
                    break
                lines.append("")
            else:
                lines.append(line)
        text = "\n".join(lines).strip()
        if text:
            print_report("粘贴脚本", check_text(text))


if __name__ == "__main__":
    main()
