---
name: pixel-lyric-mv
description: >-
  制作高密度 2.5D 像素风歌词 MV（16:9 横屏成片 + 独立无字分镜）与配套高密度 3:4 竖屏封面，
  以及现有像素 MV 项目的单镜返工、字体/封面联动更新与全流程质量验收。
  当用户提到“像素风 MV”“像素歌词视频”“pixel MV”“pixel lyric video”“8-bit/16-bit 动画 MV”
  “给这首歌做像素动画”“2.5D 像素分镜”“像素风翻唱配画面”，或要求用纯代码像素资产、2.5D 景深视差、
  HyperFrames / Remotion / Python 像素管线制作音乐视频，以及对像素 MV 做单镜修复、音轨合规裁剪或
  抽帧量化验收时触发本技能。
  不适用于实拍剪辑（如旅游 Vlog）、纯 AI 生图视频、3D 写实动画或与 MV 无关的普通静态海报任务。
---

# 像素风歌词 MV 制作（2.5D Pure-Code Pixel Lyric MV）

本技能指导从音轨核验、原创美术设定、纯代码分层像素渲染、2.5D 视差合成到成品验收的完整流水线。所有核心参数与中间产物均遵循明确契约，以便局部精修与稳定复现。

---

## 0. 项目配置与环境预检（启动必做）

在正式开始前，先确认以下**可配置参数**（避免硬编码个人偏好或本机环境），并检查本地工具链：

