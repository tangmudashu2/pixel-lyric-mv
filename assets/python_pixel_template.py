#!/usr/bin/env python3
"""
Python + NumPy + Pillow + FFmpeg 纯代码 2.5D 像素渲染骨架模板。

================================ 必读 ================================
本文件是【管线验证样张】，不是可交付画面。
它只演示：整数倍最近邻放大、确定性伪随机、分层视差、同源 --textless、
直接管道喂 FFmpeg 这五件事。内置的示例画面（渐变夜空 + 剪影楼群 +
孤立主角）恰恰是 SKILL.md 2.1 明令禁止的“纯色/渐变背景 + 扁平地面 +
孤零零主角”的空旷简陋构图。

正确用法：
  1) 只拿它验证管线能跑通（帧率/分辨率/编码/无字分镜一致性）；
  2) 真实分镜必须按 style_bible + storyboard 重写 draw_* 函数：
     每镜 6–10+ 实景细节、3–4 层有效视差、≥ 3 组独立微动态；
  3) 严禁把本模板的默认输出当作成片或分镜交付。
=====================================================================

特点：
1. 原生 320x180 (6x) 或 480x270 (4x) 逻辑像素画布，严格 Image.NEAREST 整数倍放大至 1920x1080；
2. 内置确定性伪随机 seeded_rng(shot_id, frame, element_id)，严禁使用 random.random()；
3. 支持 4 层视差（L0 天光 / L1 远景 / L2 主舞台+角色 / L3 近景虚化 + L4 柔光粒子）；
4. 同源 --textless 开关：True 导出无字分镜，False 渲染同源字幕/片头，彻底杜绝两套渲染器分裂；
5. 直接管道喂给 FFmpeg 编码标准 1080p/30fps H.264 MP4，零中间 PNG 磁盘堆积。

用法示例：
  python python_pixel_template.py -o shot_001.mp4 --shot-id shot_001 --duration 3.0 --textless
"""

import argparse
import hashlib
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT_W, OUT_H = 1920, 1080
FPS = 30


def seeded_rng(shot_id: str, frame: int, element_id: int = 0) -> np.random.Generator:
    """红线：确定性伪随机生成器，确保同一镜同一帧多次渲染 100% 一致。"""
    raw = f"{shot_id}|{frame}|{element_id}".encode("utf-8")
    seed = int.from_bytes(hashlib.blake2b(raw, digest_size=8).digest(), "little")
    return np.random.default_rng(seed)


def ease_in_out(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return 3 * p * p - 2 * p * p * p


def compute_camera(camera_move: str, p: float, t: float) -> tuple[float, float, float]:
    """将 references/motion_transition_vocab.md 中的标准枚举映射为 (cam_x, cam_y, zoom)。"""
    if camera_move == "slow_zoom_in":
        return 0.0, 0.0, 1.0 + 0.08 * ease_in_out(p)
    if camera_move == "slow_zoom_out":
        return 0.0, 0.0, 1.10 - 0.10 * ease_in_out(p)
    if camera_move == "parallax_pan_right":
        return -36.0 + 72.0 * p, 0.0, 1.04
    if camera_move == "parallax_pan_left":
        return 36.0 - 72.0 * p, 0.0, 1.04
    if camera_move == "tilt_up":
        return 0.0, 28.0 - 56.0 * ease_in_out(p), 1.05
    if camera_move == "tilt_down":
        return 0.0, -28.0 + 56.0 * ease_in_out(p), 1.05
    if camera_move == "handheld_breath":
        return 0.0, 4.0 * math.sin(2.0 * math.pi * t * 0.45), 1.02
    return 0.0, 0.0, 1.0


def composite_pixel_layer(
    base: Image.Image,
    layer_px: Image.Image,
    scale: int,
    dx_hd: float,
    dy_hd: float,
    zoom: float,
    blur_radius: float = 0.0,
) -> None:
    """将低清像素层以严格整数倍 NEAREST 放大后，在 1080p 高清视口做亚像素视差合成。"""
    w_hd = int(round(layer_px.width * scale * zoom))
    h_hd = int(round(layer_px.height * scale * zoom))
    up = layer_px.resize((w_hd, h_hd), Image.Resampling.NEAREST)
    if blur_radius > 0:
        up = up.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    ox = int(round((OUT_W - w_hd) / 2 + dx_hd))
    oy = int(round((OUT_H - h_hd) / 2 + dy_hd))

    # 显式计算视口交集并裁剪粘贴，避免不同 Pillow 版本对负 dest 坐标的兼容差异
    x0 = max(0, ox)
    y0 = max(0, oy)
    x1 = min(OUT_W, ox + w_hd)
    y1 = min(OUT_H, oy + h_hd)
    if x1 <= x0 or y1 <= y0:
        return
    sx0 = x0 - ox
    sy0 = y0 - oy
    sx1 = sx0 + (x1 - x0)
    sy1 = sy0 + (y1 - y0)
    if sx0 != 0 or sy0 != 0 or sx1 != w_hd or sy1 != h_hd:
        up = up.crop((sx0, sy0, sx1, sy1))
    base.alpha_composite(up, dest=(x0, y0))


def draw_outlined_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int, int],
    stroke_fill: tuple[int, int, int, int] = (18, 20, 32, 235),
    stroke_px: int = 2,
) -> None:
    """8 向 2px 细描边，避免粗描边压糊中文笔锋。"""
    x, y = xy
    for ox in (-stroke_px, 0, stroke_px):
        for oy in (-stroke_px, 0, stroke_px):
            if ox != 0 or oy != 0:
                draw.text((x + ox, y + oy), text, font=font, fill=stroke_fill, anchor="mm")
    draw.text((x, y), text, font=font, fill=fill, anchor="mm")


