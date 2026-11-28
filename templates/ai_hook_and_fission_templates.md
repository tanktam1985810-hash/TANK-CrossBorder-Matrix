# TASTAKE 美区保健品 MAGI-2 & Seedance 2.5 钩子模板与裂变公式库

> **核心策略（AI Hook + 实拍主体）**：
> - **0–4.5s（AI 钩子）**：用 **MAGI-2**（主打原生音画同步 + Omni-Reference 多图锁产品）或 **Seedance 2.5**（主打极强物理质感与运镜冲击力）生成**实拍极难实现的视觉奇观 / 情绪暴击开头**，拉满前 3 秒留存率（目标 > 35%）。
> - **4.5–22s（剪辑实拍主体）**：无缝切入剪辑师拍的真实高清桌面/手部 B-roll（`02_Pain / 03_Product / 04_CTA`），建立 100% 真实商品信任感并防 AI 低质限流。

---

## 一、 3×3×3 内容裂变矩阵（1 个爆款母版 → 27 条不撞车视频）

智能体每次接到“裂变”指令时，按以下 3 个维度交叉排列组合：

1. **维度 A：视觉 Hook 类型（选 3 种）**
   * `H1 夸张对比奇观`：把痛点实物化/放大化对比 TASTAKE 精致产品（如巨型油腻鱼油 vs 红宝石磷虾油）
   * `H2 沉浸式 POV 场景`：第一人称痛点瞬间（凌晨 2 点大脑弹幕 / 下午 2 点咖啡杯倒塌）
   * `H3 极致 ASMR 微距质感`：慢动作液态光影、清脆弹盒、软糖回弹
2. **维度 B：目标受众与口吻（选 3 种）**
   * `P1 闺蜜/真实用户安利`（"Okay hear me out, I finally found..."）
   * `P2 暴躁吐槽/反差对比`（"Stop wasting $6 every afternoon on..."）
   * `P3 极简成分/自律科普`（"30+ daily habit that actually stuck..."）
3. **维度 C：实拍后段与物理去重（选 3 组）**
   * 不同顺序的 `02_Pain + 03_Product + 04_CTA` 实拍片段 + 不同 ElevenLabs 音色 + 随机微变速（1.01–1.05）+ 微裁切调色。

---

## 二、 三款产品专属 AI 钩子提示词模板（已全部过美区合规）

> **使用方式**：调用 MAGI-2 时开启 `Omni-Reference` 上传对应产品的白底/实拍高清图（1~3 张）；调用 Seedance 2.5 时使用“图生视频 / 首尾帧控制”传入产品图，确保瓶身 Logo 与包装不变形。

### 1. 南极磷虾油（Antarctic Krill Oil）

* **模板 K1｜巨型鱼油怪兽 vs 红宝石磷虾油（视觉反差型）**
  * **MAGI-2 / Seedance Prompt**：
    `Vertical 9:16 photorealistic TikTok UGC handheld shot in a sunlit modern American kitchen. A comically oversized, cloudy yellow fish oil capsule drops heavily onto a marble counter with a dull thud; a hand pushes it away in disgust, then smoothly reveals two tiny, glowing ruby-red translucent krill oil softgels next to the referenced TASTAKE bottle. Crisp macro glass light reflection, natural warm morning lighting, cinematic shallow depth of field. Native sound: heavy thud, crisp chime, friendly American female voice saying "Why are we still swallowing giant fishy horse pills?"`
  * **适配大字报**：`Stop forcing yourself to swallow horse pills 🛑`

* **模板 K2｜红宝石微距慢动作倾泻（高级质感 ASMR 型）**
  * **MAGI-2 / Seedance Prompt**：
    `Vertical 9:16 ultra-macro slow-motion commercial UGC style. Glowing ruby-red Antarctic krill oil softgels pour smoothly from the referenced TASTAKE bottle into a clear glass dish, catching warm golden sunlight like tiny gemstones, with a crystal glass of ice water in the soft-focus background. Hyper-realistic textures, clean American kitchen aesthetic. Native sound: crisp satisfying rattling ASMR of capsules pouring, calm voiceover saying "Zero fishy burps—just clean daily Omega-3."`
  * **适配大字报**：`Zero fishy burps—finally an Omega-3 I actually take ✨`

* **模板 K3｜30+ 极简晨间台面扫空（自律种草型）**
  * **MAGI-2 / Seedance Prompt**：
    `Vertical 9:16 POV iPhone shot of a cluttered bathroom counter packed with dusty giant supplement bottles. A hand sweeps the clutter aside in one smooth motion, leaving only the referenced TASTAKE Antarctic Krill Oil bottle gleaming in natural morning window light. Authentic creator filming vibe, slight handheld motion. Native sound: sweeping clutter sound, crisp tap on bottle.`
  * **适配大字报**：`My only non-negotiable 30+ morning habit ☀️`

---

### 2. 专注 Pouch（Focus Pouch）⚠️ 强防烟草误判版

