#!/usr/bin/env python3
"""测两段音频的时间偏移（谁比谁晚多少秒），用于把「原唱时间轴」搬到「伴奏」上。

场景：纯伴奏无人声，whisper 出不了词。做法是在原唱上跑逐字对齐，再测出
伴奏相对原唱的偏移量，把整条时间轴平移过去。

用法:
  python scripts/audio_offset.py <参考音频(原唱)> <待测音频(伴奏)> [--range 30]

输出：峰值偏移秒数 + 相关系数。偏移为正 = 待测音频比参考音频晚。

判读：同一编曲的相关系数通常 0.6 以上，峰值单一且邻域平滑；
相关系数低于 0.4 或出现多个等高峰 = 不是同一编曲，别拿这条时间轴。
"""
import sys, os, subprocess, argparse, array, tempfile
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("ref")
ap.add_argument("test")
ap.add_argument("--range", type=float, default=30.0, help="搜索范围秒，默认 ±30")
ap.add_argument("--sr", type=int, default=8000)
a = ap.parse_args()

SR = a.sr
WIN = SR // 100  # 10ms 一格


def load_mono(path):
    """解码成 8k 单声道 s16le 后读进 numpy。

    必须显式写 -f s16le：只给 .raw 后缀 ffmpeg 会报
    'Unable to choose an output format'。
    """
    fd, tmp = tempfile.mkstemp(suffix=".raw")
    os.close(fd)
    try:
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", path,
             "-ac", "1", "-ar", str(SR), "-f", "s16le", tmp],
            capture_output=True)
        if r.returncode != 0:
            sys.exit(f"解码失败 {path}: {r.stderr.decode(errors='ignore')[:300]}")
        buf = array.array("h")
        buf.frombytes(open(tmp, "rb").read())
        return np.array(buf, dtype=np.float32)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def envelope(x):
    n = len(x) // WIN
    return np.sqrt((x[: n * WIN].reshape(n, WIN) ** 2).mean(axis=1))


ref = envelope(load_mono(a.ref))
test = envelope(load_mono(a.test))
print(f"参考 {len(ref)/100:.2f}s  待测 {len(test)/100:.2f}s", file=sys.stderr)

# 对数包络 + 标准化：对数域能压住副歌与主歌的能量差，让弱段也参与匹配
lr = np.log1p(ref)
lt = np.log1p(test)
lr = (lr - lr.mean()) / (lr.std() + 1e-9)
lt = (lt - lt.mean()) / (lt.std() + 1e-9)

n = len(lt) + len(lr)
f = np.fft.rfft(lt, n)
g = np.fft.rfft(lr, n)
cc = np.fft.irfft(f * np.conj(g), n)
cc = np.concatenate([cc[-len(lr) + 1:], cc[: len(lt)]])
lags = np.arange(-len(lr) + 1, len(lt))

lim = int(a.range * 100)
mask = (lags > -lim) & (lags < lim)
sub = cc[mask]
idx = np.argsort(sub)[-5:][::-1]

best = lags[mask][idx[0]]
score = sub[idx[0]] / len(ref)
print(f"偏移 {best/100:+.2f}s   相关系数 {score:.4f}")
print("前 5 峰值:")
for j in idx:
    print(f"  {lags[mask][j]/100:+.2f}s  {sub[j]/len(ref):.4f}")

if score < 0.4:
    print("\n警告：相关系数 < 0.4，大概率不是同一编曲，时间轴不可平移使用。")
    sys.exit(2)
