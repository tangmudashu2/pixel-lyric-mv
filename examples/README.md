# 实战案例（examples/）

四个真实交付过的像素风歌词 MV 项目，用来**参考结构与验收尺度**，不是模板，也不是当前契约样例。

| 案例 | 镜头数 | 目录内容 | 说明 |
| --- | --- | --- | --- |
| `case_01_jiu_rang_zhe_da_yu` | 18 | `README.md` / `manifest.md` / `storyboard_timeline.csv` / `images/` | 最早一版，分镜表最简（6 列） |
| `case_02_ji_nian` | 48 | `README.md` / `manifest.md` / `storyboard_timeline.csv` / `images/` | 用 `frames` + 帧率记时长，不用秒列 |
| `case_03_chu_xian_you_li_kai` | 45 + 45 | `README.md` / `manifest.md` / `storyboard_noir_edition.csv` / `storyboard_healing_edition.csv` / `images/` | 同一首歌两套美术版本，双分镜表 |
| `case_04_lang_ren_pi_pa_ref` | — | `README.md` / `images/` | **仅参考片段**：无 manifest、无分镜表，只提供画风与 UI 形态参考 |

## 重要：这些 CSV 是历史归档格式，不是当前 11 列契约

当前契约（`assets/storyboard_template.csv`、`scripts/align_lyrics.py` 输出、`SKILL.md` 阶段 2.2 三处一致）：

```
shot_id, start_sec, end_sec, duration_sec, lyric_text, shot_scale,
camera_move, visual_thread, scene_layers, character_action, transition_out
```

四个案例的 CSV 写于契约统一之前，用了四套互不相同的表头。**新项目一律以
`assets/storyboard_template.csv` 为起点**，不要复制案例 CSV 当模板。

| 案例里的旧列名 | 迁移到当前列 |
| --- | --- |
| `start_s` | `start_sec` |
| `end_s` | `end_sec` |
| `duration_s` | `duration_sec` |
| `frames`（+ 帧率） | `duration_sec`（frames ÷ fps） |
| `lyrics` / `lyrics_line` | `lyric_text` |
| `scene` / `scene_summary` | `visual_thread` |
| `camera_shot` | `camera_move` |
| `visual_description` | `character_action` |
| `framing` / `visual_design` | `scene_layers` |
| `transition` / `transition_in` | `transition_out` |

`scripts/verify_deliverables.py` 读这些旧 CSV 不会报错：它会从
`duration_sec` / `duration_s` / `duration` / `(end-start)` / `frames÷fps`
依次尝试推导每镜时长，并把表头差异作为 **提示（不影响 PASS/FAIL）** 列在报告里。

## 参考图的用法

`images/` 里是交付成片的抽帧与局部放大，用来对齐：

- 像素密度与描边粗细（避免 Mixels、粗描边糊字）
- 分层视差与景深虚化强度
- 字幕字号 / 安全区 / 描边颜色
- RPG UI 与对话气泡的真实尺寸与位置

参考图**不含**可复用的素材文件，新项目必须自己绘制场景。
