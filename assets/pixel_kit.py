#!/usr/bin/env python3
"""
纯代码 2.5D 像素绘制基础组件库（不绑定画风与色板）。

提供能力：
1. 三阶色板生成（高光/主色/阴影）与透明精灵 1px 外轮廓后处理（不污染内部子层）；
2. 4x4 Bayer 有序抖动渐变与像素溶解转场（替代粗棋盘噪点）；
3. 2.5–3 头身 Q 版像素小人动作循环（idle/walk/run/wave/reach/sit）与动态表情状态机（含眨眼周期）；
4. 人物头顶对话气泡、幻想云朵气泡（含内部小剧场回调）与 RPG 选项框/状态签组件；
5. 底部字幕安全区坐标换算、调试线叠加与字体加载/缺字检查工具。

设计红线：
- 零硬编码单一歌曲配色：所有角色/UI 配色均通过 palette 参数注入；
- 零无种子随机：仅提供确定性 seeded_rng(shot_id, frame, element_id)；
- 严守 1:1 逻辑像素网格：所有绘制均在逻辑像素画布上进行，再统一整数倍最近邻放大。
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# 4x4 有序 Bayer 抖动矩阵（归一化到 [0, 1)）
BAYER_4X4 = (
    np.array(
        [
            [0, 8, 2, 10],
            [12, 4, 14, 6],
            [3, 11, 1, 9],
            [15, 7, 13, 5],
        ],
        dtype=np.float32,
    )
    / 16.0
)

SUBTITLE_SAFEZONE_RATIO = 0.18


def seeded_rng(shot_id: str, frame: int, element_id: int = 0) -> np.random.Generator:
    """确定性伪随机生成器，确保同一镜同一帧多次渲染 100% 一致。"""
    raw = f"{shot_id}|{frame}|{_safe_int(element_id)}".encode("utf-8")
    seed = int.from_bytes(hashlib.blake2b(raw, digest_size=8).digest(), "little")
    return np.random.default_rng(seed)


def _safe_int(v: int | str) -> str:
    return str(v)


def clamp01(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


def ease_in_out(p: float) -> float:
    p = clamp01(p)
    return 3.0 * p * p - 2.0 * p * p * p


def ease_out(p: float) -> float:
    p = clamp01(p)
    return 1.0 - (1.0 - p) ** 2


def ease_in(p: float) -> float:
    p = clamp01(p)
    return p * p


# ============================================================================
# 1. 三阶色板与 1px 外轮廓后处理
# ============================================================================


def _clamp_rgb(rgb: Sequence[int]) -> tuple[int, int, int, int]:
    r = max(0, min(255, int(rgb[0])))
    g = max(0, min(255, int(rgb[1])))
    b = max(0, min(255, int(rgb[2])))
    a = max(0, min(255, int(rgb[3]))) if len(rgb) >= 4 else 255
    return (r, g, b, a)


def make_three_tone(
    base_rgb: tuple[int, int, int] | tuple[int, int, int, int],
    hi_shift: int = 24,
    sh_shift: int = 30,
) -> dict[str, tuple[int, int, int, int]]:
    """由主色自动生成 [高光, 主色, 阴影] 三阶立体光影色（轻微冷暖偏移避免发灰）。"""
    r, g, b, a = _clamp_rgb(base_rgb)
    hi = _clamp_rgb((r + hi_shift, g + int(hi_shift * 0.92), b + int(hi_shift * 0.72), a))
    sh = _clamp_rgb((r - int(sh_shift * 1.05), g - sh_shift, b - int(sh_shift * 0.68), a))
    return {"hi": hi, "base": (r, g, b, a), "sh": sh}


@dataclass
class ChibiPalette:
    """Q 版角色可配置色板（不绑定固定题材，由每首歌的 style_bible 注入）。"""

    outline: tuple[int, int, int, int]
    skin: dict[str, tuple[int, int, int, int]]
    hair: dict[str, tuple[int, int, int, int]]
    top: dict[str, tuple[int, int, int, int]]
    bottom: dict[str, tuple[int, int, int, int]]
    shoe: tuple[int, int, int, int]
    blush: tuple[int, int, int, int]
    eye: tuple[int, int, int, int]
    mouth: tuple[int, int, int, int]
    tear: tuple[int, int, int, int] = (156, 222, 255, 235)
    accent: tuple[int, int, int, int] | None = None


def make_chibi_palette(
    *,
    outline: tuple[int, int, int] = (28, 30, 44),
    skin: tuple[int, int, int] = (252, 222, 196),
    hair: tuple[int, int, int] = (62, 46, 44),
    top: tuple[int, int, int] = (236, 232, 224),
    bottom: tuple[int, int, int] = (54, 66, 94),
    shoe: tuple[int, int, int] = (38, 42, 58),
    blush: tuple[int, int, int, int] = (244, 152, 158, 210),
    eye: tuple[int, int, int] = (28, 30, 44),
    mouth: tuple[int, int, int] = (186, 86, 94),
    accent: tuple[int, int, int] | None = None,
) -> ChibiPalette:
    """便捷构造三阶立体色板；所有字段均可按歌曲色板自由覆盖。"""
    return ChibiPalette(
        outline=_clamp_rgb(outline),
        skin=make_three_tone(skin, hi_shift=14, sh_shift=22),
        hair=make_three_tone(hair, hi_shift=22, sh_shift=20),
        top=make_three_tone(top, hi_shift=18, sh_shift=28),
        bottom=make_three_tone(bottom, hi_shift=18, sh_shift=22),
        shoe=_clamp_rgb(shoe),
        blush=_clamp_rgb(blush),
        eye=_clamp_rgb(eye),
        mouth=_clamp_rgb(mouth),
        accent=_clamp_rgb(accent) if accent is not None else None,
    )


def apply_1px_outline(
    sprite: Image.Image,
    outline_rgba: tuple[int, int, int, int] = (24, 26, 38, 255),
    connectivity: int = 4,
    pad: bool = False,
) -> Image.Image:
    """
    对透明背景 RGBA 像素精灵自动在外边缘添加 1px 轮廓，绝不向内部子层插入硬黑分割线。
    connectivity=4（默认，更干净的像素轮廓）或 8（含斜角）。
    """
    src = sprite.convert("RGBA")
    if pad:
        padded = Image.new("RGBA", (src.width + 2, src.height + 2), (0, 0, 0, 0))
        padded.paste(src, (1, 1))
        src = padded

    arr = np.asarray(src, dtype=np.uint8).copy()
    alpha = arr[:, :, 3] > 0
    if not np.any(alpha):
        return Image.fromarray(arr, mode="RGBA")

    h, w = alpha.shape
    dilated = np.zeros_like(alpha)
    dilated[1:, :] |= alpha[:-1, :]
    dilated[:-1, :] |= alpha[1:, :]
    dilated[:, 1:] |= alpha[:, :-1]
    dilated[:, :-1] |= alpha[:, 1:]
    if connectivity == 8:
        dilated[1:, 1:] |= alpha[:-1, :-1]
        dilated[1:, :-1] |= alpha[:-1, 1:]
        dilated[:-1, 1:] |= alpha[1:, :-1]
        dilated[:-1, :-1] |= alpha[1:, 1:]

    edge_mask = dilated & (~alpha)
    arr[edge_mask] = np.array(_clamp_rgb(outline_rgba), dtype=np.uint8)
    return Image.fromarray(arr, mode="RGBA")


# ============================================================================
# 2. 4x4 Bayer 有序抖动渐变与溶解
# ============================================================================


def bayer_gradient_fill(
    size: tuple[int, int],
    start_rgba: tuple[int, int, int, int],
    end_rgba: tuple[int, int, int, int],
    vertical: bool = True,
    levels: int = 6,
) -> Image.Image:
    """生成带 4x4 Bayer 有序像素抖动的台阶渐变，避免粗糙条带与脏棋盘格。"""
    w, h = int(size[0]), int(size[1])
    if vertical:
        t = np.linspace(0.0, 1.0, max(1, h), dtype=np.float32)[:, None]
        t = np.broadcast_to(t, (h, w))
    else:
        t = np.linspace(0.0, 1.0, max(1, w), dtype=np.float32)[None, :]
        t = np.broadcast_to(t, (h, w))

    steps = max(2, int(levels))
    scaled = t * (steps - 1)
    idx_low = np.floor(scaled).astype(np.int32)
    frac = scaled - idx_low

    tile_y = (h + 3) // 4
    tile_x = (w + 3) // 4
    bayer = np.tile(BAYER_4X4, (tile_y, tile_x))[:h, :w]

    pick_high = frac > bayer
    quant_t = np.clip((idx_low + pick_high.astype(np.int32)) / float(steps - 1), 0.0, 1.0)

    c0 = np.array(_clamp_rgb(start_rgba), dtype=np.float32)
    c1 = np.array(_clamp_rgb(end_rgba), dtype=np.float32)
    out = c0[None, None, :] * (1.0 - quant_t[:, :, None]) + c1[None, None, :] * quant_t[:, :, None]
    return Image.fromarray(np.clip(np.round(out), 0, 255).astype(np.uint8), mode="RGBA")


def bayer_dissolve(img_a: Image.Image, img_b: Image.Image, progress: float) -> Image.Image:
    """4x4 有序抖动像素溶解转场（dither_dissolve），progress ∈ [0, 1]。"""
    p = clamp01(progress)
    a = np.asarray(img_a.convert("RGBA"), dtype=np.uint8)
    b = np.asarray(img_b.convert("RGBA"), dtype=np.uint8)
    if a.shape != b.shape:
        raise ValueError(f"bayer_dissolve 尺寸不一致: {a.shape} vs {b.shape}")
    h, w, _ = a.shape
    bayer = np.tile(BAYER_4X4, ((h + 3) // 4, (w + 3) // 4))[:h, :w]
    mask_b = p > bayer
    out = np.where(mask_b[:, :, None], b, a)
    return Image.fromarray(out, mode="RGBA")


# ============================================================================
# 3. 2.5-3 头身 Q 版像素小人（动作循环 + 动态表情 + 1px 外轮廓）
# ============================================================================


def render_chibi_sprite(
    frame_idx: int,
    palette: ChibiPalette,
    *,
    action: str = "idle",
    emotion: str = "neutral",
    facing: int = 1,
    fps: int = 30,
    blink_offset: int = 0,
    prop_fn: Callable[[ImageDraw.ImageDraw, int, int, int, int], None] | None = None,
) -> tuple[Image.Image, tuple[int, int]]:
    """
    渲染单帧 Q 版像素小人透明精灵，返回 (sprite_rgba, (anchor_x, anchor_foot_y))。
    画布尺寸固定 36x42 逻辑像素，内容居中脚底落在 (18, 39)，最后统一外加 1px 轮廓。

    action:  'idle' | 'walk' | 'run' | 'wave' | 'reach' | 'sit'
    emotion: 'neutral' | 'smile' | 'squint_smile' | 'sad' | 'teary' | 'surprised' | 'sing' | 'closed'
    facing:  1 (朝右) | -1 (朝左)
    prop_fn: 可选手持道具回调 prop_fn(draw, hand_x, hand_y, facing, frame_idx)
    """
    facing = -1 if facing < 0 else 1
    spr_w, spr_h = 36, 42
    anchor_x, foot_y = 18, 39
    spr = Image.new("RGBA", (spr_w, spr_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(spr)

    # 8–10 FPS 量化动画节拍
    step_div = max(1, round(fps / 10))
    anim_step = (frame_idx // step_div) % 6
    walk_step = (frame_idx // max(1, round(fps / 9))) % 4
    breath_dy = -1 if ((frame_idx // max(1, round(fps * 0.55))) % 2 == 1) else 0

    bob = 0
    lean_x = 0
    if action == "walk":
        bob = -1 if walk_step in (1, 3) else 0
    elif action == "run":
        bob = -1 if (anim_step % 3 == 1) else 0
        lean_x = facing
    elif action == "sit":
        bob = 4
    else:
        bob = breath_dy

    by = foot_y + bob
    cx = anchor_x + lean_x

    # 1. 双腿与鞋履（walk 4 帧 / run 6 帧真实跨步，严禁静态平移）
    if action == "sit":
        swing = 1 if ((frame_idx // max(1, round(fps * 0.45))) % 2 == 1) else 0
        d.rectangle([cx - 3, by - 5, cx - 1, by - 2 + swing], fill=palette.bottom["base"])
        d.rectangle([cx + 1, by - 5, cx + 3, by - 2 - swing], fill=palette.bottom["sh"])
        d.rectangle([cx - 3 + facing, by - 2 + swing, cx - 1 + facing, by - 1 + swing], fill=palette.shoe)
        d.rectangle([cx + 1 + facing, by - 2 - swing, cx + 3 + facing, by - 1 - swing], fill=palette.shoe)
    else:
        if action == "walk":
            l_dx, r_dx = [(0, 0), (-2, 2), (0, 0), (2, -2)][walk_step]
            l_up, r_up = [(0, 0), (1, 0), (0, 0), (0, 1)][walk_step]
        elif action == "run":
            l_dx, r_dx = [(-3, 3), (-1, 1), (2, -2), (3, -3), (1, -1), (-2, 2)][anim_step]
            l_up, r_up = [(1, 0), (0, 1), (0, 1), (0, 1), (1, 0), (1, 0)][anim_step]
        else:
            l_dx, r_dx = (0, 0)
            l_up, r_up = (0, 0)

        # 后腿略暗，体现前后层次
        d.rectangle([cx - 3 + l_dx, by - 7 - l_up, cx - 1 + l_dx, by - 2 - l_up], fill=palette.bottom["sh"])
        d.rectangle([cx - 3 + l_dx, by - 1 - l_up, cx - 1 + l_dx + facing, by - l_up], fill=palette.shoe)
        d.rectangle([cx + 1 + r_dx, by - 7 - r_up, cx + 3 + r_dx, by - 2 - r_up], fill=palette.bottom["base"])
        d.rectangle([cx + 1 + r_dx, by - 1 - r_up, cx + 3 + r_dx + facing, by - r_up], fill=palette.shoe)

    # 2. 躯干上衣（三阶立体光影：左侧高光 / 主色 / 右侧及下摆阴影）
    torso_top = by - 16
    torso_bot = by - 7
    d.rectangle([cx - 4, torso_top, cx + 4, torso_bot], fill=palette.top["base"])
    d.line([(cx - 4, torso_top), (cx - 4, torso_bot - 1)], fill=palette.top["hi"])
    d.line([(cx - 4, torso_bot), (cx + 4, torso_bot)], fill=palette.top["sh"])
    d.line([(cx + 4, torso_top + 1), (cx + 4, torso_bot)], fill=palette.top["sh"])
    if palette.accent is not None:
        # 领口/围巾/纽扣细节
        d.rectangle([cx - 1, torso_top, cx + 1, torso_top + 2], fill=palette.accent)

    # 3. 双臂微表演（严格随 facing 与 action 变化）
    arm_phase = (frame_idx // max(1, round(fps * 0.4))) % 4
    hand_x = cx + 6 * facing
    hand_y = torso_top + 5
    if action == "wave":
        wave_dy = -2 if (arm_phase % 2 == 0) else 0
        d.line([(cx + 4 * facing, torso_top + 2), (cx + 7 * facing, torso_top - 3 + wave_dy)], fill=palette.top["hi"], width=2)
        hand_x, hand_y = cx + 7 * facing, torso_top - 4 + wave_dy
        d.point((hand_x, hand_y), fill=palette.skin["base"])
        d.line([(cx - 4 * facing, torso_top + 2), (cx - 5 * facing, torso_top + 6)], fill=palette.top["sh"], width=2)
    elif action == "reach":
        d.line([(cx + 4 * facing, torso_top + 2), (cx + 9 * facing, torso_top - 1)], fill=palette.top["hi"], width=2)
        hand_x, hand_y = cx + 10 * facing, torso_top - 1
        d.point((hand_x, hand_y), fill=palette.skin["base"])
        d.line([(cx - 4 * facing, torso_top + 2), (cx - 5 * facing, torso_top + 6)], fill=palette.top["sh"], width=2)
    elif action in ("walk", "run"):
        swing_f = [-2, 0, 2, 0][walk_step] if action == "walk" else [-3, -1, 2, 3, 1, -2][anim_step]
        d.line([(cx - 4 * facing, torso_top + 2), (cx - (4 + swing_f) * facing, torso_top + 7)], fill=palette.top["sh"], width=2)
        d.line([(cx + 4 * facing, torso_top + 2), (cx + (4 - swing_f) * facing, torso_top + 7)], fill=palette.top["base"], width=2)
        hand_x, hand_y = cx + (4 - swing_f) * facing, torso_top + 7
    else:
        # idle / sit 也有温和呼吸+抬手动作，绝不完全僵死
        lift = -2 if arm_phase == 2 else 0
        d.line([(cx - 4 * facing, torso_top + 2), (cx - 5 * facing, torso_top + 6)], fill=palette.top["sh"], width=2)
        d.line([(cx + 4 * facing, torso_top + 2), (cx + 6 * facing, torso_top + 5 + lift)], fill=palette.top["base"], width=2)
        hand_x, hand_y = cx + 6 * facing, torso_top + 5 + lift
        d.point((hand_x, hand_y), fill=palette.skin["base"])

    # 4. 头部与发梢微动（2.6 头身大头比例）
    head_top = torso_top - 13
    hair_sway = 1 if ((frame_idx // max(1, round(fps * 0.35))) % 2 == 1) else 0
    # 脸部轮廓圆角矩形
    d.rectangle([cx - 6, head_top + 1, cx + 6, head_top + 12], fill=palette.skin["base"])
    d.rectangle([cx - 5, head_top, cx + 5, head_top + 13], fill=palette.skin["base"])
    d.line([(cx - 5, head_top + 12), (cx + 5, head_top + 12)], fill=palette.skin["sh"])

    # 头发与刘海（三阶光影 + 侧鬓发飘动）
    d.rectangle([cx - 7, head_top - 2, cx + 7, head_top + 3], fill=palette.hair["base"])
    d.rectangle([cx - 5, head_top - 3, cx + 5, head_top - 2], fill=palette.hair["hi"])
    d.line([(cx - 4, head_top), (cx + 2, head_top)], fill=palette.hair["hi"])
    # 侧鬓与发梢微动
    back_side = cx - 7 * facing
    front_side = cx + 6 * facing
    d.rectangle([min(back_side, back_side - facing), head_top + 1, max(back_side, back_side - facing), head_top + 9 + hair_sway], fill=palette.hair["sh"])
    d.line([(front_side, head_top + 1), (front_side, head_top + 5)], fill=palette.hair["base"])

    # 5. 眨眼周期（每 ~3.0s 闭眼 3–4 帧）+ 情绪表情状态机
    blink_period = max(30, int(round(fps * 3.0)))
    blink_pos = (frame_idx + blink_offset) % blink_period
    is_blink = blink_pos >= (blink_period - max(2, round(fps * 0.12)))

    ey = head_top + 7
    ex1, ex2 = cx - 3 + facing, cx + 2 + facing
    if is_blink or emotion in ("closed", "squint_smile"):
        if emotion == "squint_smile" and not is_blink:
            # 开心弯弯眼 ^ ^
            for ex in (ex1, ex2):
                d.point((ex - 1, ey), fill=palette.eye)
                d.point((ex, ey - 1), fill=palette.eye)
                d.point((ex + 1, ey), fill=palette.eye)
        else:
            d.line([(ex1 - 1, ey), (ex1 + 1, ey)], fill=palette.eye)
            d.line([(ex2 - 1, ey), (ex2 + 1, ey)], fill=palette.eye)
    elif emotion == "surprised":
        for ex in (ex1, ex2):
            d.rectangle([ex, ey - 2, ex + 1, ey + 1], fill=palette.eye)
            d.point((ex, ey - 2), fill=(255, 255, 255, 230))
    else:
        for ex in (ex1, ex2):
            d.rectangle([ex, ey - 1, ex + 1, ey + 1], fill=palette.eye)
            d.point((ex, ey - 1), fill=(255, 255, 255, 220))
        if emotion == "sad":
            d.point((ex1 - 1, ey - 2), fill=palette.hair["sh"])
            d.point((ex2 + 2, ey - 2), fill=palette.hair["sh"])
        elif emotion == "teary":
            tear_dy = (frame_idx // max(1, round(fps * 0.18))) % 4
            d.point((ex1, ey + 2), fill=palette.tear)
            d.point((ex2 + 1, ey + 2 + tear_dy), fill=palette.tear)

    # 腮红
    d.point((ex1 - 1, ey + 2), fill=palette.blush)
    d.point((ex2 + 2, ey + 2), fill=palette.blush)

    # 嘴型状态机
    my = head_top + 10
    mx = cx + facing
    if emotion in ("smile", "squint_smile"):
        d.line([(mx - 1, my), (mx + 1, my)], fill=palette.mouth)
        d.point((mx - 1, my - 1), fill=palette.mouth)
        d.point((mx + 1, my - 1), fill=palette.mouth)
    elif emotion in ("sad", "teary"):
        d.line([(mx - 1, my + 1), (mx + 1, my + 1)], fill=palette.mouth)
        d.point((mx, my), fill=palette.mouth)
    elif emotion == "surprised":
        d.rectangle([mx, my - 1, mx + 1, my + 1], fill=palette.mouth)
    elif emotion == "sing":
        open_mouth = (frame_idx // max(1, round(fps * 0.16))) % 2 == 0
        if open_mouth:
            d.rectangle([mx - 1, my - 1, mx + 1, my + 1], fill=palette.mouth)
        else:
            d.line([(mx - 1, my), (mx + 1, my)], fill=palette.mouth)
    else:
        d.point((mx, my), fill=palette.mouth)

    # 可选手持道具
    if prop_fn is not None:
        prop_fn(d, hand_x, hand_y, facing, frame_idx)

    # 统一在最外圈加 1px 锐利像素轮廓，内部保持三阶立体光影
    outlined = apply_1px_outline(spr, outline_rgba=palette.outline, connectivity=4)
    return outlined, (anchor_x, foot_y)


def composite_chibi_on_layer(
    layer_px: Image.Image,
    foot_xy: tuple[int, int],
    frame_idx: int,
    palette: ChibiPalette,
    **kwargs,
) -> tuple[int, int]:
    """将 Q 版角色精灵按脚底锚点贴合到逻辑像素层上，返回角色头顶中心坐标（供气泡锚定）。"""
    spr, (ax, ay) = render_chibi_sprite(frame_idx, palette, **kwargs)
    ox = int(round(foot_xy[0] - ax))
    oy = int(round(foot_xy[1] - ay))
    layer_px.alpha_composite(spr, dest=(ox, oy))
    return (int(round(foot_xy[0])), oy + 4)


# ============================================================================
# 4. 像素对话气泡、幻想云朵气泡与 RPG UI 组件（自动避让字幕安全区）
# ============================================================================


def get_safezone_bounds(grid_w: int, grid_h: int, out_w: int = 1920, out_h: int = 1080) -> dict[str, int]:
    """返回底部字幕安全区（约 18% 高度）的逻辑像素与高清像素边界。"""
    safe_px_top = int(math.floor(grid_h * (1.0 - SUBTITLE_SAFEZONE_RATIO)))
    safe_hd_top = int(math.floor(safe_px_top * out_h / grid_h))
    return {
        "safe_px_top": safe_px_top,
        "safe_hd_top": safe_hd_top,
        "safe_px_margin_x": max(8, int(round(grid_w * 0.03))),
    }


def draw_safezone_debug(hd_canvas: Image.Image, grid_w: int = 640, grid_h: int = 360) -> None:
    """开发期在 1080p 画布上绘制字幕安全区辅助线（交付版切勿开启）。"""
    bounds = get_safezone_bounds(grid_w, grid_h, hd_canvas.width, hd_canvas.height)
    y = bounds["safe_hd_top"]
    d = ImageDraw.Draw(hd_canvas)
    d.line([(0, y), (hd_canvas.width, y)], fill=(255, 92, 92, 180), width=2)


def draw_speech_bubble_hd(
    hd_canvas: Image.Image,
    head_xy_hd: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    *,
    bg_rgba: tuple[int, int, int, int] = (252, 249, 240, 242),
    border_rgba: tuple[int, int, int, int] = (28, 32, 46, 255),
    text_rgba: tuple[int, int, int, int] = (28, 32, 46, 255),
    pixel_step: int = 3,
) -> tuple[int, int, int, int]:
    """
    在人物头顶绘制像素风格短句对话气泡（字号应明显小于主歌词，且自动避让字幕安全区与画幅左右边界）。
    pixel_step=4（针对 480x270 ×4）或 6（针对 320x180 ×6）保持切角与边框颗粒与画面 1:1 统一。
    """
    d = ImageDraw.Draw(hd_canvas)
    bbox = d.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x = pixel_step * 4
    pad_y = pixel_step * 3
    bw = ((tw + pad_x * 2 + pixel_step - 1) // pixel_step) * pixel_step
    bh = ((th + pad_y * 2 + pixel_step - 1) // pixel_step) * pixel_step

    safe_top = get_safezone_bounds(640, 360, hd_canvas.width, hd_canvas.height)["safe_hd_top"]
    margin = pixel_step * 4
    bx = max(margin, min(hd_canvas.width - bw - margin, int(round((head_xy_hd[0] - bw // 2) / pixel_step)) * pixel_step))
    by = max(margin, min(safe_top - bh - pixel_step * 6, int(round((head_xy_hd[1] - bh - pixel_step * 5) / pixel_step)) * pixel_step))

    # 像素切角气泡主体 + 1px（逻辑像素）边框
    p = pixel_step
    # 投影
    d.rectangle([bx + p, by + p, bx + bw + p, by + bh + p], fill=(16, 20, 32, 72))
    # 背景与边框
    d.rectangle([bx, by, bx + bw, by + bh], fill=bg_rgba, outline=border_rgba, width=p)
    # 指向小尖角
    tip_x = max(bx + p * 3, min(bx + bw - p * 4, int(head_xy_hd[0])))
    d.polygon([(tip_x - p * 2, by + bh), (tip_x + p * 2, by + bh), (tip_x, by + bh + p * 3)], fill=bg_rgba)
    d.line([(tip_x - p * 2, by + bh), (tip_x, by + bh + p * 3), (tip_x + p * 2, by + bh)], fill=border_rgba, width=p)

    tx = bx + (bw - tw) // 2 - bbox[0]
    ty = by + (bh - th) // 2 - bbox[1]
    d.text((tx, ty), text, font=font, fill=text_rgba)
    return (bx, by, bx + bw, by + bh)


def draw_thought_cloud_px(
    layer_px: Image.Image,
    center_xy: tuple[int, int],
    box_size: tuple[int, int],
    *,
    bg_rgba: tuple[int, int, int, int] = (250, 248, 242, 238),
    outline_rgba: tuple[int, int, int, int] = (32, 36, 52, 255),
    tail_toward_xy: tuple[int, int] | None = None,
    draw_inner_fn: Callable[[Image.Image, ImageDraw.ImageDraw], None] | None = None,
) -> None:
    """
    在逻辑像素层绘制蓬松像素幻想云朵气泡，可选传入 draw_inner_fn 在云朵内部画迷你小剧场。
    """
    w, h = int(box_size[0]), int(box_size[1])
    pad = 8
    spr = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(spr)

    # 多圆叠出像素云朵外轮廓
    cx, cy = pad + w // 2, pad + h // 2
    d.rectangle([pad + 4, pad + 3, pad + w - 4, pad + h - 3], fill=bg_rgba)
    bumps = [
        (pad + 2, pad + 2, pad + w // 2 + 2, pad + h - 2),
        (pad + w // 2 - 2, pad + 2, pad + w - 2, pad + h - 2),
        (cx - w // 4, pad, cx + w // 4, pad + h // 2 + 4),
        (cx - w // 4, pad + h // 2 - 4, cx + w // 4, pad + h),
    ]
    for box in bumps:
        d.ellipse(box, fill=bg_rgba)

    if draw_inner_fn is not None:
        inner = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        inner_d = ImageDraw.Draw(inner)
        draw_inner_fn(inner, inner_d)
        spr.alpha_composite(inner, dest=(pad, pad))

    spr = apply_1px_outline(spr, outline_rgba=outline_rgba, connectivity=4)
    ox = int(round(center_xy[0] - (w // 2 + pad)))
    oy = int(round(center_xy[1] - (h // 2 + pad)))
    layer_px.alpha_composite(spr, dest=(ox, oy))

    # 导引小云泡
    if tail_toward_xy is not None:
        d_layer = ImageDraw.Draw(layer_px)
        sx, sy = center_xy[0], oy + pad + h
        tx, ty = tail_toward_xy
        for frac, rad in ((0.35, 3), (0.68, 2)):
            bx = int(round(sx + (tx - sx) * frac))
            by = int(round(sy + (ty - sy) * frac))
            d_layer.ellipse([bx - rad, by - rad, bx + rad, by + rad], fill=bg_rgba, outline=outline_rgba)


def draw_rpg_menu_hd(
    hd_canvas: Image.Image,
    top_left_hd: tuple[int, int],
    options: Sequence[str],
    active_idx: int,
    frame_idx: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    *,
    title: str = "",
    bg_rgba: tuple[int, int, int, int] = (20, 26, 44, 224),
    border_rgba: tuple[int, int, int, int] = (232, 224, 198, 255),
    text_rgba: tuple[int, int, int, int] = (244, 242, 236, 255),
    active_rgba: tuple[int, int, int, int] = (255, 220, 128, 255),
    pixel_step: int = 3,
) -> tuple[int, int, int, int]:
    """绘制 RPG 动作选项框（带闪烁 ▶ 光标，自动避让底部字幕安全区）。"""
    d = ImageDraw.Draw(hd_canvas)
    p = pixel_step
    line_h = max(p, math.ceil(max(34, int(getattr(font, "size", 26) * 1.45)) / p) * p)
    max_w = 0
    for opt in options:
        bb = d.textbbox((0, 0), f"▶ {opt}", font=font)
        max_w = max(max_w, bb[2] - bb[0])
    if title:
        bb = d.textbbox((0, 0), title, font=font)
        max_w = max(max_w, bb[2] - bb[0])

    bw = ((max_w + p * 12 + p - 1) // p) * p
    rows_count = len(options) + (1 if title else 0)
    bh = ((rows_count * line_h + p * 8 + p - 1) // p) * p

    safe_top = get_safezone_bounds(640, 360, hd_canvas.width, hd_canvas.height)["safe_hd_top"]
    bx = max(p * 4, min(hd_canvas.width - bw - p * 4, int(round(top_left_hd[0] / p)) * p))
    by = max(p * 4, min(safe_top - bh - p * 4, int(round(top_left_hd[1] / p)) * p))

    d.rectangle([bx, by, bx + bw, by + bh], fill=bg_rgba, outline=border_rgba, width=p)
    d.rectangle([bx + p * 2, by + p * 2, bx + bw - p * 2, by + bh - p * 2], outline=(255, 255, 255, 55), width=max(1, p // 2))

    cur_y = by + p * 4
    if title:
        d.text((bx + p * 5, cur_y), title, font=font, fill=border_rgba)
        cur_y += line_h

    blink_on = (frame_idx // 10) % 2 == 0
    for idx, opt in enumerate(options):
        is_active = idx == active_idx
        col = active_rgba if is_active else text_rgba
        prefix = "▶ " if (is_active and blink_on) else "  "
        d.text((bx + p * 5, cur_y), f"{prefix}{opt}", font=font, fill=col)
        cur_y += line_h

    return (bx, by, bx + bw, by + bh)


# ============================================================================
# 5. 字体加载与缺字检测辅助
# ============================================================================


def load_font_safe(
    font_path: str | Path | None,
    size: int,
    fallback_paths: Iterable[str | Path] = (),
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """安全加载风格化中文字体，避免单路径缺失时直接中断；回落失败时打印警告。"""
    candidates: list[Path] = []
    if font_path:
        candidates.append(Path(font_path))
    for fb in fallback_paths:
        candidates.append(Path(fb))

    for p in candidates:
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except OSError:
                continue
    print(f"[WARN] 未找到可用字体文件 ({font_path})，暂时回落默认字体，禁止直接交付！", flush=True)
    return ImageFont.load_default()


def check_text_glyphs(font_path: str | Path, text: str) -> list[str]:
    """若已安装 fontTools，返回给定文本在指定字体中缺失的字符列表。"""
    p = Path(font_path)
    if not p.exists():
        raise FileNotFoundError(f"字体不存在: {p}")
    try:
        from fontTools.ttLib import TTFont  # type: ignore
    except ImportError:
        return []

    tt = TTFont(str(p), fontNumber=0)
    cmap: set[int] = set()
    for table in tt["cmap"].tables:
        if table.isUnicode():
            cmap.update(table.cmap.keys())
    return sorted({ch for ch in text if not ch.isspace() and ord(ch) not in cmap})
