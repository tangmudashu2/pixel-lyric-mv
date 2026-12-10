#!/usr/bin/env python3
"""把官方歌词对齐到 whisper 时间段上（序列级 DP 对齐，抗识别错字）。

用法:
  python scripts/fix_lyrics.py <segments.json> <歌词.md> <offset> <out.srt> [--out-json out.json]

原理（Needleman-Wunsch 风格）:
  - 行 = whisper 检测段（按时间序），列 = 官方歌词行
  - 打分 = 相似度，允许跳过检测段（插入）或歌词行（删除），带 gap 惩罚
  - 回溯得到最优单调路径：每个歌词行对上其最佳检测段（或合并多段）
  - 时间戳来自检测段，文本来自官方歌词
这样即使某段识别成一堆乱码，只要相似度相对最高，仍能挂对。
"""
import sys, os, json, re, argparse, difflib

ap = argparse.ArgumentParser()
ap.add_argument("segments_json")
ap.add_argument("lyrics_md")
ap.add_argument("offset", type=float)
ap.add_argument("out_srt")
ap.add_argument("--out-json", default="")
ap.add_argument("--min-cover", type=float, default=0.30)
ap.add_argument("--gap", type=float, default=-0.55, help="跳过惩罚")
a = ap.parse_args()

HAN = re.compile(r"[^\u4e00-\u9fff]")
def norm(s): return HAN.sub("", s)

# ---------- 歌词行（按空格再切细，便于对齐长句被拆开的情况） ----------
lyric_lines = []
lyric_groups = []   # 每行属于原歌词的第几行（合并用）
gid = 0
for ln in open(a.lyrics_md, encoding="utf-8"):
    ln = ln.strip()
    if not ln or ln.startswith("#") or ln.startswith("|") or ln.startswith(">") \
       or ln.startswith("-") or ln.startswith("---") or ln.startswith("**") \
       or "：" in ln[:6]:
        continue
    for part in re.split(r"[，。！？、；]", ln):
        p = part.strip()
        if len(norm(p)) < 4:
            continue
        # 按空格切成短语（对齐粒度更细）
        words = [w for w in p.split() if len(norm(w)) >= 3]
        if len(words) >= 2:
            for w in words:
                lyric_lines.append(w)
                lyric_groups.append((gid, p))
        else:
            lyric_lines.append(p)
            lyric_groups.append((gid, p))
        gid += 1

# ---------- 检测段 ----------
d = json.load(open(a.segments_json, encoding="utf-8"))
segs = [s for s in d.get("segments", [])
        if s["e"] > a.offset and len(norm(s["t"])) >= 2]
offset = a.offset

# ---------- 找起点行 ----------
first_det = norm(segs[0]["t"])
best_li, best_r = 0, -1.0
for li, ln in enumerate(lyric_lines):
    r = difflib.SequenceMatcher(None, first_det, norm(ln)).ratio()
    if r > best_r:
        best_r, best_li = r, li
lyr = lyric_lines[best_li:]
print(f"起点行={best_li} 「{lyr[0]}」 r={best_r:.2f}  检测段={len(segs)} 歌词行={len(lyr)}", file=sys.stderr)

N, M = len(segs), len(lyr)

# ---------- 相似度矩阵 ----------
SIM = [[0.0] * M for _ in range(N)]
for i, s in enumerate(segs):
    dt = norm(s["t"])
    for j, ln in enumerate(lyr):
        SIM[i][j] = difflib.SequenceMatcher(None, dt, norm(ln)).ratio()

# ---------- DP ----------
NEG = -1e9
score = [[NEG] * (M + 1) for _ in range(N + 1)]
back = [[None] * (M + 1) for _ in range(N + 1)]
score[0][0] = 0.0
for i in range(N + 1):
    for j in range(M + 1):
        if score[i][j] == NEG:
            continue
        cur = score[i][j]
        # 匹配 i,j
        if i < N and j < M:
            v = cur + SIM[i][j] * 2.0 - 0.35
            if v > score[i+1][j+1]:
                score[i+1][j+1] = v
                back[i+1][j+1] = ("match", i, j)
        # 跳过检测段
        if i < N:
            v = cur + a.gap
            if v > score[i+1][j]:
                score[i+1][j] = v
                back[i+1][j] = ("skipseg", i, j)
        # 跳过歌词行（识别缺失）
        if j < M:
            v = cur + a.gap * 1.3
            if v > score[i][j+1]:
                score[i][j+1] = v
                back[i][j+1] = ("skiplyr", i, j)