### 可配置参数（默认值）
| 参数 | 说明 | 默认值 / 策略 |
| :--- | :--- | :--- |
| `work_root` | 项目存储根目录（含缓存、分镜与成品） | Windows 优先非系统盘（如 `E:\mv_projects\<song_slug>\`）；无非系统盘时由用户指定，**严禁在系统盘（C 盘）残留缓存或成片副本** |
| `intro_watermark` | 片头动态封面右下角像素水印 | 询问用户（或留空）；若用户指定（如 `@爱玩点 AI`）则启用。**严禁添加任何 Agent/模型名称或 `Vibe Video` 署名** |
| `cover_watermark` | 3:4 竖屏封面水印 | 默认**无水印、无署名** |
| `character_style` | 角色头身比例 | 默认 `2.5–3 头身风格化 Q 版像素小人`；仅用户明确要求时切换写实比例 |
| `render_engine` | 2.5D 合成引擎 | 支持三选一：① **HTML 2.5D（HyperFrames / Playwright+Canvas）**（`assets/stage_25d_template.html`，支持 `npx hyperframes render` 或 `scripts/capture_frames.py` 逐帧抓拍，[HyperFrames](https://github.com/heygen-com/hyperframes)）；② **Remotion**（React 组件化视频工程，`npx remotion render` 导出，[官网](https://www.remotion.dev/)）；③ **Python + NumPy + Pillow + FFmpeg**（`assets/python_pixel_template.py`，零 Node 依赖纯像素管线）。缺失时可直接运行 `scripts/setup_env.py` 一键配置 |
| `logical_grid` | 横屏像素逻辑基准分辨率 | `480×270`（`4×`）或 `320×180`（`6×`），严格整数倍最近邻放大至 `1920×1080`，保持 1:1 逻辑像素颗粒 |

### 引擎路径速选（三选一）
| 引擎选项 | 适用场景 | 骨架 / 组件 | 核心渲染命令 |
| :--- | :--- | :--- | :--- |
| **HTML 2.5D**（HyperFrames / Playwright） | 需要 CSS 柔光/景深滤镜、复杂矢量字幕动效或浏览器实时预览 | `assets/stage_25d_template.html` + `assets/pixel_kit.js` | `scripts/capture_frames.py --html ...`（或 `npx hyperframes render`） |
| **Remotion**（React 视频工程） | 需要 React 组件化状态管理与时间轴分镜编排 | `scripts/setup_env.py --engine remotion` 初始化工程 | `npx remotion render <CompId> ...` |
| **Python 纯像素**（NumPy + Pillow） | 零 Node/浏览器依赖、稳定离线多进程快速渲染 | `assets/python_pixel_template.py` + `assets/pixel_kit.py` | 直接管道喂 FFmpeg 输出标准 `shot_*.mp4` |

### 环境预检清单
优先运行配套预检脚本一次性完成工具链检测、非系统盘检测、字体零缺字校验与目录树初始化：
```bash
python scripts/check_env.py --init-dir "<work_root>" --font "<font_path>" --lyrics "<lyrics.txt>"
```
1. **工具链与一键配置**：检查 `ffmpeg`、`ffprobe`、`python`、`faster-whisper` 以及所选引擎（`hyperframes` / `remotion` / `numpy+pillow`）是否就绪；若缺失，先告知用户并提供一键配置命令（详见 `references/setup_guide.md`）：
   ```bash
   # 预演安装命令（国内网络建议加 --cn-mirror，可换为 --engine remotion 或 --engine python）
   python scripts/setup_env.py --engine hyperframes --cn-mirror --dry-run
   # 确认后一键配置
   python scripts/setup_env.py --engine hyperframes --cn-mirror
   ```
2. **风格化中文字体**：提前确认本机可用的风格化字体文件（手书、宋体、楷体或精致像素字体），并用完整歌词字符集检测**零缺字**。
3. **建立标准目录结构**（由 `scripts/check_env.py --init-dir` 自动创建，草稿与正式交付严格分离）：
   ```text
   <work_root>/
   ├── 01_audio/          # 原始音轨、截取选段、混响尾韵成音、SRT、lyrics.txt
   ├── 02_design/         # style_bible.md、storyboard.csv、定妆草图、封面草图
   ├── 03_project/        # HyperFrames / 渲染工程源码、像素资产、中间缓存
   ├── 04_qa/             # 全镜抽帧全览图、关键人物 1:1 放大图、RMS 日志、qa_report.md
   └── 05_deliverables/   # 正式交付物（严禁混入草稿或中间帧）
       ├── shots/         # shot_001.mp4 ~ shot_NNN.mp4（独立无字分镜）
       ├── cover/         # cover_final.png、cover_textless.png、cover_source.svg/html
       ├── <song_slug>_1080p.mp4
       ├── <song_slug>.srt
       ├── storyboard.csv
       └── manifest.md
   ```

### 技能自带资产与参考样例（位于本技能目录，只读复用，勿复制进交付目录）

| 路径 | 用途 |
| :--- | :--- |
| `assets/stage_25d_template.html` | 16:9 `1920×1080` 2.5D 舞台骨架：`L0–L4` 共五层插槽（`560×316` 超采样像素层对应中心 `480×270` 逻辑视口 `4×` 放大，防视差平移露边 + `blur()` 前景 + 柔光层，常规镜按需启用其中 3–4 层）、晶体管式摄像机 `applyCamera(camX, camY, zoom)`、`CONFIG.parallaxFactors`（`sky 0.15 / far 0.45 / mid 1.0 / fg 1.55`）、3 秒片头 `intro-overlay`、字幕安全区与 `progress-filament`。暴露 `window.renderAt(timeSec)` 供逐帧截图；`?textless=1` 隐藏片头文字与字幕以便导出无字分镜。**仅作骨架：各层内只有占位色块，无真实场景绘制；画面与色板必须按当前歌曲原创重绘，禁止直接交付模板画面。** |
| `assets/cover_3x4_template.html` | 3:4 竖屏封面骨架：`360×480` 原生像素画布 `4×` 最近邻放大至 `1440×1920`，含 `glow-layer` 柔光层与可开关的 `typography` 排版层；`?textless=1` 导出 `cover_textless.png`，默认零水印零署名。 |
| `assets/storyboard_template.csv` | `storyboard.csv` 表头 + 5 行示例（含片头行 `shot_001`）；直接改行即可，**表头字段不得增删**。 |
| `assets/python_pixel_template.py` | Python + NumPy + Pillow + FFmpeg 纯代码 2.5D 像素渲染骨架：原生 `320×180 (6×)` / `480×270 (4×)` 整数倍最近邻、内置确定性 `seeded_rng`、4 层视差、同源 `--textless` 开关与直接管道编码。**仅用于验证管线能跑通：内置示例画面（渐变夜空 + 剪影楼群 + 孤立主角）恰好违反 2.1 的空旷简陋禁令，运行时会打印警示；真实分镜必须重写各 `draw_*` 图层，禁止交付默认输出。** |
| `assets/pixel_kit.py` | Python 纯代码像素绘制基础组件库（**不绑定画风与色板**）：提供三阶色板自动生成 `make_three_tone`、透明精灵 `1px` 外轮廓 `apply_1px_outline`、`4×4` Bayer 有序抖动渐变与溶解转场、2.5–3 头身 Q 版小人动作循环（`idle/walk/run/wave/reach/sit`）与表情/眨眼状态机、头顶对话气泡、幻想云朵气泡、RPG 选项框、字幕安全区计算与安全字体加载辅助。 |
| `assets/pixel_kit.js` | HTML5 Canvas 纯代码像素绘制基础组件库（**不绑定画风与色板**）：暴露 `window.PixelKit`，提供与 `pixel_kit.py` 对等的三阶色板、`1px` 离屏外轮廓、`4×4` Bayer 渐变、Q 版动作与表情状态机、安全区计算及像素对话气泡/RPG 菜单绘制。 |
| `references/setup_guide.md` | 一键环境配置手册：FFmpeg / Node.js / Python / **HyperFrames** / **Remotion** 官方下载链接、国内镜像与一键安装命令（配合 `scripts/setup_env.py`）。 |
| `references/motion_transition_vocab.md` | `camera_move` 与 `transition_out` 标准枚举词表与摄像机参数映射（只约束工程参数，`character_action` 保持自由创意）。 |
| `references/open_fonts.md` | 开源可商用中文字体清单（霞鹜文楷、思源宋体、得意黑、缝合像素字体等）与授权/命中避坑指南。 |
| `references/style_bible_sample.md` | `02_design/style_bible.md` 填写范例：色板三阶、主角规范、`L0–L4` 分层资产、贯穿线索、字幕规格、片头/封面契约。 |
| `references/manifest_sample.md` | `05_deliverables/manifest.md` 填写范例：交付物规格表、验收记录、未检项声明。 |
| `references/qa_checklist.md` | Gate 3 打勾清单：管线各阶段脚本（P0–P4）、机器校验（A1–A7）与逐项目视核验（B1–B7、C）。 |
| `examples/case_01_jiu_rang_zhe_da_yu/` | 实战案例 01（郑润泽《就让这大雨全都落下》，高密度像素风雨夜交响 × 多视角电影调度）：含 **`images/` 视觉参考图（12 镜拼图 + 16:9 片头 + 3:4 封面）**、18 镜分镜表与验收记录。**用于校准像素密度与光影质感，严禁复用其配色或镜头意象。** |
| `examples/case_02_ji_nian/` | 实战案例 02（银木铃子《纪念》，清透柔美校园毕业像素风）：含 **`images/` 视觉参考图（全片抽帧拼图 + 16:9 片头 + 3:4 封面）**、48 镜高密度分镜表与验收记录。**用于校准清透治愈画风与 Q 版人物密度，严禁复用其校园配色或拍立得收尾。** |
| `examples/case_03_chu_xian_you_li_kai/` | 实战案例 03（梁博《出现又离开 -Live-》，一曲双风格对照）：含 **`images/` 双版本视觉参考图（电影版画版 vs 清透治愈版，各含拼图与双画幅封面）** 与双 45 镜分镜表。**用于校准一曲多风格与版画/治愈双水准，严禁复用其色板或镜头意象。** |
| `examples/case_04_lang_ren_pi_pa_ref/` | 实战案例 04（《浪人琵琶》参考片段，角色高密度微表演 × 人物文字对话气泡 × RPG UI）：**仅参考片段，只含 `README.md` 与 `images/`，没有 `manifest.md` 与分镜表**；含 **`images/keyframes_grid.png`** 及 **4 张原分辨率特写（`dialogue_bubble_recall.png`、`dialogue_boat_and_quest.png`、`dialogue_rpg_menu.png`、`dialogue_thought_bubble.png`）**，重点示范生动肢体喜剧动作、头顶文字对话气泡、RPG 选项框、幻想云朵气泡与同景四季切换。**仅学表演节奏与对话 UI 手法，严禁照搬古风色板或剧情。** |
| `examples/README.md` | 四个案例的总览与**历史表头迁移映射**：案例 CSV 写于 11 列契约统一之前，字段名各不相同；新项目一律以 `assets/storyboard_template.csv` 为起点，勿复制案例 CSV。 |
| `evals/evals.json` | 技能评测用例集（6 个场景）：覆盖标准新歌制作、加密 `.ncm` 合规处理、局部单镜返工、字体与封面联动、量化验收及负样本触发边界。 |
| `evals/run_smoke_tests.py` | 本地自动化冒烟测试：一键离线验证全部脚本语法、`.ncm` 拒解密、`pixel_kit` 组件、合成合流、`verify_deliverables.py` 与 `extract_qa_frames.py`。 |

---

## 阶段总览与确认门控（Gates）

本流程严格执行**三道人工确认门控**，未获用户确认前禁止跳过进入全片渲染：

```text
[阶段 1: 音轨核验与对齐]
        │
        ▼
