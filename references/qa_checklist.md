# 验收清单（Gate 3 用）

> 用途：阶段 1 / 3 / 4 / 6 逐项自查的**打勾清单**。全部通过后方可归档交付；任一项不通过 → 局部重渲对应 `shot_XXX.mp4` 后重合成，禁止整片盲跑。
> 脚本路径相对技能目录：`scripts/*.py`。所有检查结果写入 `04_qa/qa_report.md`。

## A. 机器校验（先跑脚本，再看结论）

| # | 检查 | 命令 | 通过标准 |
| :--- | :--- | :--- | :--- |
| A1 | 环境与字体零缺字 | `python scripts/check_env.py --init-dir <work_root> --font <font_path> --lyrics <lyrics.txt>` | 工具链齐全；字体对完整歌词**零缺字**；目录树已建 |
| A2 | 成片规格 + 全流解码 + 清单 | `python scripts/verify_deliverables.py --final <final.mp4> --shots-dir <shots> --cover-dir <cover> --srt <sub.srt> --storyboard <storyboard.csv> [--manifest <manifest.md>] [--strict-storyboard] --report <qa_report.md>` | `ffmpeg` 全流零报错；`1920×1080` / `30 FPS` / `h264`+`yuv420p` / `aac 48kHz` 立体声；SRT/CSV 无未填占位符；`manifest.md` 无遗留 `<占位符>`；体积在上限内 |
| A3 | 分镜时长一致性 | 同 A2 | `|Σ shot_durations − final_duration| ≤ 0.05 s` |
| A4 | 封面三件套与禁区 | 同 A2 | `cover_final.png` / `cover_textless.png` / `cover_source.svg|html` 齐全且为 3:4 达标分辨率；无字版与成图存在像素差异；底部无纯黑扁平色条；源码无禁用署名 |
| A5 | 音轨能量与首尾 | `python scripts/check_audio_rms.py <final.mp4> --out-json <rms_report.json>` | 无全段静音；主内容区无 `< -50 dB` 连续静默；片尾不为硬截断 |
| A6 | 抽帧素材生成 | `python scripts/extract_qa_frames.py --final <final.mp4> --shots-dir <shots> --out-dir <qa> [--crop-region cycle]` | 生成 `all_shots_grid.png`、`first_30s_grid.png` 与自动覆盖片头/中后段/片尾的 `crops/` |
| A7 | C 盘零残留 | `Test-Path <work_root>` 在非系统盘；中转目录已清空 | 草稿、缓存、成片副本均不在 C 盘 |

## A′. 管线各阶段脚本（阶段 1 / 3 / 4 各跑一次，缺一不可）

| # | 阶段 | 检查 | 命令 | 通过标准 |
| :--- | :--- | :--- | :--- | :--- |
| P0 | 环境 | 渲染引擎与截图链路可用 | `python scripts/setup_env.py --engine hyperframes --cn-mirror`（先加 `--dry-run` 看命令） | ffmpeg/ffprobe/node 就绪；`python playwright` 已装；Chrome 或 Edge 至少一个可定位（不在 PATH 也算）；浏览器二进制已下载 |
| P1 | 1 音频 | 音轨规范化与截取 | `python scripts/prepare_audio.py -i <原曲> -o 01_audio/clip_audio.wav --start 0 --end <MM:SS>` | 输出 `pcm_s16le / 48 kHz` 立体声 WAV；时长 = 截取区间（±0.05 s）；峰值 < 0 dBFS 无削波；片尾带 `--tail-reverb` 自然尾韵 |
| P2 | 1 歌词 | 逐句对齐成 11 列分镜 | `python scripts/align_lyrics.py --audio 01_audio/clip_audio.wav --out-srt 01_audio/<song_slug>.srt --out-words 01_audio/clip_words.json --out-storyboard 02_design/storyboard.csv --cn-mirror` | 表头与 `assets/storyboard_template.csv` 完全一致；`Σ duration_sec` = 音频时长（±0.05 s）；无空 `lyric_text`；SRT 时间戳格式合法 |
| P3 | 3 截图 | 逐帧抓取无字分镜 | `python scripts/capture_frames.py --html <stage.html> -o 05_deliverables/shots/shot_001.mp4 --duration <秒> --textless --frames-dir 03_project/frames/shot_001 --resume`（可选 `--channel chrome` / `msedge`） | 帧数 = `duration × fps`；输出 `1920×1080 / 30 FPS / h264`；`--frames-dir` 默认保留缓存支持 `--resume`；缺依赖时给可执行安装命令而非裸 traceback |
| P4 | 4 合成 | 同源分镜 + 音轨 → 成片 | `python scripts/compose_final.py --shots-dir 03_project/shots_with_sub --audio 01_audio/clip_audio.wav -o 05_deliverables/<song_slug>_1080p.mp4`（或用 `05_deliverables/shots` + `--overlay-video 03_project/sub_overlay.mov`） | 输出 `h264`/`yuv420p`/`AAC 48 kHz` 立体声；`Σ 分镜时长 = 成片时长`（±0.05 s）；无丢帧/重复帧；分镜参数完全一致时可加 `--copy-video` 免重编码（不一致自动回退） |