# 回溯
i, j = N, M
pairs = []
while i > 0 or j > 0:
    b = back[i][j]
    if b is None:
        break
    op, pi, pj = b
    if op == "match":
        pairs.append((pi, pj))
    i, j = pi, pj
pairs.reverse()

# ---------- 合并：同一歌词行可能对多个检测段 ----------
merged = []
for si, lj in pairs:
    if merged and merged[-1]["lj"] == lj:
        merged[-1]["i_end"] = si
        merged[-1]["scores"].append(SIM[si][lj])
    else:
        merged.append({"lj": lj, "i_start": si, "i_end": si, "scores": [SIM[si][lj]]})

out_lines = []
for m in merged:
    s0 = segs[m["i_start"]]["s"]
    e0 = segs[m["i_end"]]["e"]
    s_cut = max(0.0, s0 - offset)
    e_cut = max(0.0, e0 - offset)
    if e_cut <= 0 or s_cut >= 205.1:
        continue
    abs_li = best_li + m["lj"]
    g, full = lyric_groups[abs_li]
    out_lines.append({
        "s": round(min(s_cut, 205.0), 3),
        "e": round(min(e_cut, 205.1), 3),
        "lyric": full,          # 显示用完整原句
        "phrase": lyr[m["lj"]],  # 对齐用的短语
        "gid": g,
        "cover": round(sum(m["scores"]) / len(m["scores"]), 2),
        "src": f"{s0:.1f}-{e0:.1f}",
        "nseg": m["i_end"] - m["i_start"] + 1,
    })

# ---------- 合并同组短语回整句 ----------
merged2 = []
for o in out_lines:
    if merged2 and merged2[-1]["gid"] == o["gid"]:
        merged2[-1]["e"] = max(merged2[-1]["e"], o["e"])
        merged2[-1]["cover"] = min(merged2[-1]["cover"], o["cover"])
    else:
        merged2.append(dict(o))
out_lines = merged2

# ---------- 修正重叠与填空隙 ----------
for k in range(1, len(out_lines)):
    gap = out_lines[k]["s"] - out_lines[k - 1]["e"]
    # 间隙 < 2.5 秒说明是同一句被切开，前推本行起点
    if 0 < gap < 2.5:
        out_lines[k]["s"] = out_lines[k - 1]["e"]
    if out_lines[k]["s"] < out_lines[k - 1]["e"] - 0.05:
        mid = (out_lines[k - 1]["e"] + out_lines[k]["s"]) / 2
        out_lines[k - 1]["e"] = round(mid, 3)
        out_lines[k]["s"] = round(mid, 3)
    if out_lines[k]["e"] <= out_lines[k]["s"]:
        out_lines[k]["e"] = round(out_lines[k]["s"] + 1.0, 3)

# 首行起点：若首行起点距 0 点很远但之前有检测段，说明开头被漏，向前补到首检测段
if segs and out_lines:
    first_seg_s = max(0.0, segs[0]["s"] - offset)
    if 0 <= out_lines[0]["s"] - first_seg_s < 2.5:
        out_lines[0]["s"] = round(first_seg_s, 3)

def ts(t):
    h = int(t // 3600); t -= h*3600
    mi = int(t // 60); t -= mi*60
    s = int(t); ms = int(round((t-s)*1000))
    if ms == 1000: s += 1; ms = 0
    return f"{h:02d}:{mi:02d}:{s:02d},{ms:03d}"

open(a.out_srt, "w", encoding="utf-8").write(
    "\n".join(f"{k}\n{ts(m['s'])} --> {ts(m['e'])}\n{m['lyric']}\n"
              for k, m in enumerate(out_lines, 1)))

if a.out_json:
    json.dump({"offset": offset, "duration": 205.1, "lines": out_lines},
              open(a.out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

bad = sum(1 for m in out_lines if m["cover"] < a.min_cover)
print(f"lines={len(out_lines)}/{len(lyr)}  low={bad}  -> {a.out_srt}", file=sys.stderr)
for m in out_lines:
    flag = "⚠" if m["cover"] < a.min_cover else " "
    print(f" {flag} {m['s']:7.2f}-{m['e']:7.2f} cov={m['cover']:.2f} n={m['nseg']}  {m['lyric']}", file=sys.stderr)
