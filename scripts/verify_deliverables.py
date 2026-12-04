#!/usr/bin/env python3
"""
成片、独立无字分镜、3:4 竖屏封面与交付清单全量自动化验收脚本。
执行：
1. ffmpeg 全流零报错解码校验（成片 + 全部 shot_*.mp4）
2. ffprobe 规格核验（1920x1080 / 30 FPS / h264 / yuv420p / aac 48kHz / 体积）
3. 分镜总时长与成片时长一致性核验（误差 <= tolerance）
4. 3:4 封面三件套完整性、分辨率、无字底图差异、无底端黑条与无禁用署名核验
5. storyboard.csv 11 列契约、占位符/动作表情规范、L3 前景占比与连续同景别核验
6. manifest.md 完整性与未替换占位符核验（传 --manifest 或同目录存在时）
7. 生成结构化 Markdown 验收报告（qa_report.md）与可选 JSON 输出
"""

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

# 当前 11 列分镜契约（与 assets/storyboard_template.csv、align_lyrics.py 输出一致）
CANONICAL_COLUMNS = [
    "shot_id",
    "start_sec",
    "end_sec",
    "duration_sec",
    "lyric_text",
    "shot_scale",
    "camera_move",
    "visual_thread",
    "scene_layers",
    "character_action",
    "transition_out",
]

# 历史案例 CSV 的旧表头 → 当前契约（只用于给出迁移提示，不参与校验）
LEGACY_COLUMN_MAP = {
    "start_s": "start_sec",
    "end_s": "end_sec",
    "duration_s": "duration_sec",
    "lyrics": "lyric_text",
    "lyrics_line": "lyric_text",
    "scene": "visual_thread",
    "scene_summary": "visual_thread",
    "visual_description": "character_action",
    "camera_shot": "camera_move",
    "framing": "scene_layers",
    "visual_design": "scene_layers",
    "transition": "transition_out",
}


# 运镜与转场标准枚举（与 references/motion_transition_vocab.md 一致）
VALID_CAMERA_MOVES = {
    "static",
    "slow_zoom_in",
    "slow_zoom_out",
    "parallax_pan_right",
    "parallax_pan_left",
    "tilt_up",
    "tilt_down",
    "crane_up",
    "push_in_beat",
    "handheld_breath",
    "split_screen_drift",
}

VALID_TRANSITIONS = {
    "cut",
    "fade_in",
    "fade_out",
    "light_bloom",
    "fg_wipe_left",
    "fg_wipe_right",
    "window_zoom",
    "dither_dissolve",
    "bayer_wind",
    "rain_curtain",
    "match_ripple",
    "color_shift",
    "shutter_flash",
}

FORBIDDEN_BRANDING_RE = re.compile(
    r"(vibe\s*video|\bclaude\b|\bgemini\b|\bchatgpt\b|\bopenai\b|\bantigravity\b)",
    re.IGNORECASE,
)

MANIFEST_PLACEHOLDER_PATTERNS = [
    "<song_title>",
    "<song_slug>",
    "<start_sec>",
    "<end_sec>",
    "<duration>",
    "<work_root>",
    "<yyyy-mm-dd hh:mm>",
    "<MB>",
    "<KB>",
    "<sum>",
    "<final>",
    "<tail>",
]


def _derive_duration_sec(row: dict) -> float | None:
    """兼容 duration_sec / duration_s / duration / (end-start) / frames÷fps。"""
    for col in ("duration_sec", "duration_s", "duration"):
        val = (row.get(col) or "").strip()
        if val:
            try:
                return float(val)
            except ValueError:
                return None
    start = (row.get("start_sec") or row.get("start_s") or "").strip()
    end = (row.get("end_sec") or row.get("end_s") or "").strip()
    if start and end:
        try:
            return round(float(end) - float(start), 3)
        except ValueError:
            return None
    frames = (row.get("frames") or "").strip()
    fps = (row.get("fps") or "").strip()
    if frames and fps:
        try:
            return round(float(frames) / float(fps), 3)
        except (ValueError, ZeroDivisionError):
            return None
    return None