> 提示：`verify_deliverables.py` 读历史案例 CSV 不会报错，但会把“表头与当前 11 列契约不一致”写入报告的 **提示** 段落（不影响 PASS/FAIL）。新项目请直接以 `assets/storyboard_template.csv` 为起点。

## B. 目视核验（基于 A6 抽帧，逐项必须亲眼看）

### B1. 前 30 秒留存
- [ ] 片头 `3.0 s` 动态封面：淡入 → 清晰停留 → 平滑淡出，节奏完整
- [ ] 片头文字与 `intro_watermark` 在转场启动**前**完全退场，切镜处零重影
- [ ] `3–5 s` 内出现具象动作或强反差钩子（幻想泡泡 / 手部特写 / 高速视差追镜）
- [ ] 前 30 秒无 `> 5 s` 的静态远景或抽象符号空转

### B2. 画面内容丰富度、高潮调度与镜头语言
- [ ] 常规镜满足 **3–4 层景深**（远景天光/天际线 + 中远景建筑/地形 + 中景主舞台与道具 + 柔光/粒子层），多阶立体云海与高密度建筑细部到位，无“纯色背景+扁平地面+扁平椭圆云+孤零零小人”的空旷简陋画面
- [ ] **前景克制自然**：L3 近景遮挡物仅在需要纵深或掠过转场的镜头（约 30%–50%）出现，**无每镜强行硬塞前景枝叶、门框或左右黑边条的刻意感**
- [ ] 常规镜包含 **6–10+ 个贴合曲风的具象环境细节/生活道具**；室内墙面有护墙板/腰线/立柱/饱满挂画，外墙疏朗爬墙枝蔓带投影留白（不堆盆栽），地面有材质，**黄昏/夕阳草地整体染暖金橄榄黄**，室内零漏雨
- [ ] 每镜除运镜外至少有 **≥ 3 组独立微动态**（主角微表演 + 环境配角/交通 + 自然光影粒子），画面鲜活不呆板
- [ ] 连续不超过 2 镜使用同一景别 + 平视机位；相邻镜场景母题不重复，无单一模板套娃
- [ ] **情绪高潮与转场合规**：高潮通过华丽大气视觉盛景、舒展长镜与中近景/特写景别递进呈现，**无短碎快切、刺眼白闪或剧烈镜头抖动**；高潮细雨清透不遮挡建筑人物；同景换季/变昼夜平滑溶图，**无硬阈值单帧跳白**
- [ ] 有 L3 前景的镜头确有景深虚化，L4 柔光层无矩形硬边截断；剧情无反转提前剧透、回忆与现实照片人物无穿帮、无强光过曝遮脸或半透明饰物叠深发显灰

