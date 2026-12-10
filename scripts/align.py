#!/usr/bin/env python3
"""逐字对齐：音频 -> SRT + 逐字时间戳（成片首帧为 0 点）。

用法:
  python scripts/align.py <音频> <输出目录> [选项]

选项:
  --model small|medium|large-v3   默认 medium
  --vad / --no-vad                默认关（歌曲 VAD 会吞人声）
  --lyrics <歌词md>               给已知歌词时做文本引导，识别准得多
  --prompt "..."                  自定义 initial_prompt

产物: lyrics.srt、words.json、segments.json
"""
import sys, os, json, argparse

ap = argparse.ArgumentParser()
ap.add_argument("audio")
ap.add_argument("outdir")
ap.add_argument("--model", default="medium")
ap.add_argument("--lang", default="zh")
ap.add_argument("--models-root", default="E:/干/像素MV/_tmp/hfmodels")
ap.add_argument("--vad", dest="vad", action="store_true", default=False)
ap.add_argument("--no-vad", dest="vad", action="store_false")
ap.add_argument("--lyrics", default="")
ap.add_argument("--prompt", default="")
a = ap.parse_args()

os.makedirs(a.outdir, exist_ok=True)
from faster_whisper import WhisperModel

# 从歌词 md 里抽纯歌词行，做 initial_prompt 引导
prompt = a.prompt
if a.lyrics and os.path.exists(a.lyrics):
    lines = []
    for ln in open(a.lyrics, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#") or ln.startswith("|") or ln.startswith(">") \
           or ln.startswith("-") or ln.startswith("---") or "：" in ln[:6]:
            continue
        lines.append(ln)
    joined = "，".join(lines)
    prompt = (prompt + " " + joined[:1200]).strip()

if not prompt:
    prompt = "以下是一首中文歌曲的歌词，请输出简体中文，带标点。"

print(f"model={a.model} vad={a.vad} prompt_len={len(prompt)}", file=sys.stderr)

m = WhisperModel(a.model, device="cpu", compute_type="int8", download_root=a.models_root)

# PyAV >= 15 移除了 metadata_errors，faster-whisper 直接传文件会崩。
# 自己用 ffmpeg 解成 16k 单声道 float32 数组喂给模型，彻底绕开 av。
import subprocess, tempfile, wave
import numpy as np

def load_audio_16k(path):
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "a.wav")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", path,
             "-ac", "1", "-ar", "16000", "-f", "wav", wav],
            check=True)
        with wave.open(wav) as w:
            n = w.getnframes()
            raw = w.readframes(n)
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

audio = load_audio_16k(a.audio)
segments, info = m.transcribe(
    audio, language=a.lang, word_timestamps=True,
    vad_filter=a.vad,
    beam_size=5, best_of=5, temperature=0.0,
    condition_on_previous_text=False,
    no_speech_threshold=0.85,
    log_prob_threshold=-1.2,
    compression_ratio_threshold=2.8,
    initial_prompt=prompt,
)
print(f"duration={info.duration:.2f}s lang={info.language}", file=sys.stderr)

def ts(t):
    h = int(t // 3600); t -= h * 3600
    mi = int(t // 60); t -= mi * 60
    s = int(t); ms = int(round((t - s) * 1000))
    if ms == 1000:
        s += 1; ms = 0
    return f"{h:02d}:{mi:02d}:{s:02d},{ms:03d}"

srt, words, segs, idx = [], [], [], 1
for seg in segments:
    text = seg.text.strip()
    if not text:
        continue
    srt.append(f"{idx}\n{ts(seg.start)} --> {ts(seg.end)}\n{text}\n")
    idx += 1
    segs.append({"idx": idx - 1, "s": round(seg.start, 3), "e": round(seg.end, 3),
                 "t": text, "avg_logprob": round(getattr(seg, "avg_logprob", 0) or 0, 3)})
    for w in (seg.words or []):
        words.append({"w": w.word, "s": round(w.start, 3), "e": round(w.end, 3)})

with open(os.path.join(a.outdir, "lyrics.srt"), "w", encoding="utf-8") as f:
    f.write("\n".join(srt))
with open(os.path.join(a.outdir, "words.json"), "w", encoding="utf-8") as f:
    json.dump({"duration": info.duration, "language": info.language, "words": words},
              f, ensure_ascii=False, indent=1)
with open(os.path.join(a.outdir, "segments.json"), "w", encoding="utf-8") as f:
    json.dump({"duration": info.duration, "segments": segs}, f, ensure_ascii=False, indent=1)

print(f"segments={idx-1} words={len(words)} -> {a.outdir}")