> **AI 生成红线**：Prompt 中**绝不写** `tobacco / Zyn / snus / cigarette / smoke`，并且**不要让 AI 生成人物往嘴里塞白色小袋的特写**（容易畸变且触发烟草机审），重点让 AI 生成**“告别 $6 高糖咖啡 / 清爽办公开盒 ASMR / 下午犯困瞬间清醒”**的强视觉冲击镜头！

* **模板 F1｜横扫 $6 冰美式空杯墙（算账对比型）**
  * **MAGI-2 / Seedance Prompt**：
    `Vertical 9:16 authentic American desk setup POV shot. Five half-empty $6 iced coffee cups and sugary energy drink cans clutter a wooden desk next to a laptop showing spreadsheets. A hand cleanly sweeps the messy cups aside and snaps the referenced sleek TASTAKE Focus Pouch tin onto the desk with crisp precision, clearly showing "Nicotine-Free Focus" on the lid. Bright modern office daylight. Native sound: clattering empty cups swept away, sharp metallic snap of the tin opening, energetic American voice saying "Still spending $6 every afternoon just to crash at 4pm?"`
  * **适配大字报**：`100% Nicotine-Free Focus Swap ⚡️ (No $6 Coffee)`

* **模板 F2｜下午 2:30 桌面冷冽清醒视觉隐喻（POV 痛点型）**
  * **MAGI-2 / Seedance Prompt**：
    `Vertical 9:16 cinematic UGC shot at an American home office desk. Digital desk clock flips to 2:30 PM, blurry drowsy warm light suddenly transitions into razor-sharp, crisp cool daylight the instant a hand flicks open the referenced TASTAKE Nicotine-Free Focus Pouch tin next to a mechanical keyboard. Clean mint-fresh subtle cool mist shimmer in the air, no smoke. Native sound: crisp mechanical click of tin lid, refreshing whoosh, upbeat voice saying "Zero nicotine, zero sugar—just clean pocket focus."`
  * **适配大字报**：`The cleanest desk essential of 2026 (0% Nicotine)`

* **模板 F3｜电竞/深夜学习高频切换开盒（猎奇好物型）**
  * **MAGI-2 / Seedance Prompt**：
    `Vertical 9:16 dynamic handheld close-up in a cozy aesthetic gaming and study desk with subtle ambient LED lighting. A hand slides the referenced TASTAKE Focus Pouch tin smoothly across a dark desk mat and pops the lid open cleanly in one motion. Crisp realistic lighting, genuine TikTok creator look. Native sound: satisfying slide and sharp ASMR click-pop.`
  * **适配大字报**：`Zero crash, zero jitters, 0% nicotine 🔥`

---

### 3. 睡眠软糖（Sleep Gummies）

* **模板 S1｜凌晨 2 点大脑思绪过载 → 瞬间切治愈暖光（痛点暴击型）**
  * **MAGI-2 / Seedance Prompt**：
    `Vertical 9:16 atmospheric bedroom POV shot at night. Soft blue glow from a phone screen showing "2:14 AM" on a cozy nightstand; restless shadows shift across the ceiling, then smoothly dissolve into a warm, golden amber bedside lamp lighting up the referenced TASTAKE Sleep Gummies bottle. Peaceful modern American bedroom aesthetic, realistic handheld texture. Native sound: quiet clock ticking fading into a warm soothing chime, relatable American voice saying "Why does my brain wait until 2am to start overthinking?"`
  * **适配大字报**：`POV: It's 2am and your brain won't quiet down 🧠`

* **模板 S2｜软糖云朵慢动作弹跳微距（Q 弹 ASMR 食欲型）**
  * **MAGI-2 / Seedance Prompt**：
    `Vertical 9:16 hyper-realistic macro slow-motion shot. Two vibrant, sugar-dusted TASTAKE sleep gummies drop gently onto a clean white ceramic dish next to the referenced TASTAKE bottle under warm golden evening lamp light, showing soft bouncy jelly texture. Ultra-crisp detail, cozy bedtime aesthetic. Native sound: soft playful bounce ASMR, warm friendly voice saying "Honestly these taste way too good to be my nighttime routine."`
  * **适配大字报**：`My favorite 10pm wind-down ritual 🌙✨`

* **模板 S3｜告别沉重白药片 + 清晨阳光醒来（次日不昏沉型）**
  * **MAGI-2 / Seedance Prompt**：
    `Vertical 9:16 smooth transition UGC clip. Starts on a dull gray nightstand with chalky white tablets being pushed away, transitions cleanly into warm cozy candlelight with the referenced TASTAKE Sleep Gummies bottle, ending with bright fresh morning sunlight pouring through sheer white bedroom curtains. Authentic lifestyle TikTok aesthetic. Native sound: gentle breeze and calm voice saying "Support restful sleep—with zero morning grogginess."`
  * **适配大字报**：`No more waking up feeling groggy ☀️`
