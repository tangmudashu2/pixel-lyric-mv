#!/usr/bin/env python3
"""运动量实测：tblend=difference 的 YAVG 均值 + 静止帧占比 + 分段表。

用法: python scripts/measure_motion.py <视频> [分段数，默认7]

为什么要有这个脚本：`ffmpeg -v error` 会把 metadata=print 的输出吞掉。
只写 `metadata=print:key=...` 不带 `:file=-` 时，输出走 stderr 的 info 级别，
被 -v error 滤掉，拿到 0 帧、mean=nan——看起来像「片子没动」或「命令没跑」，
实测连跑两次都是 0 帧。正确写法是 `metadata=print:key=...:file=-` 引到 stdout。

红线: mean/255*100 >= 2.5% 且 静止帧(YAVG<3) <= 45%
注意 YAVG 是 0–255 绝对差值，必须除 255，否则虚高约 2.5 倍。
"""
import re
import subprocess
import sys

import numpy as np


def measure(path, segs=7):
    p = subprocess.run(
        ['ffmpeg', '-v', 'error', '-i', path,
         '-vf', 'tblend=all_mode=difference,signalstats,'
                'metadata=print:key=lavfi.signalstats.YAVG:file=-',
         '-f', 'null', '-'],
        capture_output=True, text=True)
    vals = [float(m) for m in re.findall(r'YAVG=([\d.]+)', p.stdout)]
    if not vals:
        print('没拿到数据。确认 ffmpeg 支持 metadata=print:file=-，否则改用 -v info。')
        return None
    a = np.array(vals)
    dur = len(a) / 30.0
    mean_pct = a.mean() / 255 * 100
    still = (a < 3).mean() * 100
    print(f'帧数 {len(a)}  时长 {dur:.2f}s')
    print(f'全片 mean YAVG {a.mean():.3f}  运动量 {mean_pct:.2f}%  '
          f'{"PASS" if mean_pct >= 2.5 else "FAIL(<2.5%)"}')
    print(f'静止帧(YAVG<3) {still:.2f}%  {"PASS" if still <= 45 else "FAIL(>45%)"}')
    print('\n分段:')
    n = len(a) // segs
    for i in range(segs):
        s = a[i * n:(i + 1) * n] if i < segs - 1 else a[(segs - 1) * n:]
        t0, t1 = i * dur / segs, (i + 1) * dur / segs
        v = s.mean() / 255 * 100
        print(f'  {t0:6.1f}-{t1:6.1f}s  {v:5.2f}%  {"PASS" if v >= 2.5 else "FAIL"}')
    return mean_pct


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    measure(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 7)
