#!/usr/bin/env python3
"""
音轨逐秒 RMS 能量检测脚本（零外部 Python 依赖，直接调用 ffmpeg astats）。
用于排查：全段静音、异常静默段、片头前奏能量、片尾提前淡出或仓促截断。
"""

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path


def parse_astats_rms(media_path: Path) -> list[dict]:
    """按 1 秒窗口采样整体 RMS (dB)。"""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i",
        str(media_path),
        "-vn",
        "-af",
        "astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0 and not proc.stdout:
        raise RuntimeError(f"ffmpeg 执行失败:\n{proc.stderr}")

    pts_re = re.compile(r"pts_time:([0-9.]+)")
    rms_re = re.compile(r"lavfi\.astats\.Overall\.RMS_level=([^\s]+)")

    # 将帧级 RMS 聚合到每秒桶中（取每秒内最大能量，避免瞬态低谷误报）
    buckets: dict[int, list[float]] = {}
    current_sec = 0

    for line in proc.stdout.splitlines():
        m_pts = pts_re.search(line)
        if m_pts:
            current_sec = int(math.floor(float(m_pts.group(1))))
            continue
        m_rms = rms_re.search(line)
        if m_rms:
            raw = m_rms.group(1).strip()
            val = -120.0 if raw in ("-inf", "inf", "nan", "-nan") else float(raw)
            buckets.setdefault(current_sec, []).append(val)

    timeline = []
    for sec in sorted(buckets.keys()):
        vals = buckets[sec]
        timeline.append(
            {
                "sec": sec,
                "rms_max_db": round(max(vals), 2),
                "rms_avg_db": round(sum(vals) / len(vals), 2),
            }
        )
    return timeline


def analyze_rms(
    timeline: list[dict],
    silence_threshold: float,
    intro_sec: float,
    tail_sec: float,
) -> dict:
    if not timeline:
        return {"status": "fail", "error": "未能解析到任何音频帧（可能是纯无声或无音轨文件）"}

    total_secs = timeline[-1]["sec"] + 1
    silent_secs = [row["sec"] for row in timeline if row["rms_max_db"] < silence_threshold]

    # 区分主内容区（跳过片头前奏与片尾混响尾韵）中的异常静音
    body_silent = [
        s
        for s in silent_secs
        if s >= math.ceil(intro_sec) and s < max(0, total_secs - math.ceil(tail_sec))
    ]

    # 检测连续静音段
    consecutive_body_silent = []
    run = []
    for s in body_silent:
        if not run or s == run[-1] + 1:
            run.append(s)
        else:
            if len(run) >= 2:
                consecutive_body_silent.append({"start_sec": run[0], "end_sec": run[-1] + 1})
            run = [s]
    if len(run) >= 2:
        consecutive_body_silent.append({"start_sec": run[0], "end_sec": run[-1] + 1})

    overall_max = max(r["rms_max_db"] for r in timeline)
    is_all_silent = overall_max < silence_threshold

    warnings = []
    if is_all_silent:
        warnings.append(f"全片最大 RMS 仅 {overall_max} dB（< {silence_threshold} dB），疑似静音版！")
    if consecutive_body_silent:
        warnings.append(f"主内容区存在连续静音段（≥2s）: {consecutive_body_silent}")
    if len(timeline) >= 2:
        prev_db = timeline[-2]["rms_avg_db"]
        last_db = timeline[-1]["rms_avg_db"]
        # 仅当最末秒平均能量仍高（> -16 dB）且未呈现衰减趋势（降幅 < 2 dB）时才告警，避免高响度母带误报
        if last_db > -16.0 and (prev_db - last_db) < 2.0:
            warnings.append(
                f"最末 2 秒平均 RMS 无明显衰减（{prev_db} dB -> {last_db} dB），请核查是否存在仓促硬截断或缺少混响渐暗尾韵"
            )
    elif timeline[-1]["rms_avg_db"] > -16.0:
        warnings.append(
            f"最末 1 秒平均 RMS 仍高达 {timeline[-1]['rms_avg_db']} dB，请核查是否存在仓促硬截断"
        )

    status = "fail" if is_all_silent else ("warn" if warnings else "pass")
    return {
        "status": status,
        "duration_sec_approx": total_secs,
        "overall_max_db": overall_max,
        "silence_threshold_db": silence_threshold,
        "silent_seconds_total": len(silent_secs),
        "body_consecutive_silence": consecutive_body_silent,
        "intro_profile": timeline[: max(1, int(math.ceil(intro_sec)))],
        "tail_profile": timeline[-max(1, int(math.ceil(tail_sec))) :],
        "warnings": warnings,
        "timeline": timeline,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="逐秒检测音频/视频音轨 RMS 能量")
    parser.add_argument("input", type=Path, help="待检测音频或视频文件路径")
    parser.add_argument("--silence-db", type=float, default=-50.0, help="静音判定阈值 dB（默认 -50.0）")
    parser.add_argument("--intro-sec", type=float, default=3.0, help="片头前奏时长秒数（默认 3.0）")
    parser.add_argument("--tail-sec", type=float, default=2.0, help="片尾混响尾韵检测窗口秒数（默认 2.0）")
    parser.add_argument("--out-json", type=Path, help="将完整逐秒数据保存为 JSON 文件")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"[ERROR] 文件不存在: {args.input}", file=sys.stderr)
        return 1

    timeline = parse_astats_rms(args.input)
    result = analyze_rms(timeline, args.silence_db, args.intro_sec, args.tail_sec)

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"=== RMS 音轨能量核验: {args.input.name} ===")
    print(f"  状态: {result['status'].upper()}")
    if "error" in result:
        print(f"  错误: {result['error']}")
        return 1
    print(f"  总时长(约): {result['duration_sec_approx']}s | 全片峰值 RMS: {result['overall_max_db']} dB")
    print("  片头能量:", [(x["sec"], x["rms_max_db"]) for x in result["intro_profile"]])
    print("  片尾能量:", [(x["sec"], x["rms_max_db"]) for x in result["tail_profile"]])
    for w in result["warnings"]:
        print(f"  [WARN] {w}")

    return 0 if result["status"] != "fail" else 1


if __name__ == "__main__":
    sys.exit(main())
