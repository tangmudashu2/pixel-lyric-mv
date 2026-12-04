#!/usr/bin/env python3
"""
音频前处理脚本：无损截取选段 + 结尾自然柔和混响尾韵（无 KTV 回声感）+ 48kHz 立体声 WAV 输出。
严格遵守安全边界：若输入为加密格式（如 .ncm / .qmc / .kgm），直接拒绝处理并提示合规路径。
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ENCRYPTED_EXTS = {".ncm", ".qmc0", ".qmc3", ".qmcflac", ".mflac", ".mgg", ".kgm", ".kwm"}


def parse_time_to_sec(val: str) -> float:
    """支持 '95.5' 或 '01:35.5' 或 '00:01:35.5'。"""
    s = val.strip()
    if ":" not in s:
        return float(s)
    parts = [float(p) for p in s.split(":")]
    if len(parts) == 2:
        return parts[0] * 60.0 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600.0 + parts[1] * 60.0 + parts[2]
    raise ValueError(f"无法解析时间格式: {val}")


def probe_duration(path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 失败: {proc.stderr.strip()}")
    return float(json.loads(proc.stdout)["format"]["duration"])


def main() -> int:
    parser = argparse.ArgumentParser(
        description="截取原声选段并叠加自然柔和末和弦混响尾韵（输出 48kHz 16-bit 立体声 WAV）"
    )
    parser.add_argument("--input", "-i", type=Path, required=True, help="未加密原声音频路径（wav/mp3/flac/m4a）")
    parser.add_argument("--output", "-o", type=Path, required=True, help="输出 WAV 路径（如 01_audio/clip_audio.wav）")
    parser.add_argument("--start", type=str, default="0", help="起始时间（秒或 MM:SS.ms，默认 0）")
    parser.add_argument("--end", type=str, default=None, help="结束时间（秒或 MM:SS.ms，默认到原曲末尾）")
    parser.add_argument("--fade-in", type=float, default=0.05, help="开头防爆音微淡入秒数（默认 0.05）")
    parser.add_argument(
        "--tail-reverb",
        type=float,
        default=1.5,
        help="结尾末和弦自然混响尾韵时长（秒，默认 1.5；设 0 关闭）",
    )
    parser.add_argument(
        "--tail-sample",
        type=float,
        default=0.35,
        help="从末拍采样用于拉长柔化尾韵的窗口时长（秒，默认 0.35）",
    )
    parser.add_argument("--fade-out", type=float, default=1.4, help="结尾自然渐暗时长（秒，默认 1.4）")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"[ERROR] 输入音频不存在: {args.input}", file=sys.stderr)
        return 1

    if args.input.suffix.lower() in ENCRYPTED_EXTS:
        print(
            f"[ERROR] 检测到加密音频格式 ({args.input.suffix})，严禁尝试解密或绕过加密！\n"
            "请先检查同目录或已有工程目录是否存在未加密 wav/mp3/flac，或获取该曲官方公开原声版。",
            file=sys.stderr,
        )
        return 2

    src_dur = probe_duration(args.input)
    start_s = parse_time_to_sec(args.start)
    end_s = parse_time_to_sec(args.end) if args.end is not None else src_dur
    if start_s < 0 or end_s <= start_s or end_s > src_dur + 0.05:
        print(
            f"[ERROR] 截取区间无效: start={start_s:.3f}s, end={end_s:.3f}s, 音频总长={src_dur:.3f}s",
            file=sys.stderr,
        )
        return 1

    clip_dur = end_s - start_s
    args.output.parent.mkdir(parents=True, exist_ok=True)

    if args.tail_reverb > 0.05:
        # 思路：主体保持 100% 原唱纯净不加混响；仅取末段 tail_sample 秒，经低通柔化 + 极密微延迟扩散 + 平滑指数衰减
        # 与主体末尾做平滑 crossfade 衔接，彻底避免全曲加 aecho 产生的 KTV 回声重复感。
        sample_len = min(args.tail_sample, max(0.15, clip_dur * 0.1))
        tail_start = max(0.0, clip_dur - sample_len)
        total_out = clip_dur + args.tail_reverb
        fade_out_d = min(args.fade_out, args.tail_reverb)
        fade_out_st = max(0.0, total_out - fade_out_d)

        fc = (
            f"[0:a]atrim=start={start_s:.4f}:end={end_s:.4f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={args.fade_in:.3f},asplit=2[main][for_tail];"
            f"[main]apad=pad_dur={args.tail_reverb:.4f}[main_pad];"
            f"[for_tail]atrim=start={tail_start:.4f}:end={clip_dur:.4f},asetpts=PTS-STARTPTS,"
            f"lowpass=f=2400,apad=pad_dur={args.tail_reverb + 0.5:.4f},"
            f"aecho=0.8:0.7:18|31|47|67:0.42|0.34|0.26|0.18,"
            f"atrim=start=0:end={sample_len + args.tail_reverb:.4f},"
            f"afade=t=in:st=0:d={sample_len * 0.6:.3f},"
            f"afade=t=out:st={sample_len:.3f}:d={args.tail_reverb:.3f}:curve=exp,"
            f"volume=0.55,adelay={int(round(tail_start * 1000))}:all=1[tail_wet];"
            f"[main_pad][tail_wet]amix=inputs=2:duration=first:normalize=0,"
            f"afade=t=out:st={fade_out_st:.4f}:d={fade_out_d:.4f}:curve=qsin,"
            f"alimiter=limit=0.98[outa]"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(args.input),
            "-filter_complex",
            fc,
            "-map",
            "[outa]",
            "-c:a",
            "pcm_s16le",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(args.output),
        ]
    else:
        fade_out_d = min(args.fade_out, clip_dur * 0.25)
        fade_out_st = max(0.0, clip_dur - fade_out_d)
        af = (
            f"atrim=start={start_s:.4f}:end={end_s:.4f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={args.fade_in:.3f},"
            f"afade=t=out:st={fade_out_st:.4f}:d={fade_out_d:.4f}:curve=qsin"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(args.input),
            "-af",
            af,
            "-c:a",
            "pcm_s16le",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(args.output),
        ]

    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        print(f"[ERROR] ffmpeg 处理失败:\n{proc.stderr}", file=sys.stderr)
        return 1

    out_dur = probe_duration(args.output)
    print(f"[OK] 音频前处理完成: {args.output}")
    print(
        f"     原曲区间: {start_s:.3f}s ~ {end_s:.3f}s (净长 {clip_dur:.3f}s) | "
        f"混响尾韵: {args.tail_reverb:.2f}s | 产出总长: {out_dur:.3f}s (48kHz 16-bit 立体声)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
