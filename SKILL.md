---
name: tastake-tiktok-video-workflow
description: TASTAKE 美区 TikTok Shop 保健品（南极磷虾油 / Focus Pouch / 睡眠软糖）日产 30 条带货短视频与图文裂变工作流。支持合规红线检测、MAGI-2 / Seedance 2.5 前 4 秒 AI 钩子生成、实拍 B-roll 模块化防重混剪（剪映草稿 / FFmpeg）、以及 API 发布队列推送。
---

# TASTAKE TikTok Shop 带货视频智能体工作流技能

当用户要求为 **TASTAKE** 的三款美区保健品（`krill_oil` 南极磷虾油、`focus_pouch` 专注口含袋、`sleep_gummies` 睡眠软糖）生成短视频脚本、AI 钩子提示词、批量混剪视频或推送发布队列时，严格遵循本工作流执行。

## 1. 不可逾越的合规铁律
在输出任何英文脚本、大字报标题、AI 画面提示词之前，必须先阅读 [01_TASTAKE_合规词库与审片清单.md](01_TASTAKE_合规词库与审片清单.md) 并调用合规检查工具：
- 严禁出现疾病治疗/预防词：`cure / treat / prevent / heal / insomnia / ADHD / arthritis / heart disease / lower cholesterol / FDA approved`。
- **Focus Pouch 专属红线**：严禁出现 `Zyn / snus / quit nicotine / smoking / vaping / Adderall`；必须在文案或画面显著位置注明 **`100% Nicotine-Free / Zero Tobacco`**，避免 TikTok 烟草机审误杀。
- 命令行自检：`python scripts/compliance_checker.py -t "<英文文案>"`（或调用 FastAPI 接口 `POST /api/v1/compliance/check`）。

## 2. 爆款模板与 3×3×3 裂变规则
参考 [templates/ai_hook_and_fission_templates.md](templates/ai_hook_and_fission_templates.md) 与 [02_TASTAKE_首周15套爆款模板与60镜拍摄清单.md](02_TASTAKE_首周15套爆款模板与60镜拍摄清单.md)：
- 采用 **“前 4~5 秒 AI 钩子（MAGI-2 原生音画 / Seedance 2.5）+ 中后段剪辑实拍产品 B-roll”** 的混合结构。
- 每次裂变必须同时改变：**开头 Hook 视觉 + 受众口吻 + 实拍片段组合顺序 + 物理微调指纹**，确保同批次与历史 `logs/used_combos.csv` 零撞车。

## 3. 标准工具调用链路
1. **生成裂变方案**：`POST /api/v1/fission/plan`
2. **合规防火墙校验**：`POST /api/v1/compliance/check`
3. **生成 4~5 秒 AI 钩子视频（自动写入 `assets/<product>/01_Hook/`）**：`POST /api/v1/hooks/generate`（支持 `magi2` / `seedance` / `mock`）
4. **模块化批量混剪（生成剪映草稿或 FFmpeg 竖屏 MP4）**：`POST /api/v1/videos/batch-produce` 或本地运行 `python scripts/batch_mix.py --product <sku> --count <N> --engine jianying|ffmpeg`
5. **推送至多账号发布软件待审队列**：`POST /api/v1/publish/queue`（默认进入待审草稿状态，需运营复核错峰发出）
