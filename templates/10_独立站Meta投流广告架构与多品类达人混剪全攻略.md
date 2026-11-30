# 独立站 Meta（FB/IG）投流广告架构 × 多品类（保健品/健康智能/数码）× 达人授权混剪全攻略（2025–2026）

> 本手册整合 2025–2026 最新 Meta **Andromeda 算法**投流实操架构、**30~60 秒直效长广告脚本公式**、**达人授权白名单混剪（Creator Whitelisting Mashup）SOP**，以及**保健品 + 健康智能产品 + 数码产品**三大品类的独立站合规防封指南。

---

## 一、 2025–2026 独立站 Meta 投流账户结构（Andromeda 时代极简双轨法）

过去“拆几十个兴趣词/相似受众（Lookalike）广告组”的老打法在 2025–2026 年已经彻底失效。Meta 升级 **Andromeda** 检索排序引擎后，核心铁律只有一句话：**账户结构极简化，用「高密度差异化创意」本身去替你精准找人！**

### 标准双轨账户架构（The 2-Lane Model）

```text
[ 独立站 Meta Ads 广告账户 ]
 │
 ├── 轨道 1：创意测款池（Testing Campaign —— ABO 广告组预算控制）
 │    ├── Ad Set 1（概念 A：30s 达人痛点混剪 × 3个不同前3秒钩子） → 固定日预算 $50~$80
 │    ├── Ad Set 2（概念 B：45s AI开头+实拍成分/功能深度拆解）     → 固定日预算 $50~$80
 │    └── Ad Set 3（概念 C：图文对比/评价合集静图或 4:5 视频）       → 固定日预算 $50~$80
 │
 └── 轨道 2：爆款放量池（Scaling Engine —— Advantage+ Sales / CBO 广泛受众）
      ├── Ad Set 1（Broad 广泛受众 / Advantage+ Audience，只放从轨道1跑出来的冠军素材）
      └── Ad Set 2（可选：极小预算老客复购/排除已购人群控制，防止预算全烧在老客身上）
```

### 4 条关键操盘铁律
1. **为什么测款一定要用 ABO（广告组单独定预算）？**
   如果把新素材直接丢进已有老爆款的 CBO 系列里，Meta 会把 85% 以上预算全砸给老爆款，新素材根本拿不到展示就“饿死”。ABO 强制给每个新创意方向公平花钱测试。
2. **什么时候“毕业”进放量池？**
   单组至少花到 **2.5× ~ 3× 目标 CPA**（或跑满 3~5 天看真实下单/加购率），达到目标 ROAS 后，**原封不动保留 Post ID（点赞评论沉淀）** 复制进轨道 2 的 Advantage+ Sales / CBO 放量池！
3. **创意补给速度决定天花板**：
   Andromeda 算法极其看重**创意多样性（Creative Diversity）**——不能只换背景色，要每周稳定喂入 **5~15 条真正不同视角/不同人设/不同开头的素材**（这正是我们「多场景 + AI/达人钩子 + 零重叠混剪」工具的最大威力）。
4. **切忌频繁大改预算**：每次加预算控制在 **15%~20% / 2~3 天**，并用全站 **MER（总营收 ÷ 总广告费）** 和 **NCAC（新客获取成本）** 考核，避免被 Meta 后台归因延迟误导。

---

## 二、 独立站 Meta 30~60 秒长广告结构 vs TikTok 15 秒短视频对比

| 维度 | TikTok Shop 自然流/挂车（`--format tiktok_15s`） | 独立站 Meta 付费投流（`--format meta_long`） |
| :--- | :--- | :--- |
| **黄金时长** | **14~16 秒**（极速完播触发推流） | **30~60 秒**（冷流量需要完整说服 + 消除疑虑再跳转下单） |
| **推荐画幅** | 9:16（`1080×1920`） | **9:16**（Reels/Stories）+ **4:5**（`1080×1350`，FB/IG 信息流占屏最大！） |
| **结尾引导** | 只能引导站内小黄车（`Tap the orange cart`） | 引导跳转独立站落地页（`Tap Shop Now / Grab the bundle with 30-day guarantee`） |
| **核心结构** | 4 段式：钩子 → 痛点 → 实拍证明 → 小黄车 | **6 段直效（DR）结构**：钩子 → 痛点共鸣 → 核心机理/实测演示 → 社会证明/口碑 → Offer 优惠与保障 → 落地页 CTA |

### Meta 30~60 秒高转化长广告 6 段黄金节拍（对应 `--format meta_long`）
1. **0:00–0:04 | 钩子堆叠（Hook Stack，`01_Creator_Hook` / `01_AI_Hook`）**：
   - 同一个 35 秒中后段主体，**只换前 3~4 秒的 3~4 个不同开头**（痛点吐槽 / 反常识结论 / 惊艳实测结果前置），低成本裂变出 4 条测试广告！
