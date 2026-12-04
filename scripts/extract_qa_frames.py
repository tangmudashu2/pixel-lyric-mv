#!/usr/bin/env python3
"""
逐镜抽帧全览图、前 30 秒高频抽帧图与 1:1 放大核检图生成脚本（纯 ffmpeg，零外部 Python 依赖）。
产出：
1. all_shots_grid.png   - 每个独立分镜抽取中点帧并拼装成全览网格图
2. first_30s_grid.png   - 成片前 30 秒按固定间隔（默认 1.5s）高频抽帧拼图
3. crops/               - 自动覆盖片头、前段钩子、中段、后段与片尾的 1:1 原始像素裁剪图（默认 8 张），用于排查 Mixels/粗描边/畸形/字幕遮挡
"""

import argparse
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path


def get_duration(path: Path) -> float:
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
        raise RuntimeError(f"ffprobe 失败 ({path.name}): {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    return float(data["format"]["duration"])


def run_ffmpeg(args: list[str]) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 失败:\n{' '.join(cmd)}\n{proc.stderr}")


def build_all_shots_grid(shots_dir: Path, out_png: Path, cols: int, thumb_w: int) -> int:
    shot_files = sorted(shots_dir.glob("shot_*.mp4"))
    if not shot_files:
        print(f"[WARN] 未找到 shot_*.mp4，跳过全镜全览图: {shots_dir}")
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for idx, shot in enumerate(shot_files, start=1):
            dur = get_duration(shot)
            mid = max(0.0, dur * 0.5)
            frame_out = tmp_dir / f"frame_{idx:04d}.png"
            run_ffmpeg(
                [
                    "-ss",
                    f"{mid:.3f}",
                    "-i",
                    str(shot),
                    "-frames:v",
                    "1",
                    "-vf",
                    f"scale={thumb_w}:-1:flags=neighbor",
                    str(frame_out),
                ]
            )

        rows = math.ceil(len(shot_files) / cols)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        run_ffmpeg(
            [
                "-framerate",
                "1",
                "-i",
                str(tmp_dir / "frame_%04d.png"),
                "-vf",
                f"tile={cols}x{rows}:padding=6:margin=6:color=0x181818",
                "-frames:v",
                "1",
                str(out_png),
            ]
        )
    return len(shot_files)


def build_first_30s_grid(final_mp4: Path, out_png: Path, interval: float, cols: int, thumb_w: int) -> None:
    dur = min(30.0, get_duration(final_mp4))
    count = max(1, int(math.ceil(dur / interval)))
    rows = math.ceil(count / cols)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        [
            "-t",
            f"{dur:.3f}",
            "-i",
            str(final_mp4),
            "-vf",
            f"fps=1/{interval},scale={thumb_w}:-1:flags=neighbor,tile={cols}x{rows}:padding=6:margin=6:color=0x181818",
            "-frames:v",
            "1",
            str(out_png),
        ]
    )


def compute_auto_crop_times(dur: float, crop_count: int) -> list[float]:
    """根据成片总时长自动生成覆盖片头、前段钩子、中段、后段与片尾的 1:1 裁剪时间点。"""
    if dur <= 0:
        return []
    count = max(1, crop_count)
    if dur <= 3.0 or count == 1:
        step = dur / (count + 1)
        return [round(max(0.1, min(dur - 0.1, step * (i + 1))), 2) for i in range(count)]

    anchors: list[float] = [min(1.5, dur * 0.25)]
    if dur > 6.0 and count >= 3:
        anchors.append(min(5.0, max(2.5, dur * 0.14)))
    tail_t = max(anchors[-1] + 0.5, dur - 2.2)
    if tail_t < dur - 0.15:
        anchors.append(tail_t)

    # 在前段钩子之后到片尾之前均匀补齐中后段采样点
    remain = max(0, count - len(anchors))
    if remain > 0:
        span_start = anchors[1] if len(anchors) >= 2 else anchors[0]
        span_end = anchors[-1]
        if span_end > span_start + 0.5:
            step = (span_end - span_start) / (remain + 1)
            for i in range(1, remain + 1):
                anchors.append(span_start + step * i)

    # 去重、排序并限制在有效范围内（片头 1.5s 与片头后钩子 5.0s 间隔 3.5s 应予以保留）
    min_gap = min(2.0, max(0.5, dur / (count * 3.0)))
    deduped: list[float] = []
    for t in sorted(anchors):
        t_clamped = round(max(0.2, min(dur - 0.15, t)), 2)
        if not deduped or abs(t_clamped - deduped[-1]) >= min_gap:
            deduped.append(t_clamped)
    return deduped[:count]


