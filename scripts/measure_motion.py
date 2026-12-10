#!/usr/bin/env python3
"""用时间戳统计帧间亮度差，辅助定位静止片段。默认按 30 秒分段。"""

import argparse
from bisect import bisect_left
from math import ceil
import re
from statistics import mean
import subprocess


FRAME_DELTA = re.compile(
    r"pts_time:(\S+)\s+lavfi\.signalstats\.YAVG=(\S+)"
)


def measure(path, segs=None):
    result = subprocess.run(
        [
            "ffmpeg", "-v", "error", "-xerror", "-i", path, "-map", "0:v:0",
            "-an", "-sn", "-dn", "-vf",
            "setpts=PTS-STARTPTS,tblend=all_mode=difference,signalstats,"
            "metadata=mode=print:key=lavfi.signalstats.YAVG:file=-",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    samples = [(float(t), float(delta)) for t, delta in FRAME_DELTA.findall(result.stdout)]
    if not samples:
        raise ValueError("没有帧间差数据，至少需要两帧可解码的视频。")
    times, values = zip(*samples)

    # Prefer the video stream duration so an audio tail cannot create empty segments.
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=duration", "-of", "csv=p=0", path,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    duration_text = result.stdout.strip()
    duration = float(duration_text) if duration_text and duration_text != "N/A" else times[-1]
    duration = max(duration, times[-1])

    def summarize(label, deltas):
        if not deltas:
            print(f"{label}  无帧间差样本")
            return
        motion = mean(deltas) / 255 * 100
        still = sum(delta < 3 for delta in deltas) / len(deltas) * 100
        review = "  需核看" if motion < 2.5 or still > 45 else ""
        print(f"{label}  运动量 {motion:.2f}%  静止帧(YAVG<3) {still:.2f}%{review}")

    print(f"相邻帧对 {len(values)}  视频时长 {duration:.2f}s")
    summarize("全片", values)
    print("分段（参考线仅用于抽检）:")
    step = duration / segs if segs is not None else 30
    segment_count = segs if segs is not None else max(1, ceil(duration / step))
    for index in range(segment_count):
        start = index * step
        end = min((index + 1) * step, duration)
        first = bisect_left(times, start)
        last = len(values) if index == segment_count - 1 else bisect_left(times, end)
        summarize(f"  {start:6.2f}-{end:6.2f}s", values[first:last])

    return mean(values) / 255 * 100


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("segments", nargs="?", type=int, help="可选，沿用旧版用法等分为指定段数")
    args = parser.parse_args()
    if args.segments is not None and args.segments < 1:
        parser.error("分段数必须大于 0。")
    try:
        measure(args.video, args.segments)
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"{error.cmd[0]} 失败：{error.stderr.strip() or error}\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
