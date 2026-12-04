#!/usr/bin/env python3
"""
歌词逐字时间轴对齐脚本（基于 faster-whisper，支持国内 --cn-mirror 走 hf-mirror.com）。
输出：
1. 以成片首帧（00:00:00,000）为零点的外挂 SRT 字幕（--out-srt）
2. 逐字时间戳 JSON（--out-words，供跟唱流光高光使用）
3. 可选：初始分镜骨架 CSV（--out-storyboard，自动带片头行，表头严格遵循数据契约）

注：faster-whisper 对中文的 word_timestamps 属解码器注意力估算，常规歌词 MV 已足够好用；
若对中文单字毫秒级卡点有极致要求，可进一步接入 WhisperX（基于 Wav2Vec2 强制对齐）二次校准。
"""

import argparse
import csv
import json
import os
import sys
from pathlib import Path


def fmt_srt_time(sec: float) -> str:
    sec = max(0.0, sec)
    ms_total = int(round(sec * 1000))
    hh = ms_total // 3600000
    mm = (ms_total % 3600000) // 60000
    ss = (ms_total % 60000) // 1000
    ms = ms_total % 1000
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def write_srt(segments: list[dict], out_srt: Path) -> None:
    out_srt.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for idx, seg in enumerate(segments, start=1):
        lines.append(str(idx))
        lines.append(f"{fmt_srt_time(seg['start'])} --> {fmt_srt_time(seg['end'])}")
        lines.append(seg["text"])
        lines.append("")
    out_srt.write_text("\n".join(lines), encoding="utf-8")


def write_storyboard_skeleton(
    segments: list[dict],
    out_csv: Path,
    intro_sec: float,
) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    header = [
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
    rows = [
        {
            "shot_id": "shot_001",
            "start_sec": f"{0.0:.3f}",
            "end_sec": f"{intro_sec:.3f}",
            "duration_sec": f"{intro_sec:.3f}",
            "lyric_text": "[INTRO]",
            "shot_scale": "Wide",
            "camera_move": "slow_zoom_in",
            "visual_thread": "待定视觉线索",
            "scene_layers": "L0远景+L1建筑+L2主舞台+L3前景遮挡+L4柔光粒子",
            "character_action": "片头动态封面（淡入-停留-淡出）",
            "transition_out": "window_zoom",
        }
    ]
    for i, seg in enumerate(segments, start=2):
        st = max(intro_sec, seg["start"]) if i == 2 else seg["start"]
        ed = max(st + 0.5, seg["end"])
        rows.append(
            {
                "shot_id": f"shot_{i:03d}",
                "start_sec": f"{st:.3f}",
                "end_sec": f"{ed:.3f}",
                "duration_sec": f"{ed - st:.3f}",
                "lyric_text": seg["text"],
                "shot_scale": "Medium",
                "camera_move": "parallax_pan_right",
                "visual_thread": "待定视觉线索",
                "scene_layers": "L0远景+L1建筑+L2主舞台道具(无L3前景或按需加L3)+L4柔光粒子",
                "character_action": "动作:待填写(起→落具象动作+步态/呼吸);表情:待填写(初态→眨眼/末态情绪变化)",
                "transition_out": "light_bloom",
            }
        )
    with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="使用 faster-whisper 对裁剪后音频做逐字对齐并导出 SRT/JSON/CSV")
    parser.add_argument("--audio", "-i", type=Path, required=True, help="裁剪好的原声音频（如 01_audio/clip_audio.wav）")
    parser.add_argument("--out-srt", type=Path, required=True, help="输出零点 SRT 字幕路径")
    parser.add_argument("--out-words", type=Path, default=None, help="可选：输出逐字时间戳 JSON（如 01_audio/clip_words.json）")
    parser.add_argument("--out-storyboard", type=Path, default=None, help="可选：输出初始分镜骨架 CSV")
    parser.add_argument("--intro-sec", type=float, default=3.0, help="片头动态封面时长秒数（默认 3.0）")
    parser.add_argument("--model", type=str, default="medium", help="Whisper 模型大小（默认 medium，可选 small/large-v3）")
    parser.add_argument("--language", type=str, default="zh", help="语种代码（默认 zh）")
    parser.add_argument("--device", type=str, default="auto", help="推理设备（auto/cpu/cuda，默认 auto）")
    parser.add_argument("--compute-type", type=str, default="int8", help="量化精度（默认 int8，GPU 可用 float16）")
    parser.add_argument("--initial-prompt", type=str, default=None, help="可选：提示词或官方歌词片段，显著提升同音字准确率")
    parser.add_argument("--cn-mirror", action="store_true", help="启用国内 HF-Mirror（https://hf-mirror.com）下载模型")
    args = parser.parse_args()

    if not args.audio.exists():
        print(f"[ERROR] 音频文件不存在: {args.audio}", file=sys.stderr)
        return 1

    if args.cn_mirror:
        os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
        print("[MIRROR] 已启用 HF_ENDPOINT=https://hf-mirror.com")

    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError:
        print(
            "[ERROR] 未安装 faster-whisper。国内一键安装:\n"
            "  pip install -i https://pypi.tuna.tsinghua.edu.cn/simple faster-whisper",
            file=sys.stderr,
        )
        return 2

    print(f"=== 加载模型 {args.model} ({args.device}/{args.compute_type}) 并对齐 {args.audio.name} ===")
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type)
    raw_segments, info = model.transcribe(
        str(args.audio),
        language=args.language,
        word_timestamps=True,
        vad_filter=True,
        initial_prompt=args.initial_prompt,
    )

    segments_out: list[dict] = []
    for seg in raw_segments:
        text = seg.text.strip()
        if not text:
            continue
        words = []
        if seg.words:
            for w in seg.words:
                words.append(
                    {
                        "word": w.word.strip(),
                        "start": round(float(w.start), 3),
                        "end": round(float(w.end), 3),
                        "prob": round(float(w.probability), 3),
                    }
                )
        segments_out.append(
            {
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
                "text": text,
                "words": words,
            }
        )

    write_srt(segments_out, args.out_srt)
    print(f"[OK] 已导出 SRT ({len(segments_out)} 句): {args.out_srt}")

    if args.out_words:
        args.out_words.parent.mkdir(parents=True, exist_ok=True)
        args.out_words.write_text(
            json.dumps(
                {
                    "audio": str(args.audio),
                    "language": info.language,
                    "duration": round(float(info.duration), 3),
                    "segments": segments_out,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"[OK] 已导出逐字时间轴 JSON: {args.out_words}")

    if args.out_storyboard:
        write_storyboard_skeleton(segments_out, args.out_storyboard, args.intro_sec)
        print(f"[OK] 已导出初始分镜骨架 CSV: {args.out_storyboard}")

    print("[TIP] 请务必对照官方歌词校对同音字；如需更高精度中文单字卡点，可再用 WhisperX 做强制对齐。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
