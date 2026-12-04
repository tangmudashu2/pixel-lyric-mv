#!/usr/bin/env python3
"""
分镜拼接 + 混音合成最终成片脚本。
保证字幕同源不分裂：
- 推荐流程：同一渲染源以 ?textless=1 导出 shots/shot_*.mp4（无字分镜），以正常模式导出带字分镜或成片视频轨，
  再用本脚本统一拼接并混入 48kHz 立体声原声音轨，输出标准 1080p/30fps H.264+AAC 成片。
- 也支持直接对已有分镜目录按序拼接 + 可选透明字幕叠层视频（--overlay-video）+ 混音。
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def probe_video_stream(path: Path) -> tuple[float, tuple]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-show_entries",
        "stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt",
        "-of",
        "json",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 失败 ({path.name}): {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    dur = float(data["format"]["duration"])
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    sig = (v.get("codec_name"), v.get("width"), v.get("height"), v.get("r_frame_rate"), v.get("pix_fmt"))
    return dur, sig


def main() -> int:
    parser = argparse.ArgumentParser(
        description="按序拼接分镜视频并混入原声音轨，输出标准 1080p/30fps 成片 MP4"
    )
    parser.add_argument("--shots-dir", type=Path, required=True, help="分镜目录（包含 shot_001.mp4 ~ shot_NNN.mp4）")
    parser.add_argument("--pattern", type=str, default="shot_*.mp4", help="分镜文件名匹配模式（默认 shot_*.mp4）")
    parser.add_argument("--audio", type=Path, required=True, help="处理好的 48kHz 原声音轨（如 01_audio/clip_audio.wav）")
    parser.add_argument("--output", "-o", type=Path, required=True, help="最终成片输出路径")
    parser.add_argument(
        "--overlay-video",
        type=Path,
        default=None,
        help="可选：同源导出的带 Alpha 通道透明字幕/片头叠层视频（如 ProRes 4444 .mov / WebM VP9）",
    )
    parser.add_argument("--fps", type=int, default=30, help="目标帧率（默认 30）")
    parser.add_argument("--crf", type=int, default=22, help="H.264 CRF（默认 22）")
    parser.add_argument("--preset", type=str, default="medium", help="x264 preset（默认 medium）")
    parser.add_argument(
        "--copy-video",
        action="store_true",
        help="若所有分镜规格完全一致且无叠层，直接无损 concat copy 视频流（极快）；规格不一致时自动回退重编码",
    )
    parser.add_argument(
        "--strict-duration",
        action="store_true",
        help="分镜总时长与音轨时长差异超过 0.15s 时直接报错中止（防止误截断片尾混响）",
    )
    args = parser.parse_args()

    if not args.shots_dir.exists():
        print(f"[ERROR] 分镜目录不存在: {args.shots_dir}", file=sys.stderr)
        return 1
    if not args.audio.exists():
        print(f"[ERROR] 音轨文件不存在: {args.audio}", file=sys.stderr)
        return 1
    if args.overlay_video and not args.overlay_video.exists():
        print(f"[ERROR] 叠层视频不存在: {args.overlay_video}", file=sys.stderr)
        return 1

    shot_files = sorted(args.shots_dir.glob(args.pattern))
    if not shot_files:
        print(f"[ERROR] 未匹配到任何分镜 ({args.pattern}): {args.shots_dir}", file=sys.stderr)
        return 1

    shot_probes = [probe_video_stream(p) for p in shot_files]
    shots_total = sum(d for d, _ in shot_probes)
    shot_sigs = {sig for _, sig in shot_probes}
    audio_dur, _ = probe_video_stream(args.audio)
    print(f"=== 合成成片: {len(shot_files)} 支分镜 (总长 {shots_total:.3f}s) + 音轨 ({audio_dur:.3f}s) ===")
    if abs(shots_total - audio_dur) > 0.15:
        msg = (
            f"分镜总时长 ({shots_total:.3f}s) 与音轨时长 ({audio_dur:.3f}s) 差异 "
            f"{abs(shots_total - audio_dur):.3f}s，请确认首尾对齐！"
        )
        if args.strict_duration:
            print(f"[ERROR] {msg}", file=sys.stderr)
            return 1
        print(f"[WARN] {msg}")

    use_copy = args.copy_video and not args.overlay_video
    if use_copy and len(shot_sigs) > 1:
        print(f"[WARN] 检测到分镜视频流规格不一致（{len(shot_sigs)} 种），自动关闭 --copy-video 并统一重编码")
        use_copy = False

    args.output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="mv_compose_") as tmp:
        concat_txt = Path(tmp) / "concat.txt"
        lines = []
        for p in shot_files:
            escaped = p.resolve().as_posix().replace("'", "'\\''")
            lines.append(f"file '{escaped}'")
        concat_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")

        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt)]

        if args.overlay_video:
            cmd += ["-i", str(args.overlay_video), "-i", str(args.audio)]
            cmd += [
                "-filter_complex",
                "[0:v][1:v]overlay=0:0:eof_action=pass,format=yuv420p[vout];[2:a:0]apad[aout]",
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(args.fps),
                "-crf",
                str(args.crf),
                "-preset",
                args.preset,
                "-tune",
                "animation",
            ]
        else:
            cmd += ["-i", str(args.audio)]
            if use_copy:
                cmd += ["-af", "apad", "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy"]
            else:
                cmd += [
                    "-af",
                    "apad",
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-r",
                    str(args.fps),
                    "-crf",
                    str(args.crf),
                    "-preset",
                    args.preset,
                    "-tune",
                    "animation",
                ]

        cmd += [
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-b:a",
            "192k",
            "-t",
            f"{shots_total:.6f}",
            "-movflags",
            "+faststart",
            str(args.output),
        ]

        proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
        if proc.returncode != 0:
            print(f"[ERROR] ffmpeg 合成失败:\n{proc.stderr}", file=sys.stderr)
            return 1

    final_dur, _ = probe_video_stream(args.output)
    size_mb = args.output.stat().st_size / (1024 * 1024)
    diff = abs(final_dur - shots_total)
    print(f"[OK] 成片已输出: {args.output}")
    print(f"     时长: {final_dur:.3f}s | 分镜误差: {diff:.3f}s | 体积: {size_mb:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