### B3. 人物动作、植物、道具结构与画面内文字
- [ ] **动作真动与自然互动（附动作/转场连帧核验）**：抽查同一人物镜连帧，确认有明显肢体姿态变化或 4–6 帧真实步态循环，双人互动自然丰富，**无平移静态纸片、生硬站桩背转、坐姿未落座、背后多手、手势遮脸或高频抽动鞋腿分离**
- [ ] **表情鲜活与合理比例**：全片角色有眨眼循环与随歌词切换的多套表情；像素人物比例清晰可读不致过小；女性侧颜颅顶自然略低于男性帽檐，**无砖块状后脑勺或过高颅顶**
- [ ] **道具与载具按人体比例**：椅背低于坐者肩背、椅脚落地、桌面齐肘；乌篷船 ≥ 人体 1.5 倍；手持道具（油纸伞等）有延伸至手部的完整柄部与手掌握持遮挡，**无无柄悬浮或道具互撞**
- [ ] **植物与挂件结构完整**：树木有抓地树根/主干/分枝；**垂柳为曲干拱枝+不规则蓬松树冠+弧垂羽状柳幕（严禁蘑菇帽椭圆+僵直竖线）**；竹子微弯带竹节垂叶；灯笼等悬挂物带直连檐梁垂绳，无悬空树团或无绳挂件
- [ ] **画面内道具文字写实像素化**：片名/幌子/牌匾/卷轴/书信为对应真实汉字，且为**对齐逻辑像素网格的硬边缘点阵字**，无平滑抗锯齿字体或无意义假字
- [ ] 五官牢固锚定、行走朝向正确（无倒着走）、无悬空截断半身特写、无粗陋几何占位/粗糙色块家具/生硬虚线特效、无「放大粗色块」特写

### B4. 像素颗粒
- [ ] 全片 `1:1` 逻辑像素颗粒一致，无 Mixels 混杂
- [ ] 无满屏粗棋盘格噪点、无半透明粗线叠加成实心黑条、无实心泥块倒影
- [ ] 主体层 `image-rendering: pixelated` 生效，边缘锐利无插值模糊

### B5. 动态混排歌词与纯净画面
- [ ] **构图留白灵活站位**：按各镜留白灵活编排（不强绑固定底栏），全程避让人物面部、挂画与关键道具，画幅边界无裁切，同位句序接力替换无叠字
- [ ] **句内多字体与双轨适配**：全歌词零缺字（`missing=0`），句内连接词/强调词/情绪关键词字号反差、情绪分色与基线对齐自然（HD 模式 `2–3px` 细描边 + 柔和暗晕，原生像素模式 1-bit 点阵 + `1px` 描边 + Bayer 淡入淡出）
- [ ] **纯净无遮挡**：**无深色黑底字幕框/黑底条**，**无底部播放进度条或进度光丝**，无 `4px+` 粗描边压糊笔锋
- [ ] **30 FPS 动效与跨镜粒子清零**：逐字起唱点精准同步（紧凑淡入约 `0.14s`），扫光/微动效流畅，**切镜与换句时上一句粒子/光点缓冲已彻底清零，无残留白点或残影**
- [ ] 如使用人物文字对话气泡、幻想云朵气泡或 RPG 交互 UI：字号明显小于主歌词，紧贴角色头顶或四角留白，不遮挡人物面部且不与主歌词打架
- [ ] 全句歌词逐句核对：无缺句、无错字、断行不截断完整词语

### B6. 结尾
- [ ] 最后一句人声完整唱出，未提前淡出
- [ ] 配约 `1.5 s` 末和弦混响尾韵，画面缓慢渐暗，无仓促截断
- [ ] 未漏出下一句歌词

### B7. 3:4 封面
- [ ] 构图层次清晰，主体与文字互不遮挡
- [ ] 像素背景无缝延伸至底端，无生硬黑底条
- [ ] 与终版 MV 主角形象、色板、倍率（`360×480 ×4`）一致
- [ ] 默认零创作者 ID 水印、零 Agent/模型名称、零 `Vibe Video` 署名

## C. 交付与清理
- [ ] `05_deliverables/` 只含正式交付物，无草稿或中间帧
- [ ] 交付画面**不是** `assets/python_pixel_template.py` / `stage_25d_template.html` 的默认输出（两者仅为管线样张，默认构图恰好违反 B2）
- [ ] `05_deliverables/manifest.md` 已按 `references/manifest_sample.md` 填好实测值
- [ ] 已在 `04_qa/qa_report.md` 记录未检项（如未实时外放试看）
- [ ] 通过聊天附件发送成片 / 抽帧 / 封面后，C 盘中转副本已立即删除