def _crop_vf(crop_w: int, crop_h: int, region: str, idx: int) -> str:
    if region == "cycle":
        cycle_order = ("center-bottom", "left-bottom", "right-bottom", "center")
        region = cycle_order[(idx - 1) % len(cycle_order)]
    if region == "center":
        return f"crop={crop_w}:{crop_h}:(iw-{crop_w})/2:(ih-{crop_h})/2"
    if region == "left-bottom":
        return f"crop={crop_w}:{crop_h}:(iw-{crop_w})*0.15:(ih-{crop_h})*0.88"
    if region == "right-bottom":
        return f"crop={crop_w}:{crop_h}:(iw-{crop_w})*0.85:(ih-{crop_h})*0.88"
    # 默认 center-bottom：0.88 纵向系数覆盖 y=387..1027（同时包含主角站位与底部字幕安全区）
    return f"crop={crop_w}:{crop_h}:(iw-{crop_w})/2:(ih-{crop_h})*0.88"


def extract_1to1_crops(
    final_mp4: Path,
    crops_dir: Path,
    timestamps: list[float],
    crop_w: int,
    crop_h: int,
    crop_region: str = "center-bottom",
) -> int:
    crops_dir.mkdir(parents=True, exist_ok=True)
    for old_png in crops_dir.glob("crop_*.png"):
        old_png.unlink(missing_ok=True)

    dur = get_duration(final_mp4)
    saved = 0
    for idx, ts in enumerate(timestamps, start=1):
        if ts > dur:
            continue
        out_file = crops_dir / f"crop_{idx:02d}_{ts:.1f}s.png"
        vf = _crop_vf(crop_w, crop_h, crop_region, idx)
        run_ffmpeg(
            [
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(final_mp4),
                "-frames:v",
                "1",
                "-vf",
                vf,
                str(out_file),
            ]
        )
        saved += 1
    return saved


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 MV 全镜抽帧全览图、前 30 秒高频抽帧图与 1:1 核检裁剪图")
    parser.add_argument("--final", type=Path, required=True, help="最终 1080p 横屏成片路径")
    parser.add_argument("--shots-dir", type=Path, help="独立无字分镜目录（含 shot_*.mp4）")
    parser.add_argument("--out-dir", type=Path, required=True, help="输出 QA 图目录（如 04_qa）")
    parser.add_argument("--cols", type=int, default=4, help="全览图每行列数（默认 4）")
    parser.add_argument("--thumb-width", type=int, default=480, help="缩略图宽度像素（默认 480）")
    parser.add_argument("--intro-interval", type=float, default=1.5, help="前 30 秒抽帧间隔秒数（默认 1.5）")
    parser.add_argument(
        "--crop-times",
        type=str,
        default="auto",
        help="1:1 原始像素裁剪时间点（默认 auto 自动覆盖片头/中段/片尾；也可传逗号分隔秒数如 1.5,5.0,15.0,30.0）",
    )
    parser.add_argument("--crop-count", type=int, default=8, help="--crop-times auto 时抽取的 1:1 裁剪图数量（默认 8）")
    parser.add_argument(
        "--crop-region",
        choices=["center-bottom", "center", "left-bottom", "right-bottom", "cycle"],
        default="center-bottom",
        help="1:1 裁剪区域（默认 center-bottom 覆盖人物站位与字幕安全区；cycle 轮流覆盖中/左/右/正中）",
    )
    parser.add_argument("--crop-size", type=str, default="640x640", help="1:1 裁剪尺寸 WxH（默认 640x640）")
    args = parser.parse_args()

    if not args.final.exists():
        print(f"[ERROR] 成片不存在: {args.final}", file=sys.stderr)
        return 1

    args.out_dir.mkdir(parents=True, exist_ok=True)

    if args.shots_dir and args.shots_dir.exists():
        n_shots = build_all_shots_grid(
            args.shots_dir,
            args.out_dir / "all_shots_grid.png",
            args.cols,
            args.thumb_width,
        )
        print(f"[OK] 全镜全览图 ({n_shots} 镜): {args.out_dir / 'all_shots_grid.png'}")

    build_first_30s_grid(
        args.final,
        args.out_dir / "first_30s_grid.png",
        args.intro_interval,
        args.cols,
        args.thumb_width,
    )
    print(f"[OK] 前 30 秒高频抽帧图: {args.out_dir / 'first_30s_grid.png'}")

    crop_w, crop_h = (int(x) for x in args.crop_size.lower().split("x"))
    if args.crop_times.strip().lower() == "auto":
        dur = get_duration(args.final)
        timestamps = compute_auto_crop_times(dur, args.crop_count)
    else:
        timestamps = [float(x.strip()) for x in args.crop_times.split(",") if x.strip()]
    saved = extract_1to1_crops(
        args.final,
        args.out_dir / "crops",
        timestamps,
        crop_w,
        crop_h,
        crop_region=args.crop_region,
    )
    ts_str = ", ".join(f"{t:.1f}s" for t in timestamps)
    print(f"[OK] 1:1 像素放大核检裁剪图 ({saved} 张 @ {ts_str}): {args.out_dir / 'crops'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