2. **0:04–0:12 | 痛点共鸣（Agitation，`02_Pain`）**：
   - 必须用**第一人称故事**（*"I hated carrying 3 cables / swallowing horse pills..."*），**绝不用第二人称指责用户**！每 2~2.5 秒切换一次画面防下滑。
3. **0:12–0:28 | 核心演示与机理（Mechanism & Demo，`03_Product`）**：
   - 展示产品为什么比市面旧方案更好（保健品秀 `2+1` 颗粒/双舱结构；健康智能秀佩戴舒适与 App 数据界面；数码秀一秒磁吸/快充实测速度）。
4. **0:28–0:38 | 社会证明与打消顾虑（Social Proof，`05_Proof`）**：
   - 快速拼接 **2~3 位不同达人的 2 秒好评片段** + 五星评价截图 + cGMP/质检实拍，瞬间击碎冷流量防备心。
5. **0:38–0:46 | Offer 堆叠与风险逆转（Offer & Risk Reversal，`06_Offer`）**：
   - 独立站转化核心！亮出「买 2 送 1 / 组合套装立省 / 30 天无理由退款保障 / 满额包邮」。
6. **0:46–0:52 | 轻量促单（Low-Pressure CTA，`04_CTA`）**：
   - 温和不强硬：*"Tap Shop Now below to claim the bundle before this batch sells out."*

---

## 三、 达人授权真人 + 混剪 SOP（Creator Whitelisting + Mashup）

用达人素材做 Meta 独立站投流（特别是 **Partnership Ads 白名单投放**，直接用达人账号名义跑广告）通常是品牌官方号 CPA 最低、ROAS 最高的打法！

### 1. 跟达人谈合作时，必须额外要这 3 项权益
- **原始无字幕竖屏素材（Raw 9:16 footage）** + **3 个不同版本的前 3 秒开头**（用于混剪测试）；
- **付费投流二次剪辑授权（Paid Usage & Editing Rights，至少 6~12 个月）**；
- **Meta Partnership Ads 白名单授权码 / Spark Ads 授权码**。

### 2. 在我们系统里的 3 步安全落地法
1. 把达人交来的高清开头/口播片段放进 `assets/<产品代码>/01_Creator_Hook/`；
2. 在 [logs/creator_rights.csv](file:///C:/Users/tanke/Downloads/TASTAKE_TK_Workflow/logs/creator_rights.csv) 里登记**文件名、达人账号、授权渠道（`tiktok_shop+meta_dtc`）和到期日期**——系统每次混剪都会自动校验，**授权一到期自动红牌拦截，彻底规避美区肖像权律师函风险**！
3. 运行命令一键生成「达人真人开头（原声） + 实拍产品深拆 + Meta 4:5 / 9:16 长广告」：
   ```bash
   python scripts/batch_mix.py --product krill_oil --format meta_long --aspect 4:5 --hook-source creator --keep-hook-audio --engine ffmpeg --count 3
   ```

---

## 四、 多品类（保健品 + 健康智能 + 数码）Meta & TikTok 避坑铁律

系统已通过 [products_config.json](file:///C:/Users/tanke/Downloads/TASTAKE_TK_Workflow/products_config.json) 彻底解除“仅限 3 款保健品”的限制，新增任何产品只需往 JSON 里加 5 行配置即可：

| 品类 (`category`) | 适用产品举例 | Meta 投流专属生死红线 | 最佳高转化视觉角度 |
| :--- | :--- | :--- | :--- |
| **保健品 (`supplements`)** | 南极磷虾油、Focus Pouch、双舱睡眠软糖 | 1) 强制定向 **18+**；2) 严禁第二人称健康指责（`Are you struggling with joint pain?`）；3) 落地页 URL 和 Pixel 事件名清理疾病词，**避免被 Meta 归入 Health & Wellness 数据受限类目导致无法优化 Purchase 转化！** | 实物大小对比、成分表验货、早晚双舱/2+1 创新形态、达人 30 天真实体验混剪 |
| **健康智能 (`health_tech`)** | 智能健康戒指、助眠仪、颈椎按摩/理疗仪、体态监测硬件 | 1) **严禁宣称医疗器械/诊断疾病/FDA Cleared（无证时）**，统一表述为 `General wellness & daily lifestyle tracking`；2) 同样注意落地页规避医疗诊断词防像素限流；3) 定向 18+ | 佩戴无感特写 + App 实时数据可视化 + 职场/运动/睡前真实场景对比 + 续航实测 |
| **数码产品 (`digital_tech`)** | 磁吸充电宝、蓝牙耳机、桌面效率外设、差旅三合一充 | 1) **最容易在 Meta 放量的黄金类目**（无 Health & Wellness 像素限流！）；2) 严禁碰瓷大牌商标（Apple/AirPods/Sony 仿品词）；3) 严禁虚标参数 | **前 3 秒强视觉演示**（一贴即充、一秒折叠、桌面理线前后对比、暴力/便携实测） |