def draw_animated_character(
    draw: ImageDraw.ImageDraw,
    cx: int,
    foot_y: int,
    frame_idx: int,
    action: str = "idle",
    emotion: str = "neutral",
    facing: int = 1,
) -> None:
    """
    2.6 头身 Q 版像素小人动态示例（展示动作循环 + 眨眼 + 情绪表情状态机，严禁静态木偶）。
    action:  'idle'（呼吸+抬手挥动） | 'walk'（4 帧真实跨步+摆臂+弹跳）
    emotion: 'neutral' | 'smile' | 'sad' | 'teary' | 'sing'
    facing:  1 (朝右) | -1 (朝左)
    """
    # 8-10 FPS 像素角色动画节拍
    anim_step = (frame_idx // 3) % 4
    breath_dy = -1 if ((frame_idx // 15) % 2 == 1) else 0
    walk_bob = -1 if (action == "walk" and anim_step in (1, 3)) else 0
    by = foot_y + (walk_bob if action == "walk" else breath_dy)

    # 1. 双腿（4 帧步态交替，绝不静态平移）
    leg_offsets = [(0, 0), (-2, 2), (0, 0), (2, -2)][anim_step] if action == "walk" else (0, 0)
    draw.rectangle([cx - 3 + leg_offsets[0], by - 6, cx - 1 + leg_offsets[0], by], fill=(42, 48, 72, 255))
    draw.rectangle([cx + 1 + leg_offsets[1], by - 6, cx + 3 + leg_offsets[1], by], fill=(42, 48, 72, 255))

    # 2. 躯干与摆臂/抬手微表演
    draw.rectangle([cx - 4, by - 14, cx + 4, by - 6], fill=(238, 232, 220, 255), outline=(28, 30, 42, 255))
    arm_swing = (-2 if anim_step == 1 else (2 if anim_step == 3 else 0)) if action == "walk" else 0
    if action == "idle" and (frame_idx // 20) % 2 == 1:
        # 站立抬手微动作
        draw.line([(cx + 4 * facing, by - 12), (cx + 7 * facing, by - 16)], fill=(238, 232, 220, 255), width=2)
    else:
        draw.line([(cx + 4 * facing, by - 12), (cx + (5 + arm_swing) * facing, by - 8)], fill=(238, 232, 220, 255), width=2)

    # 3. 头部与发梢微动
    head_y = by - 24
    hair_sway = 1 if ((frame_idx // 12) % 2 == 1) else 0
    draw.rectangle([cx - 6, head_y, cx + 6, head_y + 10], fill=(252, 224, 198, 255), outline=(28, 30, 42, 255))
    draw.rectangle([cx - 7, head_y - 2, cx + 7, head_y + 3], fill=(58, 42, 38, 255))
    draw.rectangle([cx - 7 - hair_sway, head_y + 2, cx - 5 - hair_sway, head_y + 9], fill=(58, 42, 38, 255))

    # 4. 眨眼周期（每 3 秒闭眼 4 帧）+ 情绪表情状态机
    is_blink = (frame_idx % 90) in (84, 85, 86, 87)
    ey = head_y + 5
    ex1, ex2 = cx - 3 + facing, cx + 2 + facing
    if is_blink or emotion == "smile":
        # 眯眼笑 / 眨眼横线
        draw.line([(ex1 - 1, ey), (ex1 + 1, ey)], fill=(28, 30, 42, 255))
        draw.line([(ex2 - 1, ey), (ex2 + 1, ey)], fill=(28, 30, 42, 255))
    else:
        draw.rectangle([ex1, ey - 1, ex1 + 1, ey + 1], fill=(28, 30, 42, 255))
        draw.rectangle([ex2, ey - 1, ex2 + 1, ey + 1], fill=(28, 30, 42, 255))
        if emotion == "teary":
            # 眼角高光与滑落泪珠
            tear_dy = (frame_idx // 6) % 4
            draw.point((ex2 + 1, ey + 2 + tear_dy), fill=(155, 220, 255, 255))

    # 腮红
    draw.point((ex1 - 1, ey + 2), fill=(244, 152, 156, 220))
    draw.point((ex2 + 2, ey + 2), fill=(244, 152, 156, 220))

    # 嘴型随情绪变化
    my = head_y + 8
    mx = cx + facing
    if emotion == "smile":
        draw.line([(mx - 1, my), (mx + 1, my)], fill=(196, 86, 92, 255))
    elif emotion == "sad" or emotion == "teary":
        draw.point((mx, my), fill=(120, 74, 82, 255))
    elif emotion == "sing":
        mouth_open = 1 if ((frame_idx // 5) % 2 == 0) else 0
        draw.rectangle([mx - 1, my - mouth_open, mx + 1, my + 1], fill=(182, 76, 88, 255))
    else:
        draw.point((mx, my), fill=(168, 94, 96, 255))


def render_frame(
    shot_id: str,
    frame_idx: int,
    total_frames: int,
    grid_w: int,
    grid_h: int,
    scale: int,
    camera_move: str,
    textless: bool,
    lyric_text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    use_foreground: bool = False,
) -> np.ndarray:
    """
    核心单帧渲染入口（此处仅为占位骨架，实际项目请按 style_bible.md 原创绘制场景与角色）。
    注意：use_foreground 默认 False，L3 前景遮挡仅在需要纵深或掠过转场的镜头按需开启，绝非每镜必加！
    """
    p = frame_idx / max(1, total_frames - 1)
    t = frame_idx / FPS
    cam_x, cam_y, zoom = compute_camera(camera_move, p, t)

    # 四周留出超采样边距，确保 1.55x 视差平移在 zoom=1.0 时也不露黑边
    pad_x, pad_y = 24, 16
    layer_w, layer_h = grid_w + pad_x * 2, grid_h + pad_y * 2

    # L0: 天光渐变（示例占位，请替换为本歌专属色板与云层/星海）
    l0 = Image.new("RGBA", (layer_w, layer_h), (24, 34, 58, 255))
    d0 = ImageDraw.Draw(l0)
    for y in range(layer_h):
        k = y / max(1, layer_h - 1)
        r = int(28 + 38 * k)
        g = int(42 + 46 * k)
        b = int(76 + 52 * k)
        d0.line([(0, y), (layer_w, y)], fill=(r, g, b, 255))

    # L1: 远景建筑轮廓
    l1 = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))
    d1 = ImageDraw.Draw(l1)
    rng_bg = seeded_rng(shot_id, 0, 101)
    x_cur = 0
    while x_cur < layer_w:
        bw = int(rng_bg.integers(14, 30))
        bh = int(rng_bg.integers(32, 80))
        d1.rectangle([x_cur, layer_h - pad_y - bh - 24, x_cur + bw - 2, layer_h - pad_y - 24], fill=(22, 30, 50, 255))
        x_cur += bw

    # L2: 中景主舞台（地面 + 动态表情/动作角色示例）
    l2 = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))
    d2 = ImageDraw.Draw(l2)
    d2.rectangle([0, layer_h - pad_y - 32, layer_w, layer_h], fill=(38, 48, 72, 255))
    # 示例：前半段平静行走，后半段停步微笑（演示镜内动作与表情实时切换）
    char_action = "walk" if p < 0.6 else "idle"
    char_emotion = "neutral" if p < 0.6 else "smile"
    char_x = pad_x + int(grid_w * (0.38 + 0.14 * min(1.0, p / 0.6)))
    draw_animated_character(d2, char_x, layer_h - pad_y - 30, frame_idx, action=char_action, emotion=char_emotion, facing=1)

    canvas = Image.new("RGBA", (OUT_W, OUT_H), (16, 21, 34, 255))
    composite_pixel_layer(canvas, l0, scale, cam_x * 0.15, cam_y * 0.15, zoom)
    composite_pixel_layer(canvas, l1, scale, cam_x * 0.45, cam_y * 0.45, zoom)
    composite_pixel_layer(canvas, l2, scale, cam_x * 1.00, cam_y * 1.00, zoom)

    # L3: 近景遮挡（按需开启，绝不每镜硬加！）
    if use_foreground:
        l3 = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))
        d3 = ImageDraw.Draw(l3)
        d3.ellipse([pad_x - 14, layer_h - pad_y - 54, pad_x + 28, layer_h - pad_y + 12], fill=(16, 24, 38, 210))
        composite_pixel_layer(canvas, l3, scale, cam_x * 1.55, cam_y * 1.55, zoom, blur_radius=2.6)

    # L4: 高清微光粒子（确定性伪随机）
    glow = Image.new("RGBA", (OUT_W, OUT_H), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow)
    rng_p = seeded_rng(shot_id, 0, 999)
    for i in range(18):
        px = (float(rng_p.random()) * OUT_W + t * (18 + (i % 5) * 6)) % OUT_W
        py = (float(rng_p.random()) * (OUT_H * 0.78) + math.sin(t * 2.0 + i) * 10) % OUT_H
        rad = 3 + (i % 3)
        dg.ellipse([px - rad, py - rad, px + rad, py + rad], fill=(255, 224, 156, 110))
    canvas.alpha_composite(glow)

    # 同源字幕绘制（textless=True 时跳过）
    if not textless and lyric_text:
        d_sub = ImageDraw.Draw(canvas)
        draw_outlined_text(d_sub, (OUT_W // 2, OUT_H - 96), lyric_text, font, fill=(255, 253, 245, 255))

    return np.asarray(canvas.convert("RGB"), dtype=np.uint8)


def main() -> int:
    parser = argparse.ArgumentParser(description="Python 纯代码 2.5D 像素渲染骨架")
    parser.add_argument("-o", "--output", type=Path, required=True, help="输出 MP4 路径")
    parser.add_argument("--shot-id", type=str, default="shot_001", help="镜头 ID（用于确定性伪随机种子）")
    parser.add_argument("--duration", type=float, default=3.0, help="时长秒数（默认 3.0）")
    parser.add_argument("--grid", choices=["640x360", "480x270", "320x180"], default="640x360", help="原生逻辑画布分辨率")
    parser.add_argument("--camera-move", type=str, default="slow_zoom_in", help="标准运镜枚举名")
    parser.add_argument("--textless", action="store_true", help="隐藏字幕与片头文字（用于独立无字分镜）")
    parser.add_argument("--lyric", type=str, default="", help="示例单句字幕文本")
    parser.add_argument("--font", type=Path, default=None, help="开源可商用中文字体路径（.ttf/.otf）")
    parser.add_argument("--crf", type=int, default=22, help="H.264 CRF（默认 22）")
    args = parser.parse_args()

    print(
        "[WARN] 这是管线验证样张，不是可交付画面：内置示例构图（渐变天空+剪影楼群+孤立主角）"
        "恰为 SKILL.md 2.1 禁止的空旷简陋画面。真实分镜请重写 draw_* 图层。",
        file=sys.stderr,
    )

    grid_w, grid_h = {
        "640x360": (640, 360),
        "480x270": (480, 270),
        "320x180": (320, 180),
    }[args.grid]
    scale = OUT_W // grid_w
    total_frames = max(1, int(round(args.duration * FPS)))

    font = (
        ImageFont.truetype(str(args.font), 80)
        if args.font and args.font.exists()
        else ImageFont.load_default()
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{OUT_W}x{OUT_H}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        str(args.crf),
        "-tune",
        "animation",
        "-movflags",
        "+faststart",
        str(args.output),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    broken_pipe = False
    try:
        for f_idx in range(total_frames):
            rgb = render_frame(
                args.shot_id,
                f_idx,
                total_frames,
                grid_w,
                grid_h,
                scale,
                args.camera_move,
                args.textless,
                args.lyric,
                font,
            )
            try:
                proc.stdin.write(rgb.tobytes())
            except BrokenPipeError:
                broken_pipe = True
                break
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        ret = proc.wait()

    if ret != 0 or broken_pipe:
        print(f"[ERROR] ffmpeg 管道编码失败，退出码 {ret}\n{stderr_out}", file=sys.stderr)
        return ret or 1
    print(f"[OK] Python 像素渲染完成: {args.output} ({total_frames} 帧 @ {FPS}fps, {args.grid} x{scale})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