def ffprobe_json(path: Path) -> dict:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size",
        "-show_entries",
        "stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,pix_fmt,sample_rate,channels",
        "-of",
        "json",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 失败 ({path.name}): {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def decode_zero_error(path: Path) -> tuple[bool, str]:
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"]
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    err = proc.stderr.strip()
    ok = proc.returncode == 0 and err == ""
    return ok, err


def parse_fps(rate_str: str) -> float:
    try:
        return round(float(Fraction(rate_str)), 3)
    except Exception:
        return 0.0


def inspect_video(path: Path, expect_audio: bool) -> dict:
    meta = ffprobe_json(path)
    fmt = meta.get("format", {})
    streams = meta.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    decode_ok, decode_err = decode_zero_error(path)

    duration = float(fmt.get("duration", 0.0))
    size_mb = round(int(fmt.get("size", 0)) / (1024 * 1024), 2)

    issues = []
    if not decode_ok:
        issues.append(f"全流解码报错: {decode_err}")
    if not v_stream:
        issues.append("缺少视频流")
    else:
        w, h = v_stream.get("width"), v_stream.get("height")
        fps = parse_fps(v_stream.get("r_frame_rate", "0/1"))
        avg_fps = parse_fps(v_stream.get("avg_frame_rate", "0/1"))
        if (w, h) != (1920, 1080):
            issues.append(f"分辨率应为 1920x1080，实际 {w}x{h}")
        if abs(fps - 30.0) > 0.1:
            issues.append(f"帧率应为 30 FPS，实际 {fps}")
        if avg_fps > 0 and abs(avg_fps - 30.0) > 0.5:
            issues.append(f"平均帧率异常（疑似 VFR）：{avg_fps} FPS，应稳定为 30 FPS")
        if v_stream.get("codec_name") != "h264":
            issues.append(f"视频编码应为 h264，实际 {v_stream.get('codec_name')}")
        if v_stream.get("pix_fmt") != "yuv420p":
            issues.append(f"像素格式应为 yuv420p，实际 {v_stream.get('pix_fmt')}")

    if expect_audio:
        if not a_stream:
            issues.append("缺少音频流（严禁交付静音版）")
        else:
            if a_stream.get("codec_name") != "aac":
                issues.append(f"音频编码应为 aac，实际 {a_stream.get('codec_name')}")
            if str(a_stream.get("sample_rate")) != "48000":
                issues.append(f"音频采样率应为 48000Hz，实际 {a_stream.get('sample_rate')}")
            if int(a_stream.get("channels", 0)) != 2:
                issues.append(f"声道数应为 2（立体声），实际 {a_stream.get('channels')}")

    return {
        "file": str(path),
        "name": path.name,
        "duration_sec": round(duration, 3),
        "size_mb": size_mb,
        "decode_ok": decode_ok,
        "video": v_stream,
        "audio": a_stream,
        "issues": issues,
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_cover_pixels(final_png: Path, textless_png: Path) -> tuple[list[str], list[str]]:
    """使用 Pillow（若可用）检查封面底端黑条与无字底图差异。"""
    issues: list[str] = []
    notes: list[str] = []
    try:
        import numpy as np  # type: ignore
        from PIL import Image  # type: ignore
    except ImportError:
        return issues, notes

    if final_png.exists() and textless_png.exists():
        with Image.open(final_png) as im_f, Image.open(textless_png) as im_t:
            arr_f = np.asarray(im_f.convert("RGB"), dtype=np.int16)
            arr_t = np.asarray(im_t.convert("RGB"), dtype=np.int16)
            if arr_f.shape == arr_t.shape:
                mean_diff = float(np.mean(np.abs(arr_f - arr_t)))
                if mean_diff < 0.05:
                    issues.append("cover_final.png 与 cover_textless.png 像素内容几乎完全一致（疑似未分离文字层或无字版仍带文字）")

    for label, p in (("cover_final.png", final_png), ("cover_textless.png", textless_png)):
        if not p.exists():
            continue
        with Image.open(p) as im:
            rgb = np.asarray(im.convert("RGB"), dtype=np.float32)
        h = rgb.shape[0]
        bottom_band = rgb[int(h * 0.95) :, :, :]
        upper_band = rgb[int(h * 0.84) : int(h * 0.90), :, :]
        bottom_mean = float(bottom_band.mean())
        bottom_std = float(bottom_band.std())
        upper_mean = float(upper_band.mean())
        if bottom_mean < 3.0 and bottom_std < 0.8 and upper_mean > 15.0:
            issues.append(
                f"{label} 底部 5% 区域检测到纯黑扁平色条（mean={bottom_mean:.2f}, std={bottom_std:.2f}），违反全幅无缝延伸规范"
            )
        elif bottom_mean < 6.0 and bottom_std < 1.2:
            notes.append(f"{label} 底部 5% 区域偏暗且极低方差（mean={bottom_mean:.2f}），请目视确认非硬黑底条")
    return issues, notes


def inspect_cover(cover_dir: Path) -> dict:
    valid_sizes = {(1440, 1920), (1080, 1440)}
    final_png = cover_dir / "cover_final.png"
    textless_png = cover_dir / "cover_textless.png"
    source_files = [p for p in (cover_dir / "cover_source.svg", cover_dir / "cover_source.html") if p.exists()]

    issues: list[str] = []
    notes: list[str] = []
    details: dict = {}
    for label, p in (("cover_final.png", final_png), ("cover_textless.png", textless_png)):
        if not p.exists():
            issues.append(f"缺少 {label}")
        else:
            meta = ffprobe_json(p)
            v = next((s for s in meta.get("streams", []) if s.get("codec_type") == "video"), None)
            if not v:
                issues.append(f"{label} 无法读取图像分辨率")
            else:
                wh = (v.get("width"), v.get("height"))
                details[label] = f"{wh[0]}x{wh[1]}"
                if wh not in valid_sizes:
                    issues.append(f"{label} 分辨率应为 1440x1920 或 1080x1440，实际 {wh[0]}x{wh[1]}")

    same_hash = final_png.exists() and textless_png.exists() and _sha256_file(final_png) == _sha256_file(textless_png)
    if same_hash:
        issues.append("cover_final.png 与 cover_textless.png 文件哈希完全一致（请确认无字版是否真的去除了排版文字）")

    px_issues, px_notes = _check_cover_pixels(final_png, textless_png)
    for it in px_issues:
        if same_hash and "像素内容几乎完全一致" in it:
            continue
        if it not in issues:
            issues.append(it)
    notes.extend(px_notes)

    if not source_files:
        issues.append("缺少可编辑排版源文件（cover_source.svg 或 cover_source.html）")
    else:
        details["source"] = [p.name for p in source_files]
        for src in source_files:
            raw_text = src.read_text(encoding="utf-8", errors="replace")
            # 去除 HTML/XML 注释后再检查禁用署名，避免模板说明注释误报
            visible_src = re.sub(r"<!--.*?-->", "", raw_text, flags=re.DOTALL)
            m = FORBIDDEN_BRANDING_RE.search(visible_src)
            if m:
                issues.append(f"{src.name} 检测到禁止署名或模型字样: '{m.group(0)}'（封面默认零水印零署名）")
            if src.suffix.lower() == ".html" and "textless" not in raw_text:
                notes.append(f"{src.name} 未检测到 textless 开关逻辑，请确认 cover_textless.png 可同源导出")

    return {"dir": str(cover_dir), "details": details, "issues": issues, "notes": notes}


def render_markdown_report(summary: dict) -> str:
    lines = [
        "# 像素风歌词 MV 自动化验收报告",
        "",
        f"- **总体结论**：`{'PASS' if summary['passed'] else 'FAIL'}`",
        f"- **横屏成片**：`{summary['final']['name']}`（{summary['final']['duration_sec']}s / {summary['final']['size_mb']} MB）",
    ]
    if summary.get("shots") is not None:
        lines.append(
            f"- **独立无字分镜**：{len(summary['shots'])} 镜，累计时长 `{summary['shots_total_duration_sec']}s`，与成片差值 `{summary['duration_diff_sec']}s`（容差 `≤ {summary['tolerance_sec']}s`）"
        )
    if summary.get("cover") is not None:
        lines.append(f"- **3:4 竖屏封面**：`{summary['cover']['details']}`")

    lines.append("")
    lines.append("## 问题清单")
    all_issues = list(summary["global_issues"])
    for iss in summary["final"]["issues"]:
        all_issues.append(f"[成片] {iss}")
    for s in summary.get("shots") or []:
        for iss in s["issues"]:
            all_issues.append(f"[分镜 {s['name']}] {iss}")
    if summary.get("cover"):
        for iss in summary["cover"]["issues"]:
            all_issues.append(f"[封面] {iss}")

    if not all_issues:
        lines.append("- 自动化技术指标全部通过，零报错。")
    else:
        for iss in all_issues:
            lines.append(f"- ❌ {iss}")

    if summary.get("cover") and summary["cover"].get("notes"):
        lines.append("")
        lines.append("## 封面提示（不影响 PASS/FAIL）")
        for n in summary["cover"]["notes"]:
            lines.append(f"- ⚠️ {n}")

    if summary.get("storyboard_notes"):
        lines.append("")
        lines.append("## 分镜与清单提示（不影响 PASS/FAIL）")
        for n in summary["storyboard_notes"]:
            lines.append(f"- ⚠️ {n}")

    lines.extend(
        [
            "",
            "## 人工/目视自查清单（交付前逐项勾选）",
            "- [ ] 全镜抽帧全览图与关键人物 1:1 放大核检（无人物畸形、倒着走、Mixels、粗棋盘噪点、实心泥块倒影、门框切脸、粗描边糊字、转场重影）",
            "- [ ] 前 30 秒钩子、视差流畅度与 3 秒片头淡入停留淡出复核",
            "- [ ] 竖屏封面清晰度、构图层次、无缝底端与零水印复核",
            "- [ ] 本地播放器全程实时外放试看（如未执行请在此处注明未检项）",
        ]
    )
    return "\n".join(lines) + "\n"


def inspect_srt(srt_path: Path) -> list[str]:
    issues: list[str] = []
    if not srt_path.exists():
        return [f"SRT 字幕文件不存在: {srt_path}"]
    text = srt_path.read_text(encoding="utf-8-sig")
    cues = re.findall(r"\d{2}:\d{2}:\d{2},\d{3}\s*-->\s*\d{2}:\d{2}:\d{2},\d{3}", text)
    if not cues:
        issues.append(f"SRT 字幕未解析到合法时间戳（HH:MM:SS,mmm --> HH:MM:SS,mmm）: {srt_path.name}")
    return issues


def _split_combo_tokens(val: str) -> list[str]:
    return [t.strip() for t in re.split(r"\+|->", val) if t.strip()]


def inspect_storyboard(
    csv_path: Path,
    shots_res: list[dict] | None,
    final_dur: float,
    tolerance: float,
    strict_storyboard: bool = False,
) -> tuple[list[str], list[str]]:
    """返回 (issues, notes)。notes 为提示性信息，strict_storyboard=True 时部分语义告警升级为 FAIL。"""
    issues: list[str] = []
    notes: list[str] = []
    if not csv_path.exists():
        return [f"分镜时间轴 CSV 不存在: {csv_path}"], notes
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return [f"分镜时间轴 CSV 为空: {csv_path.name}"], notes

    header = list(rows[0].keys())
    missing = [c for c in CANONICAL_COLUMNS if c not in header]
    extra = [c for c in header if c not in CANONICAL_COLUMNS]
    is_canonical = not missing and not extra
    if not is_canonical:
        mapping = [f"{c}→{LEGACY_COLUMN_MAP[c]}" for c in extra if c in LEGACY_COLUMN_MAP]
        msg = (
            f"{csv_path.name} 表头与当前 11 列契约不一致"
            f"（缺 {', '.join(missing) or '无'}；多 {', '.join(extra) or '无'}）"
        )
        if mapping:
            msg += f"；疑似历史归档格式，可用映射：{', '.join(mapping)}"
        msg += "。新项目请以 assets/storyboard_template.csv 为准。"
        notes.append(msg)

    if shots_res is not None and len(rows) != len(shots_res):
        issues.append(f"storyboard CSV 镜头数({len(rows)})与独立分镜文件数({len(shots_res)})不一致")

    durs = [_derive_duration_sec(r) for r in rows]
    if any(d is None for d in durs):
        notes.append(
            f"{csv_path.name} 无法从现有列推导每镜时长（需 duration_sec/duration_s，或 start/end，或 frames+fps），已跳过长时长校验。"
        )
    else:
        csv_total = round(sum(d for d in durs if d is not None), 3)
        if abs(csv_total - final_dur) > tolerance:
            issues.append(
                f"storyboard CSV 时长总和({csv_total}s)与成片时长({final_dur}s)差值超过容差 {tolerance}s"
            )

    # 仅对遵循当前 11 列契约的新项目分镜做语义与规范校验（保持对历史案例的兼容）
    if is_canonical:
        semantic_warns: list[str] = []
        l3_present_count = 0
        l3_explicit_count = 0
        same_scale_streak = 0
        prev_scale = None
        streak_shots: list[str] = []

        for r in rows:
            sid = (r.get("shot_id") or "").strip() or "?"
            lyric = (r.get("lyric_text") or "").strip()
            scale = (r.get("shot_scale") or "").strip()
            cam = (r.get("camera_move") or "").strip()
            thread = (r.get("visual_thread") or "").strip()
            layers = (r.get("scene_layers") or "").strip()
            action = (r.get("character_action") or "").strip()
            trans = (r.get("transition_out") or "").strip()

            # 1. 未替换占位符直接判定 FAIL
            for col_name, val in (
                ("visual_thread", thread),
                ("scene_layers", layers),
                ("character_action", action),
            ):
                if not val or "待填写" in val or "待定" in val:
                    issues.append(f"分镜 {sid} 的 {col_name} 仍为空或包含未完成占位符: '{val}'")

            if not lyric:
                issues.append(f"分镜 {sid} 的 lyric_text 为空（无词间奏/片头请标注 [INTRO] 或 [INTERLUDE]）")

            # 2. 动作与表情双要素规范
            is_non_char = any(tag in action for tag in ("无人物", "[INTRO]", "纯空镜", "纯道具"))
            if action and not is_non_char and "[INTRO]" not in lyric:
                has_action = ("动作" in action) or ("→" in action) or ("->" in action)
                has_expr = "表情" in action
                if not (has_action and has_expr):
                    semantic_warns.append(f"{sid} 的 character_action 建议同时写清「动作(起→落) + 表情(初→末)」")

            # 3. L3 前景显式标注与占比统计
            if "无L3" in layers or "无 L3" in layers:
                l3_explicit_count += 1
            elif "L3" in layers:
                l3_explicit_count += 1
                l3_present_count += 1
            else:
                semantic_warns.append(f"{sid} 的 scene_layers 未显式标注 L3 有无（建议写明 L3... 或 无L3前景）")

            # 4. 连续同景别检查（连续 > 2 镜告警）
            if scale and scale == prev_scale:
                same_scale_streak += 1
                streak_shots.append(sid)
                if same_scale_streak == 3:
                    semantic_warns.append(f"连续 >= 3 镜使用相同景别 '{scale}'（含 {','.join(streak_shots[-3:])}）")
            else:
                prev_scale = scale
                same_scale_streak = 1
                streak_shots = [sid]

            # 5. 标准词表校验
            unknown_cams = [t for t in _split_combo_tokens(cam) if t not in VALID_CAMERA_MOVES]
            if unknown_cams:
                semantic_warns.append(f"{sid} 的 camera_move 含非标准枚举: {', '.join(unknown_cams)}")
            unknown_trans = [t for t in _split_combo_tokens(trans) if t not in VALID_TRANSITIONS]
            if unknown_trans:
                semantic_warns.append(f"{sid} 的 transition_out 含非标准枚举: {', '.join(unknown_trans)}")

        if len(rows) >= 4 and l3_explicit_count > 0:
            ratio = l3_present_count / len(rows)
            if ratio > 0.65:
                semantic_warns.append(
                    f"L3 前景遮挡占比偏高（{l3_present_count}/{len(rows)} = {ratio:.0%}），建议保持在 30%–50% 以免画面过度遮挡"
                )

        if strict_storyboard:
            issues.extend(semantic_warns)
        else:
            notes.extend(semantic_warns)

    return issues, notes


def inspect_manifest(manifest_path: Path) -> tuple[list[str], list[str]]:
    """检查 manifest.md 是否存在、非空、无未替换模板占位符。"""
    issues: list[str] = []
    notes: list[str] = []
    if not manifest_path.exists():
        return [f"交付清单不存在: {manifest_path}"], notes
    text = manifest_path.read_text(encoding="utf-8-sig")
    if len(text.strip()) < 50:
        issues.append(f"交付清单内容过短（疑似为空模板）: {manifest_path.name}")
    leftover = [p for p in MANIFEST_PLACEHOLDER_PATTERNS if p in text]
    if leftover:
        issues.append(f"{manifest_path.name} 存在未替换的模板占位符: {', '.join(leftover)}")
    if "PASS" not in text and "FAIL" not in text and "✅" not in text:
        notes.append(f"{manifest_path.name} 未检测到实测验收状态标记（PASS / ✅）")
    return issues, notes


def main() -> int:
    parser = argparse.ArgumentParser(description="像素风 MV 成片与分镜自动化验收脚本")
    parser.add_argument("--final", type=Path, required=True, help="最终 1080p 横屏成片路径")
    parser.add_argument("--shots-dir", type=Path, help="独立无字分镜目录（包含 shot_*.mp4）")
    parser.add_argument("--cover-dir", type=Path, help="3:4 竖屏封面目录")
    parser.add_argument("--srt", type=Path, help="可选：外挂 SRT 字幕路径（校验存在性与时间轴格式）")
    parser.add_argument("--storyboard", type=Path, help="可选：storyboard.csv 路径（校验镜数、总时长与 11 列语义规范）")
    parser.add_argument(
        "--strict-storyboard",
        action="store_true",
        help="将 storyboard 语义提示（动作/表情格式、L3 显式标注、连续同景别、标准枚举）升级为 FAIL",
    )
    parser.add_argument("--manifest", type=Path, help="可选：05_deliverables/manifest.md 路径（校验完整性与占位符）")
    parser.add_argument("--tolerance", type=float, default=0.05, help="分镜总时长与成片时长允许误差秒数（默认 0.05）")
    parser.add_argument(
        "--max-mb",
        type=float,
        default=None,
        help="成片体积软告警上限 MB（不传则自动按时长计算：3 分钟内 60 MB，长片约 25 MB/min）",
    )
    parser.add_argument("--report", type=Path, help="输出 Markdown 验收报告路径（如 04_qa/qa_report.md）")
    parser.add_argument("--json-out", type=Path, help="可选：同步输出结构化 JSON 验收结果路径")
    args = parser.parse_args()

    if not args.final.exists():
        print(f"[ERROR] 成片文件不存在: {args.final}", file=sys.stderr)
        return 1

    global_issues: list[str] = []
    final_res = inspect_video(args.final, expect_audio=True)
    effective_max_mb = (
        args.max_mb
        if args.max_mb is not None
        else round(max(60.0, (final_res["duration_sec"] / 60.0) * 25.0), 1)
    )
    if final_res["size_mb"] > effective_max_mb:
        global_issues.append(
            f"成片体积为 {final_res['size_mb']} MB（时长 {final_res['duration_sec']}s），超过建议上限 {effective_max_mb} MB，请检查 CRF/压缩参数"
        )

    shots_res = None
    shots_total = None
    diff_sec = None
    if args.shots_dir:
        shot_files = sorted(args.shots_dir.glob("shot_*.mp4"))
        if not shot_files:
            global_issues.append(f"分镜目录中未找到 shot_*.mp4: {args.shots_dir}")
            shots_res = []
        else:
            shots_res = [inspect_video(p, expect_audio=False) for p in shot_files]
            shots_total = round(sum(s["duration_sec"] for s in shots_res), 3)
            diff_sec = round(abs(shots_total - final_res["duration_sec"]), 3)
            if diff_sec > args.tolerance:
                global_issues.append(
                    f"分镜总时长({shots_total}s)与成片时长({final_res['duration_sec']}s)差值 {diff_sec}s 超过容差 {args.tolerance}s"
                )

    if args.srt:
        global_issues.extend(inspect_srt(args.srt))
    storyboard_notes: list[str] = []
    if args.storyboard:
        sb_issues, sb_notes = inspect_storyboard(
            args.storyboard,
            shots_res,
            final_res["duration_sec"],
            args.tolerance,
            strict_storyboard=args.strict_storyboard,
        )
        global_issues.extend(sb_issues)
        storyboard_notes.extend(sb_notes)

    manifest_path = args.manifest
    if manifest_path is not None:
        m_issues, m_notes = inspect_manifest(manifest_path)
        global_issues.extend(m_issues)
        storyboard_notes.extend(m_notes)
    else:
        inferred_manifest = args.final.parent / "manifest.md"
        if inferred_manifest.exists():
            m_issues, m_notes = inspect_manifest(inferred_manifest)
            global_issues.extend(m_issues)
            storyboard_notes.extend(m_notes)
        else:
            storyboard_notes.append("未传入 --manifest 且成片同目录暂无 manifest.md（交付归档前请生成并再次核验）")

    cover_res = inspect_cover(args.cover_dir) if args.cover_dir else None

    has_issue = (
        bool(global_issues)
        or bool(final_res["issues"])
        or any(bool(s["issues"]) for s in (shots_res or []))
        or bool(cover_res and cover_res["issues"])
    )

    summary = {
        "passed": not has_issue,
        "final": final_res,
        "shots": shots_res,
        "shots_total_duration_sec": shots_total,
        "duration_diff_sec": diff_sec,
        "tolerance_sec": args.tolerance,
        "cover": cover_res,
        "global_issues": global_issues,
        "storyboard_notes": storyboard_notes,
    }

    md = render_markdown_report(summary)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(md, encoding="utf-8")
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(md)
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
