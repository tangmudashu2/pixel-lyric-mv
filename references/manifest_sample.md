# 交付清单样例（manifest.md）

> 用途：`05_deliverables/manifest.md` 的**填写范例**。阶段 6 归档时生成，随成片一起交付。
> 使用方法：复制到 `<work_root>/05_deliverables/manifest.md`，按实际项目替换 `<占位符>` 与表格行；
> 每一项都必须填**实测值**（由脚本输出），不得凭记忆填写。

- 项目：`<song_title>` · 选段 `<start_sec>–<end_sec>`（`<duration>` s）
- 归档根目录：`<work_root>`（非系统盘，例如 `E:\mv_projects\<song_slug>\`）
- 生成时间：`<yyyy-mm-dd hh:mm>`
- 渲染引擎：`<HyperFrames | Playwright+Canvas | FFmpeg>` · 逻辑网格 `640×360` × `3`

---

## 1. 正式交付物

| # | 文件 | 规格 | 时长 / 尺寸 | 大小 | 验收状态 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `<song_slug>_1080p.mp4` | H.264 `yuv420p` + AAC 48kHz 立体声 192kbps，30 FPS | `<duration>` s | `<MB>` MB | ✅ 全流零报错解码 |
| 2 | `shots/shot_001.mp4 … shot_<NNN>.mp4` | 同上，无字幕、无片头文字 | `<sum>` s（Σ 分镜） | `<MB>` MB | ✅ 与成片逐镜对应 |
| 3 | `cover/cover_final.png` | PNG，`1440×1920`（`480×640` × `3`） | — | `<KB>` KB | ✅ 含矢量排版、零水印 |
| 4 | `cover/cover_textless.png` | PNG，同上 | — | `<KB>` KB | ✅ 无字纯净底图 |
| 5 | `cover/cover_source.<svg\|html>` | 可编辑排版源文件 | — | `<KB>` KB | ✅ 文字层可独立开关 |
| 6 | `<song_slug>.srt` | UTF-8，以成片首帧为 `00:00:00,000` 零点 | — | `<KB>` KB | ✅ 与音轨逐句对齐 |
| 7 | `storyboard.csv` | 表头见 §4，与成片镜头一一对应 | — | `<KB>` KB | ✅ `Σ duration = 成片时长` |
| 8 | `manifest.md` | 本文件 | — | — | ✅ |

**时长一致性**：`sum(shots) = <sum> s`，成片 `<final> s`，误差 `< 0.05 s` ✅

---

## 2. 配套文档与资产（不在交付目录，归档在工作根目录）

| 目录 | 内容 | 状态 |
| :--- | :--- | :--- |
| `01_audio/` | 原始音轨、截取并加混响尾韵成音 `clip_audio.wav`、逐字时间轴 `clip_words.json`、`lyrics.txt`、`<song_slug>.srt` | ✅ |
| `02_design/` | `style_bible.md`、`storyboard.csv`、定妆草图 `character_sheet.png`、封面草图 `cover_sketch.png` | ✅ 已经 Gate 1/2 确认 |
| `03_project/` | 渲染工程源码、分层像素资产（`L0`–`L4`）、中间缓存 | ✅ 仅源码与资产，无成片副本 |
| `04_qa/` | `all_shots_grid.png`、`first_30s_grid.png`、`crops/`、`rms_report.json`、`qa_report.md` | ✅ |
| `05_deliverables/` | 上表 8 项，**无草稿、无中间帧** | ✅ |

---

## 3. 验收记录（脚本实测输出摘要）

| 检查 | 命令 | 结果 |
| :--- | :--- | :--- |
| 规格 + 全流解码 + 分镜时长 + 封面完整性 | `python scripts/verify_deliverables.py --final ... --shots-dir ... --cover-dir ... --srt ... --storyboard ... --report ...` | `PASS`：分辨率 `1920×1080` / `30 FPS` / `h264`+`yuv420p` / `aac 48000 2ch`；分镜 Σ 误差 `< 0.05 s` |
| 音轨能量与首尾 | `python scripts/check_audio_rms.py <final> --out-json ...` | `PASS`：无全段静音；主内容区无 `< -50 dB` 连续静默；片尾有 `<tail>` s 衰减尾韵 |
| 抽帧目视 | `python scripts/extract_qa_frames.py --final ... --shots-dir ... --out-dir ...` | `PASS`：`all_shots_grid.png` / `first_30s_grid.png` / `crops/` 已生成并逐镜目视 |

**目视核对结论**

- [x] 前 30 秒：`3–5 s` 内出现具象钩子，无 `>5 s` 静态远景
- [x] 片头 `3.0 s`：淡入 / 停留 / 淡出完整，转场处零文字重影
- [x] 字幕：随镜留白灵活混排、零缺字、`2–3px` 细描边清晰可读、无黑底框与底部进度条、跨镜粒子清零、不遮挡人物面部
- [x] 人物：五官锚定、行走朝向正确、无悬空截断、无粗陋几何占位
- [x] 画面：无 Mixels、无放大粗色块特写、无实心泥块倒影、无矩形光晕截断边
- [x] 封面：底部无黑底条、像素无缝延伸至底端、主体与文字互不遮挡、零水印零署名

---

## 4. `storyboard.csv` 表头（与交付 CSV 完全一致）

```csv
shot_id,start_sec,end_sec,duration_sec,lyric_text,shot_scale,camera_move,visual_thread,scene_layers,character_action,transition_out
```

---

## 5. 已知未检项 / 偏差（如实填写）

- [ ] 未在本地播放器全程实时外放试看（若属实则保留勾选并在交付说明中同步告知）
- 预览副本位置：`<local_path_or_无>`
- C 盘中转副本：`已删除`（`<yyyy-mm-dd hh:mm>` 发送后清理）
- 其他偏差：`<无 | 具体说明>`
