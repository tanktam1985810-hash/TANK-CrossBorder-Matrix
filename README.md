# TASTAKE 美区 TikTok Shop 带货视频智能体工作流（GitHub + 扣子 coze.cn 双平台版）

专为 **TASTAKE 5 人团队（负责人 + 1 剪辑 + 1 设计 + 1 社媒编辑 + 1 运营）** 与 **10~20 个自然流矩阵号** 打造的工业化带货内容工作流：**一套底层代码，同时支持 GitHub 私有仓库 Agent 调用 + 国内版扣子（`coze.cn` / 飞书群）全员对话使用**。

---

## 一、 核心架构（AI 钩子 + 实拍主体 + 合规防重 + API 发布）

1. **前 4~5 秒 AI 钩子（MAGI-2 原生音画 / Seedance 2.5）**：利用视觉奇观与产品多图锁定拉满前 3 秒完播；
2. **中后段实拍主体（剪辑实拍 B-roll 库）**：无缝切入真实瓶身、颗粒、软糖质感，建立美区保健品真实信任感；
3. **美区合规防火墙（FDA / FTC / TikTok Shop）**：强制拦截疾病宣称与 Focus Pouch 烟草误判词；
4. **3×3×3 防撞车裂变**：自动记录 `logs/used_combos.csv`，支持一键生成 **剪映专业版草稿** 或 **FFmpeg 竖屏成片**；
5. **可插拔外部 API（`.env`）**：预置 MAGI-2 / Seedance 2.5 / 发布软件 API 适配器，**未填真实 Key 时自动以 Mock 模拟模式全链路跑通**。

---

## 二、 目录结构

| 文件 / 目录 | 适用角色 | 核心用途 |
| :--- | :--- | :--- |
| `SKILL.md` | 大模型 / Agent | 让支持 Skill/Agent 的大模型拉取仓库后自动掌握全部工作流与合规规则 |
| `01_TASTAKE_合规词库与审片清单.md` | 社媒编辑 / 运营 | 美区保健品违禁词红线、Focus Pouch 防烟草误判规范、发布前 60 秒自检表 |
| `02_TASTAKE_首周15套爆款模板与60镜拍摄清单.md` | 全员 | 首周 15 套高转化英文模板（视频 + 图文轮播 + POV）+ 60 镜无脸 B-roll 清单 |
| `templates/ai_hook_and_fission_templates.md` | 社媒编辑 / 剪辑 | MAGI-2 & Seedance 2.5 专属前 4 秒 AI 钩子提示词与 3×3×3 裂变矩阵 |
| `coze_pack/` | 负责人 / 全员 | **国内版扣子（`coze.cn`）一键搭建包**：人设 Prompt、保姆级教程、OpenAPI 插件 JSON |
| `server/app.py` & `server/providers.py` | 后端服务 | FastAPI 智能体接口后端（含 MAGI-2 / Seedance / 发布软件可插拔适配器） |
| `scripts/compliance_checker.py` & `batch_mix.py` | 本地工具 | 独立运行的合规自检脚本与 4 段式模块化批量混剪脚本 |
| `1_点我检测英文脚本合规.bat` | 社媒编辑 | 双击即用的英文脚本合规检查器 |
| `2_点我批量生成剪映草稿或成片.bat` | 剪辑 | 双击即用的剪映草稿 / FFmpeg 批量混剪交互菜单 |
| `3_点我启动智能体后端服务.bat` | 负责人 | 双击启动 FastAPI 后端（`http://localhost:8000/docs`），供扣子插件调用 |

---

## 三、 快速上手路径

- **想马上推到 GitHub 私有仓库 & 上架国内版扣子（`coze.cn`）**：直接按 **[coze_pack/02_扣子一键搭建保姆级教程.md](coze_pack/02_扣子一键搭建保姆级教程.md)** 照做（全程约 5~10 分钟）。
- **剪辑/社媒编辑日常本地出片**：直接双击 `1_点我检测英文脚本合规.bat` 与 `2_点我批量生成剪映草稿或成片.bat`。
- **拿到真实 MAGI-2 / Seedance 2.5 / 发布软件 API 后**：复制 `.env.example` 为 `.env` 填入对应 URL 和 Key，重启 `3_点我启动智能体后端服务.bat` 即可无缝切换真实模式。