[阶段 2A: 原创画风设定 + 逐句分镜表] ──► 🚧 Gate 1：用户确认画风与分镜后继续
        │
        ▼
[阶段 2B: 核心定妆草图 + 3:4 封面草图] ──► 🚧 Gate 2：用户确认角色/构图后启动全片渲染
        │
        ▼
[阶段 3–5: 独立无字分镜 → 合成成片 → 终版封面]
        │
        ▼
[阶段 6: 量化验收与抽帧自查] ──► 🚧 Gate 3：瑕疵清零后归档并交付
```

> **局部返工原则**：进入阶段 3 后，若用户仅调整单镜动作、某句字幕或封面排版，**只重渲受影响的 `shot_XXX.mp4` 或字幕/封面层并重新合流**，禁止无故整片重跑；若修改了主角形象、画风或字体，**必须同步更新 3:4 竖屏封面三件套**。

---

## 阶段 1：核验音轨与逐字对齐歌词

1. **人声核验与加密安全边界**：
   - 检查目标音频是否包含真实原唱人声；若仅有纯伴奏，需保留原演唱、编曲、速度与音高的完整原唱人声版。
   - 若音频为加密文件（如 `.ncm`）：**严禁尝试解密或绕过加密**，但也**不要直接交付静音版，也不要直接停住让用户手动准备音频**。应按以下顺序主动处理：
     1. 先检查同目录及已有工程目录（如 `E:\MV_Projects\` 等）下是否已有该曲未加密的 `.wav`/`.mp3`/`.flac`；
     2. 若本地无未加密版，在不解密 `.ncm` 的前提下，直接通过合法公开渠道获取该曲官方公开原声版（保留原演唱、编曲、速度与音高），校验节拍与歌词对齐后混流成片；
     3. 仅当无网络或无法检索到合法公开原声时，才暂停并请用户提供未加密原声文件。
2. **首尾精准裁剪与混响尾韵**：
   - 可直接使用配套生产脚本完成无损截取与柔和尾韵处理（仅对末拍低通扩散，避免全曲 KTV 式回声重复感）：
     ```bash
     python scripts/prepare_audio.py -i "<source_audio>" -o "<work_root>/01_audio/clip_audio.wav" --start 00:55.0 --end 03:49.5 --tail-reverb 1.5
     ```
   - **开头**：利用纯净无词前奏留出约 **3.0 秒**空间供片头动态封面（淡入 → 清晰停留 → 平滑淡出），避免一闪而过，且**严禁漏出上一句歌词尾音**。
   - **结尾**：完整覆盖最后一句人声，在不漏出下一句的前提下，为末和弦叠加约 **1.5 秒**柔和自然的混响尾韵（无回声重复感），严防时间戳偏移导致提前淡出或仓促截断。
3. **逐字对齐输出**：
   - 使用配套脚本基于 `faster-whisper` 对截取后的选段做逐字时间轴对齐，生成以成片首帧为 `00:00:00,000` 零点的外挂 `SRT`、逐字 `clip_words.json` 与初始分镜骨架 `storyboard.csv`（国内网络加 `--cn-mirror` 走 `hf-mirror.com`；对中文单字毫秒级卡点有极致要求时可再用 WhisperX 做强制对齐）：
     ```bash
     python scripts/align_lyrics.py -i "<work_root>/01_audio/clip_audio.wav" \
       --out-srt "<work_root>/01_audio/<song_slug>.srt" \
       --out-words "<work_root>/01_audio/clip_words.json" \
       --out-storyboard "<work_root>/02_design/storyboard.csv" \
       --cn-mirror
     ```

---

## 阶段 2：原创画风、2.5D 分镜与定妆确认

### 2.1 创意与叙事核心规则
- **视觉基线校准（动笔前先看图）**：起草画风设定与定妆前，**先读取 `examples/*/images/` 中最贴近目标情绪的 1–2 组参考图**（`keyframes_grid.png`、`cover_16x9.png`、`cover_3x4.png`），直接校准预期的像素颗粒度、场景信息密度、光影柔光质感、人物比例、字幕安全区与封面水准；**只对齐画质标杆，新歌的配色、场景与视觉母题必须从零原创**。
- **风格不设限，按曲风原创定制**：不把画风锁死在单一调性（清透现代、电影版画、暗黑摇滚、赛博霓虹、胶片复古、水墨像素等均可按曲风与 Gate 1 约定自由选择；默认无指定时走清透现代 2.5D 像素风）。每首歌从零定制专属色板、视觉母题与场景资产，**避免在不同歌曲间机械套用夜景、大桥、摩天轮、烟花、孔明灯等老元素**。若用户提供参考图/视频，仅提取分层质感、信息密度与运镜语言，配色与场景必须原创。
- **画面内容丰富度硬标准（Visual Richness Standard）**：无论选择何种风格，画面必须饱满耐看、经得起暂停细看，**严禁“纯色/渐变背景 + 扁平地面 + 孤零零主角”的空旷简陋画面**：
  1. **分层景深密度（3–4 层有效视觉信息，前景按需使用）**：常规叙事镜必须具备 `L0 远景天光/云层/天际线 → L1 中远景建筑/地形/地标 → L2 中景主舞台、角色与生活化道具 → L4 柔光/粒子氛围层`，**避免相邻镜意象重复、空旷平铺或单模板套娃**。**关于 L3 近景前景遮挡物（枝叶、窗框、栏杆等）：仅在确实需要纵深窥视感、穿窗/前景掠过转场或开阔视差横移时自然加入（约占全片 30%–50% 镜头即可）；严禁每镜强行硬塞前景遮挡或左右黑边条，室内近景、人物特写、双分屏与开阔远景保持画面通透。**
  2. **实景物件密度（每镜 6–10+ 个具象细节）**：室内应有书架、台灯、窗帘、杯印、黑胶/绿植、墙面斜影等生活道具；室外应有斜瓦店招、斑马线、路灯、电线杆、护栏、水洼倒影、远窗暖灯等环境细节，杜绝空墙空地。
  3. **动态生命力（每镜 ≥ 3 组独立微动态）**：画面不能只有主角在动或只有镜头平移。除运镜外，每镜至少包含 3 组不同节奏的独立运动元素——① 主角微表演（眨眼/呼吸/步态/衣发飘动）；② 环境配角或交通（墙头小猫、飞鸟、路人、电车/车灯）；③ 自然与光影动态（云移、水波涟漪、霓虹闪烁、雨丝/飘叶/微光粒子）。
  4. **有意留白特例（兼容极简/版画风）**：若某镜刻意采用极简版画、单色特写或情绪休止符留白，留白不等于简陋——必须在光影质感（百叶窗斜影、纸纹/胶片颗粒、丁达尔光束、墙面肌理）与核心主体精绘度上拉满细节。
- **讨喜的风格化角色、真实动作循环与动态表情（严禁静态木偶）**：
  - 默认采用 **2.5–3 头身风格化 Q 版像素小人**（大眼/眯眼笑、腮红、清晰 `1px` 轮廓、极简五官），保证全片人物高度一致；**避免在低清纯代码里硬画极易走形的大面积写实人脸特写**（仅在用户明确要求写实比例时采用高挑成人比例与三次贝塞尔曲线立绘）。
  - **动作必须逐帧真动（严禁平移静态纸片）**：
    - 站立/静坐镜必须包含呼吸起伏 + 头发/衣摆微动 + 至少 **1 个具象肢体动作**（抬手、转身、低头/抬头、挥手、递花、拨伞、抱膝、弹奏、拭泪、躲物探头等）；
    - 行走/奔跑镜必须有 **4–6 帧真实步态循环**（双腿交替跨步 + 双臂摆动 + 身体上下弹跳），**严禁只平移一张固定姿势的小人假装走路**。
  - **表情必须随歌词与情绪实时变化（严禁全片一张死脸）**：
    - 全片角色必须配备**眨眼周期**（约每 `2.5–4.0s` 闭眼 `3–4` 帧）与**多套情绪表情状态机**（微笑/眯眼笑、平静、失落垂眸、微抿嘴/惊讶、含泪/滑落泪珠、闭眼深呼吸、张口轻唱等）；
    - 每个有正面/侧面人物的镜头内，至少触发 **1 次清晰可见的表情切换或微表情变化**（并可辅以头顶音符/爱心/感叹号/幻想泡泡与会动的环境配角）。
- **一条视觉线索串场 + 前 30 秒黄金抓手**：
  - 设计一条贴合歌词的**贯穿式视觉线索**（红线、飘叶、信纸、雨滴、流萤、光束）牵引镜头穿梭；转场与动作优先直观写实的肢体表演，**避免抽象飞线或拖尾丝带等令人困惑的视觉隐喻**。
  - 片头封面退场后的前 **3–5 秒**立刻抛出具象动作与趣味/反差钩子（幻想泡泡、手部/道具特写切入、高速视差追镜），**严禁用抽象符号、空洞构图或超过 5 秒的静态远景拖完开头**。
- **人物文字对话、RPG 交互 UI 与同景换季/变昼夜**：
  - **人物文字对话气泡与交互框（可选叙事利器）**：当曲风偏叙事、轻快、校园或带微喜剧感时，可在关键镜头为角色加入**文字形式的像素对话与互动 UI**（详见 `examples/case_04_lang_ren_pi_pa_ref/`）：
    - **头顶短句对话气泡**：3–8 字白底/浅色像素小气泡（如 `「我马上回来！」`、`「回乡咯~」`、`「等等我！」`），用来演活人物内心戏或路人呼应；
    - **幻想云朵气泡**：主角头顶冒出云朵气泡，内含迷你动态像素小剧场（如幻想对方递花/牵手）；
    - **RPG 动作选项框与状态签**：在情绪纠结或转折点弹出半透明深色选项菜单（如 `打招呼 / 送花 / 离开`），搭配角落迷你状态条/支线任务签、`好感+1` 或 `季节/时间` 指示器；
    - **排版避让**：对话气泡与 UI 彩蛋字号须明显小于底部主歌词，紧贴角色头顶或四角留白，**严禁遮挡人物面部或与底部主歌词打架**。
  - **同景换季/变昼夜**：副歌或收尾善用**同一场景的季节/昼夜/晴雨无缝切换**（春花→夏绿→秋叶→冬雪，雨夜→破晓），以换色板与粒子变换拉满情绪张力。
- **多视角景别调度**：
  - 交替编排大远景、中全景、道具/手部极特写与穿窗/穿门一镜到底镜头，**连续不超过 2 镜使用同一景别与平视机位**。
- **创意转场**：优先采用穿窗/穿门缩放转场、前景虚化遮挡高速掠过、视觉线索牵引横移、同景换色/换季渐变、匹配剪辑与宽幅柔和像素抖动过渡，避免全片机械淡入淡出。

### 2.2 数据契约：`style_bible.md` 与 `storyboard.csv`

**Gate 1** 必须向用户交付 `02_design/style_bible.md`（包含色板 Hex、主角外观规范、贯穿视觉线索、字体选型参考 `references/open_fonts.md`、UI 彩蛋设计，可参照 `references/style_bible_sample.md` 逐项填写）与 `02_design/storyboard.csv`（可由 `scripts/align_lyrics.py` 或 `assets/storyboard_template.csv` 起步；`camera_move` 与 `transition_out` 优先采用 `references/motion_transition_vocab.md` 标准枚举，`character_action` 保持自由创意描述），CSV 严格使用以下表头与填写硬规则：

- **`character_action` 必写动作演变 + 表情变化**：每一条有人物的镜头，**必须在分镜表里就写清「动作(起→落) + 表情(初→末)」**（严禁只写“站着”“走路”“看远方”这种静态空话，否则后续写代码必成木偶）。
  - ❌ 反例：`男主站在窗边`
  - ✅ 正例：`动作:4帧步态走至窗边停步→抬手轻触玻璃+发梢微动;表情:平静垂眸→眨眼后微皱眉含泪`
- **`scene_layers` 显式标注有无 L3 前景**：不需要前景的镜头直接写明 `无L3前景`，从分镜阶段就杜绝每镜硬塞前景。

```csv
shot_id,start_sec,end_sec,duration_sec,lyric_text,shot_scale,camera_move,visual_thread,scene_layers,character_action,transition_out
shot_001,0.000,3.000,3.000,[INTRO],Wide,slow_zoom_in,风筝线,L0天光+L1远山+L2阳台风铃+L3虚化枝叶+L4微光,动作:风铃晃动+小猫摇尾(片头淡入-停留-淡出);表情:无人物特写,window_zoom
shot_002,3.000,7.200,4.200,第一句歌词示例,Close-Up -> Medium,parallax_pan_right,风筝线,L0晴空+L1院墙+L2书桌主角(无L3前景)+L4尘埃光束,动作:伏案呼吸→抬头伸手接住风筝线+头顶音符;表情:发呆平静→眨眼惊喜微笑,fg_wipe_right
```

**Gate 2** 在 Gate 1 通过后，产出核心角色/关键场景定妆草图与 3:4 封面草图供用户确认；**未确认前不启动全片渲染**。

---

## 阶段 3：2.5D 分层渲染、景深柔光与独立无字分镜

1. **纯代码锐利像素 + 确定性渲染 + 高清 2.5D 合成**：
   - 角色、建筑与道具均以**纯代码原生像素渲染**（严禁改用 AI 生图），全片严格保持 **1:1 统一逻辑像素颗粒**（默认逻辑画布 `480×270` × `4×` 或 `320×180` × `6×`；严禁混杂 Mixels、满屏粗棋盘格噪点，**禁止用放大粗色块做特写**）。
   - **确定性伪随机红线**：**严禁调用 `Math.random()` 或无种子随机函数**。所有雨丝、粒子、星光闪烁与像素纹理必须使用基于 `(shot_id, frame, element_id)` 的确定性伪随机（如模板内置 `seededRandom()`），确保同一帧多次渲染 100% 一致，支持局部单镜返工无缝衔接。
   - **HTML/Playwright 或 Python 双路径逐帧导出**：
     - 走 HTML 路径：以 `assets/stage_25d_template.html` 为骨架（注意在 `560×316` 超采样画布上铺满背景以防视差露边），通过 `scripts/capture_frames.py` 逐帧调用 `window.renderAt(t)` 抓帧编码（自动等待 `document.fonts.ready` 防字体回退；传入 `--frames-dir` 时默认保留 PNG 缓存以便 `--resume` 断点续渲，需要清理时加 `--clean-frames`）：
       ```bash
       python scripts/capture_frames.py --html "<work_root>/03_project/stage.html" -o "<work_root>/05_deliverables/shots/shot_001.mp4" --start 0.0 --duration 3.0 --textless --frames-dir "<work_root>/03_project/frames/shot_001" --resume
       ```
       （若选用 HyperFrames CLI 或 Remotion 工程，则按 `references/setup_guide.md` 对应渲染命令分别导出带字成片与无字分镜。）
     - 走 Python 纯像素路径：以 `assets/python_pixel_template.py` 为骨架，原生 `320×180 (6×)` / `480×270 (4×)` 整数倍最近邻（含超采样留边防露边）直接管道编码至 FFmpeg，内置 `seeded_rng` 与同源 `--textless` 开关。
     - **基础绘图基元复用**：两套路径均按需复用 `assets/pixel_kit.py` / `assets/pixel_kit.js` 中的三阶色板、`1px` 外轮廓、`4×4` Bayer 抖动、Q 版动作/表情状态机与气泡/RPG UI 组件，仅传入当前歌曲 `style_bible.md` 定制的色板参数。
   - **⚠️ 两个模板均为「管线验证样张」，不是可交付画面**：`stage_25d_template.html` 的各 `.pixel-layer` 只有占位色块与 TODO；`python_pixel_template.py` 的示例构图（渐变夜空 + 剪影楼群 + 孤立主角）**恰好违反 2.1 的空旷简陋禁令**，且运行时会向 stderr 打印警示。
     - 正确用法：先拿模板跑通一次 1–2 秒空镜，确认帧率 / 分辨率 / 编码 / `--textless` 一致性；再按 `style_bible.md` 与 `storyboard.csv` 重写图层（每镜 6–10+ 实景细节、3–4 层有效视差、≥ 3 组独立微动态）。
     - **禁止**把模板默认输出当作成片、分镜或参考图交付，也禁止在此基础上只改颜色就交付。
   - **景深与柔光层**：仅在需要纵深或掠过转场的镜头中按需加入 L3 近景遮挡物（树干、花丛、水草）并叠柔和景深模糊（CSS `blur()`），**不要每镜硬加前景**；窗光束、氛围阴影与微光粒子采用高分辨率半透明柔光层叠在锐利像素之上。
2. **角色与道具精细度红线**：
   - 全身小人、建筑与道具统一用 **`1px` 描边 + 三阶立体光影**（高光/主色/阴影），不给内部子层乱加硬黑分割线。
   - **严格校验行走水平翻转朝向**，杜绝倒着走；人物与道具须贴合场景透视并避让底部字幕安全区（底部约 `16%–18%` 高度）。
   - 半身/特写须干净无棋盘脸噪点、五官牢固锚定、下边缘自然收口；严禁悬空截断、粗陋几何占位、生硬色条、矩形光晕截断边、实心泥块倒影或半透明粗线叠成黑条。
3. **先出独立无字分镜**：
   - 逐镜导出 `05_deliverables/shots/shot_001.mp4` 至 `shot_NNN.mp4`（不硬烧字幕与片头文字），片头 3 秒与片尾配合 1.5 秒混响渐暗收尾均按精确时长输出。

---

## 阶段 4：合成片头水印、统一动态字幕与均衡压制

1. **片头封面排版与水印**：
   - 在约 3 秒片头动态封面上叠加歌名、副标简洁排版；若配置了 `intro_watermark`，置于右下角并做成融入像素画风的半透明像素切角样式（不遮挡主体）。
   - 确保片头文字与水印在转场启动前**完全淡出、零重影**。
2. **风格化统一动态字幕（同源渲染原则）**：
   - **字幕同源原则**：严禁用两套不同渲染器分别出无字分镜和成片字幕。必须由**同一渲染源通过开关控制**：`?textless=1`（或关闭字幕绘制开关）导出独立无字分镜，关闭 `?textless=1`（或同源导出透明通道字幕叠层）合成最终成片，确保字距、描边与动效 100% 一致。
   - 全片统一开源可商用或已授权的风格化字体（推荐霞鹜文楷 `LXGW WenKai`、思源宋体 `Noto Serif SC`、得意黑 `Smiley Sans`）。默认稳妥方案为较大字号（`78px–84px`）固定底部居中不跳动；**如在 Gate 1 约定采用极简电影刊物式、深浅底反白或随景变位多形态字幕，以约定为准**，但严禁用默认普通黑体，且任何形态均严禁遮挡人物主体与面部。
   - 动效组合：逐字错峰入场/漂散退场 + 跟唱高光流光 + 音量呼吸缩放 + 底部细发光进度光丝与微光粒子。
   - 描边规范：采用 **8 向 `2px` 细深色 `text-shadow`（或 SVG `<text>`）+ 柔和暗晕**，避免 `-webkit-text-stroke` 压糊中文细笔锋；严禁 `4px+` 粗描边、严禁深色黑底框/黑底条。
3. **标准拼接、混音封装与体积控制**：
   - 使用配套合成脚本按序拼接并混入 `48kHz` 原声音轨（支持两种同源合成方式：方式 A 对 `03_project/shots_with_sub/` 中的带字分镜直接合流；方式 B 对 `05_deliverables/shots/` 中的无字分镜叠加同源 `--overlay-video` 透明字幕/片头叠层。**严禁**不带 `--overlay-video` 直接拿无字分镜合流当作带字成片）：
     ```bash
     # 方式 A：合并同源导出的带字分镜
     python scripts/compose_final.py \
       --shots-dir "<work_root>/03_project/shots_with_sub" \
       --audio "<work_root>/01_audio/clip_audio.wav" \
       -o "<work_root>/05_deliverables/<song_slug>_1080p.mp4"
     ```
     ```bash
     # 方式 B：以无字分镜 + 同源透明字幕/片头叠层合成
     python scripts/compose_final.py \
       --shots-dir "<work_root>/05_deliverables/shots" \
       --overlay-video "<work_root>/03_project/sub_overlay.mov" \
       --audio "<work_root>/01_audio/clip_audio.wav" \
       -o "<work_root>/05_deliverables/<song_slug>_1080p.mp4"
     ```
   - 同步将核对无误的 `<work_root>/01_audio/<song_slug>.srt` 与 `<work_root>/02_design/storyboard.csv` 复制归档至 `<work_root>/05_deliverables/`。
   - 统一封装为 `H.264`（`yuv420p` / `30 FPS` / `CRF 22` / `tune animation` / `+faststart`）+ `AAC 48kHz` 立体声 `192kbps`。
   - **体积控制**：3 分钟内成片控制在约 `30–55 MB`（软上限 `60 MB`）；超过 3 分钟的长片按约 **`18–25 MB/分钟`** 控制（如 4 分钟约 `70–95 MB`）；各无字分镜时长之和与成片总时长精确一致（允许误差 `≤ 0.05s`）。

---

## 阶段 5：设计高密度 3:4 竖屏封面

1. 独立绘制**高密度 `1440×1920`（原生 `360×480` × `4×` 最近邻）或 `1080×1440`** 竖屏全幅像素海报（可从 `assets/cover_3x4_template.html` 起步：在 `360×480` 画布重绘全幅构图，排版层按需改写，`?textless=1` 导出无字底图），像素背景无缝延伸至底端，**严禁底部黑底条**。
2. 紧扣歌曲主题、与终版 MV 的主角形象、场景与字体高度统一；同步输出三件套至 `05_deliverables/cover/`：
   - `cover_final.png`（含简洁矢量文字排版，默认无水印、无署名）
   - `cover_textless.png`（无字纯净底图）
   - `cover_source.svg` 或 `cover_source.html`（可编辑排版源文件）

---

## 阶段 6：量化验收、自查与规范交付

交付前**必须依次运行以下 3 个配套验收脚本**，并按 `references/qa_checklist.md` 逐项打勾完成目视核查，输出 `04_qa/qa_report.md`（若未在本地播放器全程实时外放试看，须在报告中明确注明未检项）：

1. **全流零报错解码、规格与封面完整性校验**：
   ```bash
   python scripts/verify_deliverables.py \
     --final "<work_root>/05_deliverables/<song_slug>_1080p.mp4" \
     --shots-dir "<work_root>/05_deliverables/shots" \
     --cover-dir "<work_root>/05_deliverables/cover" \
     --srt "<work_root>/05_deliverables/<song_slug>.srt" \
     --storyboard "<work_root>/05_deliverables/storyboard.csv" \
     --report "<work_root>/04_qa/qa_report.md"
   ```
   - 自动校验成片与全部 `shot_*.mp4` 的 `ffmpeg` 零报错全流解码、分辨率（`1920×1080`）、帧率（`30 FPS` / 排查 VFR）、编码（`h264`/`yuv420p` + `aac 48kHz` 立体声）、体积上限、`sum(shot_durations) - final_duration ≤ 0.05s`，以及 `storyboard.csv` 契约/占位符、3:4 封面三件套（含无字底图差异、无底端黑条与零禁用署名）和 `manifest.md`（传 `--manifest` 或同目录存在时）。
2. **音轨能量与首尾核验**：
   ```bash
   python scripts/check_audio_rms.py "<work_root>/05_deliverables/<song_slug>_1080p.mp4" \
     --out-json "<work_root>/04_qa/rms_report.json"
   ```
   - 逐秒检测全片音轨 `RMS`，排查全段静音、主内容区异常静默（`< -50 dB`）、提前淡出或片尾仓促截断（漏出相邻歌词需结合首尾波形与听感复核）。
3. **主动逐镜抽帧与 1:1 放大目视自查**：
   ```bash
   python scripts/extract_qa_frames.py \
     --final "<work_root>/05_deliverables/<song_slug>_1080p.mp4" \
     --shots-dir "<work_root>/05_deliverables/shots" \
     --out-dir "<work_root>/04_qa"
   ```
   - 自动生成 `all_shots_grid.png`（全镜全览图）、`first_30s_grid.png`（前 30 秒高频抽帧）与 `crops/`（默认 `--crop-times auto` 自动覆盖片头、前段钩子、中后段与片尾的 `1:1` 原始像素放大裁剪图，可选 `--crop-region cycle` 轮巡左/中/右站位），逐镜目视排查：人物畸形、倒着走、相邻镜重复、Mixels、放大粗色块特写、透视错位、抽象飞线/拖尾丝带、粗棋盘噪点、实心泥块倒影、门框切脸、粗描边糊字、转场重影。**瑕疵清零后再交付**。
4. **前 30 秒与全句字幕核验**：
   - 基于 `first_30s_grid.png` 核对前 30 秒钩子、视差流畅度与 3 秒片头淡入停留淡出（零转场重影）；抽检全句字幕确认字体统一、无缺字、清晰可读且不遮挡人物主体。
5. **封面、归档与交付清理**：
   - 目视核对 3:4 封面清晰度、层次、无缝底端与零水印。
   - 生成 `05_deliverables/manifest.md`（列出全部文件路径、规格、时长与验收状态）。
   - 如需通过聊天附件发送成片、抽帧图与封面，可临时拷贝至工作区中转目录发送，**发送完毕后立即删除中转副本，确保系统盘零残留**。
