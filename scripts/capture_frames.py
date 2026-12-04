#!/usr/bin/env python3
"""
HTML 2.5D 舞台逐帧抓取并编码为 MP4 的生产脚本（基于 Playwright + FFmpeg）。
解决三大常见坑：
1. 强制等待 document.fonts.ready，杜绝中文字体未加载完就截图导致的字体回退/闪烁；
2. 精确按 frame_index / fps 计算时间戳调用 window.renderAt(t)，杜绝帧号错位与时间轴漂移；
3. 支持 --textless（导出无字分镜）与 --resume（断点续渲，配合 --frames-dir 保留 PNG 缓存目录时生效）。
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qsl, urlencode


def encode_frames_to_mp4(
    frames_dir: Path,
    output_mp4: Path,
    fps: int,
    total_frames: int,
    crf: int,
    preset: str,
) -> None:
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-framerate",
        str(fps),
        "-i",
        str(frames_dir / "frame_%06d.png"),
        "-frames:v",
        str(total_frames),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        "-crf",
        str(crf),
        "-preset",
        preset,
        "-tune",
        "animation",
        "-movflags",
        "+faststart",
        str(output_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 编码失败:\n{proc.stderr}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="逐帧调用 HTML 舞台 window.renderAt(t) 并编码为标准 1080p/30fps MP4"
    )
    parser.add_argument("--html", type=Path, required=True, help="HTML 舞台文件路径（如 stage_25d_template.html）")
    parser.add_argument("--output", "-o", type=Path, required=True, help="输出 MP4 路径（如 shots/shot_001.mp4）")
    parser.add_argument("--start", type=float, default=0.0, help="片段起始秒数（默认 0.0）")
    parser.add_argument("--duration", type=float, required=True, help="片段时长（秒，必须 > 0）")
    parser.add_argument("--fps", type=int, default=30, help="帧率（默认 30）")
    parser.add_argument("--width", type=int, default=1920, help="视口宽度（默认 1920）")
    parser.add_argument("--height", type=int, default=1080, help="视口高度（默认 1080）")
    parser.add_argument("--textless", action="store_true", help="附加 ?textless=1 隐藏片头文字与字幕（用于无字分镜）")
    parser.add_argument("--query", type=str, default="", help="附加自定义 URL 查询参数（如 shot=S01）")
    parser.add_argument("--frames-dir", type=Path, default=None, help="自定义 PNG 帧缓存目录（默认保留以便 --resume 断点续渲）")
    parser.add_argument("--resume", action="store_true", help="跳过 frames-dir 中已存在的 PNG 帧实现断点续渲")
    parser.add_argument("--keep-frames", action="store_true", help="编码完成后保留 PNG 帧目录（传入 --frames-dir 时默认保留）")
    parser.add_argument("--clean-frames", action="store_true", help="编码成功后清理 --frames-dir 中的 PNG 帧缓存")
    parser.add_argument("--crf", type=int, default=22, help="H.264 CRF（默认 22）")
    parser.add_argument("--preset", type=str, default="medium", help="x264 preset（默认 medium）")
    parser.add_argument("--channel", type=str, default=None, help="可选浏览器通道（如 chrome / msedge）")
    args = parser.parse_args()

    if not args.html.exists():
        print(f"[ERROR] HTML 文件不存在: {args.html}", file=sys.stderr)
        return 1
    if args.duration <= 0:
        print(f"[ERROR] duration 必须 > 0: {args.duration}", file=sys.stderr)
        return 1

    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        print(
            "[ERROR] 未安装 playwright Python 包。\n"
            "国内一键安装:\n"
            "  pip install -i https://pypi.tuna.tsinghua.edu.cn/simple playwright\n"
            "  PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright playwright install chromium",
            file=sys.stderr,
        )
        return 2

    total_frames = max(1, int(round(args.duration * args.fps)))
    use_temp = args.frames_dir is None
    tmp_obj = tempfile.TemporaryDirectory(prefix="mv_frames_") if use_temp else None
    frames_dir = Path(tmp_obj.name) if tmp_obj is not None else args.frames_dir
    assert frames_dir is not None
    frames_dir.mkdir(parents=True, exist_ok=True)

    params: dict[str, str] = {}
    if args.query:
        for k, v in parse_qsl(args.query, keep_blank_values=True):
            params[k] = v
    if args.textless:
        params["textless"] = "1"
    url = args.html.resolve().as_uri()
    if params:
        url = f"{url}?{urlencode(params)}"

    print(
        f"=== 开始抓帧: {args.html.name} | {args.start:.3f}s ~ {args.start + args.duration:.3f}s "
        f"({total_frames} 帧 @ {args.fps}fps, textless={args.textless}) ==="
    )

    encode_ok = False
    try:
        with sync_playwright() as p:
            launch_kwargs = {"headless": True}
            if args.channel:
                launch_kwargs["channel"] = args.channel
            browser = p.chromium.launch(**launch_kwargs)
            try:
                page = browser.new_page(viewport={"width": args.width, "height": args.height}, device_scale_factor=1)
                # 使用 load 而非 networkidle，避免本地页面或离线环境下因外部字体/链接等待超时
                page.goto(url, wait_until="load")
                # 强等待网页字体加载完成，避免前几帧字形回退
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
                has_render_at = page.evaluate("() => typeof window.renderAt === 'function'")
                if not has_render_at:
                    raise RuntimeError("页面未暴露 window.renderAt(timeSec) 函数，无法进行确定性逐帧渲染！")

                skipped = 0
                for idx in range(total_frames):
                    frame_path = frames_dir / f"frame_{idx + 1:06d}.png"
                    if args.resume and frame_path.exists() and frame_path.stat().st_size > 0:
                        skipped += 1
                        continue
                    t_sec = args.start + (idx / args.fps)
                    page.evaluate("(t) => { window.renderAt(t); }", t_sec)
                    page.screenshot(path=str(frame_path), type="png")
                    if (idx + 1) % max(1, args.fps * 2) == 0 or (idx + 1) == total_frames:
                        print(f"  进度: {idx + 1}/{total_frames} 帧 (t={t_sec:.2f}s)")

                if skipped:
                    print(f"  [RESUME] 跳过已缓存帧: {skipped}/{total_frames}")
            finally:
                browser.close()

        print(f"--- 编码 MP4 -> {args.output} ---")
        encode_frames_to_mp4(frames_dir, args.output, args.fps, total_frames, args.crf, args.preset)
        encode_ok = True
        print(f"[OK] 完成: {args.output} ({total_frames} 帧 / {total_frames / args.fps:.3f}s)")
        return 0
    finally:
        if tmp_obj is not None:
            tmp_obj.cleanup()
        elif encode_ok and args.clean_frames and not args.keep_frames:
            shutil.rmtree(frames_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
