/**
 * 纯代码 2.5D 像素绘制基础组件库（HTML5 Canvas 版，不绑定画风与色板）。
 * 可通过 <script src="pixel_kit.js"></script> 引入，也可直接内联到 stage_25d_template.html 中使用。
 *
 * 暴露全局对象 window.PixelKit：
 * - seededRandom(shotId, frame, elementId)
 * - makeThreeTone / makeChibiPalette / apply1pxOutline
 * - drawBayerGradient
 * - drawChibiCharacter（2.5-3 头身 Q 版小人动作循环 + 表情状态机 + 眨眼周期）
 * - drawThoughtCloudPx / drawSpeechBubbleHD / drawRpgMenuHD
 * - getSafezoneBounds / drawSafezoneDebug
 */
(function (global) {
  "use strict";

  const BAYER_4X4 = [
    [0 / 16, 8 / 16, 2 / 16, 10 / 16],
    [12 / 16, 4 / 16, 14 / 16, 6 / 16],
    [3 / 16, 11 / 16, 1 / 16, 9 / 16],
    [15 / 16, 7 / 16, 13 / 16, 5 / 16],
  ];

  const SUBTITLE_SAFEZONE_RATIO = 0.18;

  function clamp01(v) {
    return Math.max(0, Math.min(1, v));
  }

  function easeInOut(p) {
    p = clamp01(p);
    return 3 * p * p - 2 * p * p * p;
  }

  function easeOut(p) {
    p = clamp01(p);
    return 1 - (1 - p) * (1 - p);
  }

  function easeIn(p) {
    p = clamp01(p);
    return p * p;
  }

  /** 确定性伪随机（严禁使用 Math.random()） */
  function seededRandom(shotId, frame, elementId = 0) {
    const key = `${shotId}|${frame}|${elementId}`;
    let h = 2166136261 >>> 0;
    for (let i = 0; i < key.length; i++) {
      h ^= key.charCodeAt(i);
      h = Math.imul(h, 16777619) >>> 0;
    }
    h += h << 13; h ^= h >>> 7;
    h += h << 3;  h ^= h >>> 17;
    h += h << 5;
    return (h >>> 0) / 4294967296;
  }

  function parseRgba(color) {
    if (Array.isArray(color)) {
      return [
        Math.max(0, Math.min(255, Math.round(color[0] ?? 0))),
        Math.max(0, Math.min(255, Math.round(color[1] ?? 0))),
        Math.max(0, Math.min(255, Math.round(color[2] ?? 0))),
        Math.max(0, Math.min(255, Math.round(color[3] ?? 255))),
      ];
    }
    if (typeof color === "string" && color.startsWith("#")) {
      const hex = color.slice(1);
      if (hex.length === 6 || hex.length === 8) {
        return [
          parseInt(hex.slice(0, 2), 16),
          parseInt(hex.slice(2, 4), 16),
          parseInt(hex.slice(4, 6), 16),
          hex.length === 8 ? parseInt(hex.slice(6, 8), 16) : 255,
        ];
      }
    }
    return [255, 255, 255, 255];
  }

  function rgbaCss(rgba) {
    const [r, g, b, a] = parseRgba(rgba);
    return `rgba(${r},${g},${b},${(a / 255).toFixed(3)})`;
  }

  function makeThreeTone(baseColor, hiShift = 24, shShift = 30) {
    const [r, g, b, a] = parseRgba(baseColor);
    const hi = parseRgba([r + hiShift, g + hiShift * 0.92, b + hiShift * 0.72, a]);
    const sh = parseRgba([r - shShift * 1.05, g - shShift, b - shShift * 0.68, a]);
    return { hi: rgbaCss(hi), base: rgbaCss([r, g, b, a]), sh: rgbaCss(sh) };
  }

  function makeChibiPalette(opts = {}) {
    return {
      outline: parseRgba(opts.outline ?? [28, 30, 44, 255]),
      skin: makeThreeTone(opts.skin ?? [252, 222, 196, 255], 14, 22),
      hair: makeThreeTone(opts.hair ?? [62, 46, 44, 255], 22, 20),
      top: makeThreeTone(opts.top ?? [236, 232, 224, 255], 18, 28),
      bottom: makeThreeTone(opts.bottom ?? [54, 66, 94, 255], 18, 22),
      shoe: rgbaCss(opts.shoe ?? [38, 42, 58, 255]),
      blush: rgbaCss(opts.blush ?? [244, 152, 158, 210]),
      eye: rgbaCss(opts.eye ?? [28, 30, 44, 255]),
      mouth: rgbaCss(opts.mouth ?? [186, 86, 94, 255]),
      tear: rgbaCss(opts.tear ?? [156, 222, 255, 235]),
      accent: opts.accent ? rgbaCss(opts.accent) : null,
    };
  }

  /** 对透明离屏 Canvas 外轮廓加 1px 描边（不污染内部子层） */
  function apply1pxOutline(ctx, width, height, outlineColor = [24, 26, 38, 255], connectivity = 4) {
    const img = ctx.getImageData(0, 0, width, height);
    const data = img.data;
    const srcAlpha = new Uint8Array(width * height);
    for (let i = 0; i < width * height; i++) {
      srcAlpha[i] = data[i * 4 + 3] > 0 ? 1 : 0;
    }
    const [or, og, ob, oa] = parseRgba(outlineColor);
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) {
        const idx = y * width + x;
        if (srcAlpha[idx]) continue;
        let hit =
          (x > 0 && srcAlpha[idx - 1]) ||
          (x < width - 1 && srcAlpha[idx + 1]) ||
          (y > 0 && srcAlpha[idx - width]) ||
          (y < height - 1 && srcAlpha[idx + width]);
        if (!hit && connectivity === 8) {
          hit =
            (x > 0 && y > 0 && srcAlpha[idx - width - 1]) ||
            (x < width - 1 && y > 0 && srcAlpha[idx - width + 1]) ||
            (x > 0 && y < height - 1 && srcAlpha[idx + width - 1]) ||
            (x < width - 1 && y < height - 1 && srcAlpha[idx + width + 1]);
        }
        if (hit) {
          const p = idx * 4;
          data[p] = or;
          data[p + 1] = og;
          data[p + 2] = ob;
          data[p + 3] = oa;
        }
      }
    }
    ctx.putImageData(img, 0, 0);
  }

  /** 4x4 有序 Bayer 抖动渐变填充（逻辑像素画布使用） */
  function drawBayerGradient(ctx, x, y, w, h, startColor, endColor, vertical = true, levels = 6) {
    const c0 = parseRgba(startColor);
    const c1 = parseRgba(endColor);
    const steps = Math.max(2, levels | 0);
    const xi = Math.round(x), yi = Math.round(y), wi = Math.round(w), hi = Math.round(h);
    const img = ctx.createImageData(wi, hi);
    const d = img.data;
    for (let py = 0; py < hi; py++) {
      for (let px = 0; px < wi; px++) {
        const t = vertical ? (hi > 1 ? py / (hi - 1) : 0) : (wi > 1 ? px / (wi - 1) : 0);
        const scaled = t * (steps - 1);
        const low = Math.floor(scaled);
        const frac = scaled - low;
        const threshold = BAYER_4X4[py & 3][px & 3];
        const q = Math.min(1, Math.max(0, (low + (frac > threshold ? 1 : 0)) / (steps - 1)));
        const idx = (py * wi + px) * 4;
        d[idx] = Math.round(c0[0] + (c1[0] - c0[0]) * q);
        d[idx + 1] = Math.round(c0[1] + (c1[1] - c0[1]) * q);
        d[idx + 2] = Math.round(c0[2] + (c1[2] - c0[2]) * q);
        d[idx + 3] = Math.round(c0[3] + (c1[3] - c0[3]) * q);
      }
    }
    ctx.putImageData(img, xi, yi);
  }

  function pxRect(ctx, x, y, w, h, fill) {
    ctx.fillStyle = fill;
    ctx.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h));
  }

  function pxDot(ctx, x, y, fill) {
    pxRect(ctx, x, y, 1, 1, fill);
  }

  function pxHLine(ctx, x1, x2, y, fill) {
    const lx = Math.min(x1, x2);
    const rx = Math.max(x1, x2);
    pxRect(ctx, lx, y, rx - lx + 1, 1, fill);
  }

  function pxVLine(ctx, x, y1, y2, fill) {
    const ty = Math.min(y1, y2);
    const by = Math.max(y1, y2);
    pxRect(ctx, x, ty, 1, by - ty + 1, fill);
  }

  const _spriteCanvas = typeof document !== "undefined" ? document.createElement("canvas") : null;
  if (_spriteCanvas) {
    _spriteCanvas.width = 36;
    _spriteCanvas.height = 42;
  }

  /**
   * 绘制 2.5-3 头身 Q 版像素小人到逻辑像素画布，返回角色头顶锚点 { headX, headY }。
   */
  function drawChibiCharacter(targetCtx, footX, footY, frameIdx, palette, opts = {}) {
    if (!_spriteCanvas) return { headX: footX, headY: footY - 30 };
    const action = opts.action || "idle";
    const emotion = opts.emotion || "neutral";
    const facing = (opts.facing ?? 1) < 0 ? -1 : 1;
    const fps = opts.fps || 30;
    const blinkOffset = opts.blinkOffset || 0;
    const propFn = opts.propFn || null;

    const sprW = 36, sprH = 42, ax = 18, fy = 39;
    const c = _spriteCanvas.getContext("2d");
    c.clearRect(0, 0, sprW, sprH);
    c.imageSmoothingEnabled = false;

    const stepDiv = Math.max(1, Math.round(fps / 10));
    const animStep = Math.floor(frameIdx / stepDiv) % 6;
    const walkStep = Math.floor(frameIdx / Math.max(1, Math.round(fps / 9))) % 4;
    const breathDy = Math.floor(frameIdx / Math.max(1, Math.round(fps * 0.55))) % 2 === 1 ? -1 : 0;

    let bob = 0;
    let leanX = 0;
    if (action === "walk") bob = (walkStep === 1 || walkStep === 3) ? -1 : 0;
    else if (action === "run") { bob = animStep % 3 === 1 ? -1 : 0; leanX = facing; }
    else if (action === "sit") bob = 4;
    else bob = breathDy;

    const by = fy + bob;
    const cx = ax + leanX;

    // 1. 双腿与鞋履
    if (action === "sit") {
      const sw = Math.floor(frameIdx / Math.max(1, Math.round(fps * 0.45))) % 2 === 1 ? 1 : 0;
      pxRect(c, cx - 3, by - 5, 3, 4 + sw, palette.bottom.base);
      pxRect(c, cx + 1, by - 5, 3, 4 - sw, palette.bottom.sh);
      pxRect(c, cx - 3 + facing, by - 2 + sw, 3, 2, palette.shoe);
      pxRect(c, cx + 1 + facing, by - 2 - sw, 3, 2, palette.shoe);
    } else {
      let lDx = 0, rDx = 0, lUp = 0, rUp = 0;
      if (action === "walk") {
        [lDx, rDx] = [[0, 0], [-2, 2], [0, 0], [2, -2]][walkStep];
        [lUp, rUp] = [[0, 0], [1, 0], [0, 0], [0, 1]][walkStep];
      } else if (action === "run") {
        [lDx, rDx] = [[-3, 3], [-1, 1], [2, -2], [3, -3], [1, -1], [-2, 2]][animStep];
        [lUp, rUp] = [[1, 0], [0, 1], [0, 1], [0, 1], [1, 0], [1, 0]][animStep];
      }
      pxRect(c, cx - 3 + lDx, by - 7 - lUp, 3, 6, palette.bottom.sh);
      pxRect(c, cx - 3 + lDx + (facing < 0 ? -1 : 0), by - 1 - lUp, 4, 2, palette.shoe);
      pxRect(c, cx + 1 + rDx, by - 7 - rUp, 3, 6, palette.bottom.base);
      pxRect(c, cx + 1 + rDx + (facing < 0 ? -1 : 0), by - 1 - rUp, 4, 2, palette.shoe);
    }

    // 2. 躯干上衣（三阶光影）
    const tTop = by - 16;
    const tBot = by - 7;
    pxRect(c, cx - 4, tTop, 9, tBot - tTop + 1, palette.top.base);
    pxVLine(c, cx - 4, tTop, tBot - 1, palette.top.hi);
    pxHLine(c, cx - 4, cx + 4, tBot, palette.top.sh);
    pxVLine(c, cx + 4, tTop + 1, tBot, palette.top.sh);
    if (palette.accent) pxRect(c, cx - 1, tTop, 3, 3, palette.accent);

    // 3. 双臂微表演
    const armPhase = Math.floor(frameIdx / Math.max(1, Math.round(fps * 0.4))) % 4;
    let handX = cx + 6 * facing;
    let handY = tTop + 5;
    if (action === "wave") {
      const wDy = armPhase % 2 === 0 ? -2 : 0;
      pxRect(c, cx + 4 * facing, tTop, 2, 4, palette.top.hi);
      handX = cx + 7 * facing;
      handY = tTop - 3 + wDy;
      pxRect(c, Math.min(cx + 5 * facing, handX), handY, 3, 3, palette.top.hi);
      pxDot(c, handX, handY, palette.skin.base);
      pxRect(c, cx - 5 * facing, tTop + 2, 2, 4, palette.top.sh);
    } else if (action === "reach") {
      pxHLine(c, cx + 4 * facing, cx + 9 * facing, tTop + 1, palette.top.hi);
      pxHLine(c, cx + 4 * facing, cx + 8 * facing, tTop + 2, palette.top.base);
      handX = cx + 10 * facing;
      handY = tTop + 1;
      pxDot(c, handX, handY, palette.skin.base);
      pxRect(c, cx - 5 * facing, tTop + 2, 2, 4, palette.top.sh);
    } else if (action === "walk" || action === "run") {
      const sf = action === "walk"
        ? [-2, 0, 2, 0][walkStep]
        : [-3, -1, 2, 3, 1, -2][animStep];
      pxRect(c, cx - (4 + sf) * facing, tTop + 2, 2, 5, palette.top.sh);
      pxRect(c, cx + (4 - sf) * facing, tTop + 2, 2, 5, palette.top.base);
      handX = cx + (4 - sf) * facing;
      handY = tTop + 7;
    } else {
      const lift = armPhase === 2 ? -2 : 0;
      pxRect(c, cx - 5 * facing, tTop + 2, 2, 5, palette.top.sh);
      pxRect(c, cx + 5 * facing, tTop + 2 + lift, 2, 4, palette.top.base);
      handX = cx + 6 * facing;
      handY = tTop + 5 + lift;
      pxDot(c, handX, handY, palette.skin.base);
    }

    // 4. 头部与发梢微动
    const hTop = tTop - 13;
    const hairSway = Math.floor(frameIdx / Math.max(1, Math.round(fps * 0.35))) % 2 === 1 ? 1 : 0;
    pxRect(c, cx - 6, hTop + 1, 13, 12, palette.skin.base);
    pxRect(c, cx - 5, hTop, 11, 14, palette.skin.base);
    pxHLine(c, cx - 5, cx + 5, hTop + 12, palette.skin.sh);

    pxRect(c, cx - 7, hTop - 2, 15, 6, palette.hair.base);
    pxRect(c, cx - 5, hTop - 3, 11, 2, palette.hair.hi);
    pxHLine(c, cx - 4, cx + 2, hTop, palette.hair.hi);
    const backSide = cx - 7 * facing;
    pxRect(c, Math.min(backSide, backSide - facing), hTop + 1, 2, 9 + hairSway, palette.hair.sh);
    pxVLine(c, cx + 6 * facing, hTop + 1, hTop + 5, palette.hair.base);

    // 5. 眨眼周期与表情状态机
    const blinkPeriod = Math.max(30, Math.round(fps * 3.0));
    const blinkPos = (frameIdx + blinkOffset) % blinkPeriod;
    const isBlink = blinkPos >= blinkPeriod - Math.max(2, Math.round(fps * 0.12));

    const ey = hTop + 7;
    const ex1 = cx - 3 + facing;
    const ex2 = cx + 2 + facing;
    if (isBlink || emotion === "closed" || emotion === "squint_smile") {
      if (emotion === "squint_smile" && !isBlink) {
        for (const ex of [ex1, ex2]) {
          pxDot(c, ex - 1, ey, palette.eye);
          pxDot(c, ex, ey - 1, palette.eye);
          pxDot(c, ex + 1, ey, palette.eye);
        }
      } else {
        pxHLine(c, ex1 - 1, ex1 + 1, ey, palette.eye);
        pxHLine(c, ex2 - 1, ex2 + 1, ey, palette.eye);
      }
    } else if (emotion === "surprised") {
      for (const ex of [ex1, ex2]) {
        pxRect(c, ex, ey - 2, 2, 4, palette.eye);
        pxDot(c, ex, ey - 2, "rgba(255,255,255,0.9)");
      }
    } else {
      for (const ex of [ex1, ex2]) {
        pxRect(c, ex, ey - 1, 2, 3, palette.eye);
        pxDot(c, ex, ey - 1, "rgba(255,255,255,0.86)");
      }
      if (emotion === "sad") {
        pxDot(c, ex1 - 1, ey - 2, palette.hair.sh);
        pxDot(c, ex2 + 2, ey - 2, palette.hair.sh);
      } else if (emotion === "teary") {
        const tearDy = Math.floor(frameIdx / Math.max(1, Math.round(fps * 0.18))) % 4;
        pxDot(c, ex1, ey + 2, palette.tear);
        pxDot(c, ex2 + 1, ey + 2 + tearDy, palette.tear);
      }
    }

    // 腮红 & 嘴型
    pxDot(c, ex1 - 1, ey + 2, palette.blush);
    pxDot(c, ex2 + 2, ey + 2, palette.blush);

    const my = hTop + 10;
    const mx = cx + facing;
    if (emotion === "smile" || emotion === "squint_smile") {
      pxHLine(c, mx - 1, mx + 1, my, palette.mouth);
      pxDot(c, mx - 1, my - 1, palette.mouth);
      pxDot(c, mx + 1, my - 1, palette.mouth);
    } else if (emotion === "sad" || emotion === "teary") {
      pxHLine(c, mx - 1, mx + 1, my + 1, palette.mouth);
      pxDot(c, mx, my, palette.mouth);
    } else if (emotion === "surprised") {
      pxRect(c, mx, my - 1, 2, 3, palette.mouth);
    } else if (emotion === "sing") {
      const openM = Math.floor(frameIdx / Math.max(1, Math.round(fps * 0.16))) % 2 === 0;
      if (openM) pxRect(c, mx - 1, my - 1, 3, 3, palette.mouth);
      else pxHLine(c, mx - 1, mx + 1, my, palette.mouth);
    } else {
      pxDot(c, mx, my, palette.mouth);
    }

    if (typeof propFn === "function") {
      propFn(c, handX, handY, facing, frameIdx);
    }

    apply1pxOutline(c, sprW, sprH, palette.outline, 4);
    const ox = Math.round(footX - ax);
    const oy = Math.round(footY - fy);
    targetCtx.drawImage(_spriteCanvas, ox, oy);
    return { headX: Math.round(footX), headY: oy + 4 };
  }

  function getSafezoneBounds(gridW = 640, gridH = 360, outW = 1920, outH = 1080) {
    return {
      safePxTop: Math.floor(gridH * (1 - SUBTITLE_SAFEZONE_RATIO)),
      safeHdTop: Math.floor(Math.floor(gridH * (1 - SUBTITLE_SAFEZONE_RATIO)) * outH / gridH),
      safePxMarginX: Math.max(8, Math.round(gridW * 0.03)),
    };
  }

  function drawSafezoneDebug(hdCtx, outW = 1920, outH = 1080) {
    const { safeHdTop } = getSafezoneBounds(640, 360, outW, outH);
    hdCtx.save();
    hdCtx.strokeStyle = "rgba(255, 92, 92, 0.72)";
    hdCtx.lineWidth = 2;
    hdCtx.beginPath();
    hdCtx.moveTo(0, safeHdTop);
    hdCtx.lineTo(outW, safeHdTop);
    hdCtx.stroke();
    hdCtx.restore();
  }

  /** 在 1080p 画布人物头顶绘制短句像素对话气泡（自动避让字幕安全区与左右边界） */
  function drawSpeechBubbleHD(hdCtx, headX, headY, text, opts = {}) {
    const outW = opts.outW || 1920;
    const outH = opts.outH || 1080;
    const step = opts.pixelStep || 3;
    const font = opts.font || '28px "LXGW WenKai", "Noto Serif SC", sans-serif';
    const bg = opts.bg || "rgba(252, 249, 240, 0.95)";
    const border = opts.border || "rgba(28, 32, 46, 1)";
    const color = opts.color || "rgba(28, 32, 46, 1)";

    hdCtx.save();
    hdCtx.font = font;
    hdCtx.textBaseline = "middle";
    hdCtx.textAlign = "center";
    const m = hdCtx.measureText(text);
    const tw = Math.ceil(m.width);
    const fontSize = parseInt(font, 10) || 28;
    const bw = Math.ceil((tw + step * 8) / step) * step;
    const bh = Math.ceil((fontSize + step * 6) / step) * step;

    const { safeHdTop } = getSafezoneBounds(640, 360, outW, outH);
    const margin = step * 4;
    const bx = Math.max(margin, Math.min(outW - bw - margin, Math.round((headX - bw / 2) / step) * step));
    const by = Math.max(margin, Math.min(safeHdTop - bh - step * 6, Math.round((headY - bh - step * 5) / step) * step));

    hdCtx.fillStyle = "rgba(16, 20, 32, 0.28)";
    hdCtx.fillRect(bx + step, by + step, bw, bh);

    hdCtx.fillStyle = bg;
    hdCtx.fillRect(bx, by, bw, bh);
    hdCtx.strokeStyle = border;
    hdCtx.lineWidth = step;
    hdCtx.strokeRect(bx + step / 2, by + step / 2, bw - step, bh - step);

    const tipX = Math.max(bx + step * 3, Math.min(bx + bw - step * 4, Math.round(headX)));
    hdCtx.beginPath();
    hdCtx.moveTo(tipX - step * 2, by + bh);
    hdCtx.lineTo(tipX, by + bh + step * 3);
    hdCtx.lineTo(tipX + step * 2, by + bh);
    hdCtx.closePath();
    hdCtx.fillStyle = bg;
    hdCtx.fill();
    hdCtx.stroke();

    hdCtx.fillStyle = color;
    hdCtx.fillText(text, bx + bw / 2, by + bh / 2 + 1);
    hdCtx.restore();
    return { x: bx, y: by, w: bw, h: bh };
  }

  /** 在 1080p 画布绘制 RPG 动作选项框（自动避让底部字幕安全区） */
  function drawRpgMenuHD(hdCtx, x, y, options, activeIdx, frameIdx, opts = {}) {
    const outW = opts.outW || 1920;
    const outH = opts.outH || 1080;
    const step = opts.pixelStep || 3;
    const font = opts.font || '26px "LXGW WenKai", "Noto Serif SC", sans-serif';
    const bg = opts.bg || "rgba(20, 26, 44, 0.88)";
    const border = opts.border || "rgba(232, 224, 198, 1)";
    const textColor = opts.color || "rgba(244, 242, 236, 1)";
    const activeColor = opts.activeColor || "rgba(255, 220, 128, 1)";
    const title = opts.title || "";

    hdCtx.save();
    hdCtx.font = font;
    hdCtx.textBaseline = "top";
    hdCtx.textAlign = "left";
    const fontSize = parseInt(font, 10) || 26;
    const lineH = Math.ceil(Math.max(34, Math.round(fontSize * 1.45)) / step) * step;

    let maxW = title ? hdCtx.measureText(title).width : 0;
    for (const opt of options) {
      maxW = Math.max(maxW, hdCtx.measureText(`▶ ${opt}`).width);
    }
    const bw = Math.ceil((maxW + step * 12) / step) * step;
    const rows = options.length + (title ? 1 : 0);
    const bh = Math.ceil((rows * lineH + step * 8) / step) * step;

    const { safeHdTop } = getSafezoneBounds(640, 360, outW, outH);
    const bx = Math.max(step * 4, Math.min(outW - bw - step * 4, Math.round(x / step) * step));
    const by = Math.max(step * 4, Math.min(safeHdTop - bh - step * 4, Math.round(y / step) * step));

    hdCtx.fillStyle = bg;
    hdCtx.fillRect(bx, by, bw, bh);
    hdCtx.strokeStyle = border;
    hdCtx.lineWidth = step;
    hdCtx.strokeRect(bx + step / 2, by + step / 2, bw - step, bh - step);

    let curY = by + step * 4;
    if (title) {
      hdCtx.fillStyle = border;
      hdCtx.fillText(title, bx + step * 5, curY);
      curY += lineH;
    }
    const blinkOn = Math.floor(frameIdx / 10) % 2 === 0;
    options.forEach((opt, idx) => {
      const isActive = idx === activeIdx;
      hdCtx.fillStyle = isActive ? activeColor : textColor;
      const prefix = isActive && blinkOn ? "▶ " : "  ";
      hdCtx.fillText(`${prefix}${opt}`, bx + step * 5, curY);
      curY += lineH;
    });
    hdCtx.restore();
    return { x: bx, y: by, w: bw, h: bh };
  }

  global.PixelKit = {
    BAYER_4X4,
    SUBTITLE_SAFEZONE_RATIO,
    clamp01,
    easeInOut,
    easeOut,
    easeIn,
    seededRandom,
    makeThreeTone,
    makeChibiPalette,
    apply1pxOutline,
    drawBayerGradient,
    drawChibiCharacter,
    getSafezoneBounds,
    drawSafezoneDebug,
    drawSpeechBubbleHD,
    drawRpgMenuHD,
  };
})(typeof window !== "undefined" ? window : globalThis);
