# 字幕分层与 ASS 样式

歌词 MV 的字幕不是「能读就行」，要有层次：随段落变大小、颜色、字体，但位置与时间轴锁死。

---

## 1. 分段落设计表（可直接照抄调整）

| 段落 | 字体 | 字号 | 颜色 | 描边 | 备注 |
|---|---|---|---|---|---|
| 主歌（安静克制） | 方正秀楷 / 华文楷体 | 72–78 | 暖白 `#FFF6EA` | 3px `#1A1410` | 不要死白 |
| 副歌（情绪起） | 华文行楷 | 88–96 | 暖金 `#FFE9A8` | 4px `#2A1E10` + 外层 1px 白 40% | 有笔锋更带情绪 |
| 桥段（昂扬） | 方正姚体 | 84–90 | 天蓝 `#CFEAFF` | 4px `#0E1A2A` | |
| 重复句（如「现在你还好吗」×4） | 华文楷体 | **60 → 72 → 84 → 96 逐次递增** | 灰白 → 暖白 → 浅金 → 纯白 | 3–5px | 同句重复靠大小和亮度递进，不要四次一样 |
| 尾段常规 | 方正秀楷 | 76 | 暖白 `#FFF6EA` | 3px | |
| 最后一句 | 华文行楷 | **104（全片最大）** | 暖金 `#FFE9A8` | 4px + 2px 暖金外发光 + `\fad(600,900)` | 收尾要重 |

**红线：至少 3 种字号、3 种颜色、2 种字体的变化。** 只换了字体名、字号颜色全一样不算分层。

字体风格统一在「手书 / 楷 / 行楷」一族，**不许混黑体**（像素风 MV 里黑体生硬）。

## 2. 可用字体

项目内 `03_渲染分镜/hf_full/assets/fonts/`：`FZXiuKai.ttf`（方正秀楷）、`NotoSansSC-Bold.otf`。

Windows 系统字体可直接拷入同目录后由 `fontsdir` 加载：

```
C:/Windows/Fonts/STXINGKA.TTF   华文行楷（副歌/末句首选）
C:/Windows/Fonts/STKAITI.TTF    华文楷体
C:/Windows/Fonts/FZSTK.TTF      方正舒体
C:/Windows/Fonts/FZYTK.TTF      方正姚体
C:/Windows/Fonts/simkai.ttf     楷体
```

## 3. ASS 头（已验证可用）

```
[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,FZXiuKai,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&HFF000000,0,0,0,0,100,100,2,0,1,4,0,2,60,60,150,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
```

逐字段要点：

- `BorderStyle=1` — 描边模式。**写 3 就是黑底方框，绝对不行**。
- `Shadow=0` — **必须为 0**。非 0 会让字右下方拖灰影，观感是浮雕/重影。
- `BackColour=&HFF000000` — alpha=FF 即全透明。不透明会出底色块。
- `Outline=4` — 这是 ASS 的 1080p 样例起点。按字重与背景微调，单帧核对笔锋和对比度。HTML 字幕的可见细边可从约 2px 起步。
- `Alignment=2` — 底部居中。
- `MarginV=150` — **关键**。72 会让字幕贴到 y=926、距底只剩 3px，长句被下边缘切掉；150 落在 y=850–940，距底 153px。
- 字号 ≥96 时要检查左右各留 80px 边距，长句在 ` ` 或 `，` 处断行，不许词中断。

## 4. 生成脚本的两个转义坑

**Python 普通字符串会把 `\3` 当八进制转义吃掉**，标签静默失效：

```python
# 错：\3 变成控制字符
f'...{{\shad0\bord4\3c&H000000&}}{text}'

# 对：原始字符串
OVERRIDE = r'{\shad0\bord4\1c&HFFFFFF&\3c&H000000&}'
```

**`ffmpeg -vf ass=` 不认 `force_style`**（那是 `subtitles` 滤镜的参数），写了直接失败：

```
Error applying option 'force_style' to filter 'ass': Option not found
```

样式只能写进 ASS 文件本身。

## 5. 单帧验证（改样式后先跑这个，别直接重烧整片）

重烧 205 秒约 5 分钟，实测为一个样式问题白烧 4 遍。先单帧验：

```python
import subprocess

BASE = '04_成片/xxx_nosub.mp4'
FONTS = '03_渲染分镜/hf_full/assets/fonts'
T = 90

# 坑 1：-ss 必须在 -i 之后（输出端 seek）。放前面 ass 滤镜拿到错时间轴，渲出空白帧。
subprocess.run(['ffmpeg','-v','error','-y','-i',BASE,'-ss',str(T),
                '-frames:v','1','_tmp/a.png'], capture_output=True)
subprocess.run(['ffmpeg','-v','error','-y','-i',BASE,'-ss',str(T),
                '-frames:v','1','-vf','ass=_tmp/lyrics.ass:fontsdir=%s'%FONTS,
                '_tmp/b.png'], capture_output=True)

# 坑 2：用差分求包围盒，一次同时验「有没有字幕」+「位置对不对」
r = subprocess.run(['ffmpeg','-v','error','-i','_tmp/a.png','-i','_tmp/b.png',
                    '-filter_complex','blend=all_mode=difference,format=gray',
                    '-f','rawvideo','-'], capture_output=True)
d = r.stdout; W,H = 1920,1080
rows = [y for y in range(H) if sum(1 for v in d[y*W:(y+1)*W] if v>18) > 3]
if rows:
    y0,y1 = min(rows),max(rows)
    print('字幕 y=%d..%d  距底 %dpx' % (y0,y1,H-1-y1))
else:
    print('无差异 —— 字幕没烧上')
```

判读：`距底 <90px` 就是偏低，会被切；正常应在 140–160px。

### 5.1 对比度验（换了颜色就必跑，只看「位置对不对」不够）

上面那套差分只能验「烧上了没 / 位置对不对」，**验不出浅色字压在亮背景上读不清**。实测把字幕做成暖白/浅蓝后，几条压在雪白天空、青灰石墙上，白字与背景只差 42 级亮度，肉眼就是糊成一片。

做法：只裁字幕带，取背景众数亮度与字亮度，算差值。

```python
from collections import Counter
subprocess.run(['ffmpeg','-v','error','-y','-i',SUB,'-ss',str(T),'-frames:v','1',
                '-vf','crop=1920:85:0:855,format=gray','_tmp/q.png'], capture_output=True)
px = list(subprocess.run(['ffmpeg','-v','error','-i','_tmp/q.png','-f','rawvideo','-'],
                         capture_output=True).stdout)
bg = Counter(px).most_common(1)[0][0]      # 背景众数亮度
srt = sorted(px); txt = srt[int(len(srt)*0.98)]  # 字亮度取 98 分位
print('对比差', txt-bg, 'OK' if txt-bg >= 80 else '不足')
```

**红线：字亮度 − 背景众数亮度 ≥ 80。** 低于 80 必须改：深色描边加粗到 6px，或换更深的字色，或给该句加一条沿字形的暗色衬边（**不是**整块半透明底条——那是黑底框，观感差且违反 `BorderStyle=1`）。

**别只看一半**：抽样点要专门挑亮背景的镜（雪地、白天空、石墙、木栈道），深色夜景那几条天然达标，只抽它们会漏。

## 6. 烧录命令

```bash
ffmpeg -y -v error -i 04_成片/xxx_nosub.mp4 \
  -vf "ass=_tmp/lyrics.ass:fontsdir=03_渲染分镜/hf_full/assets/fonts" \
  -c:v libx264 -pix_fmt yuv420p -r 30 -crf 22 -maxrate 2200k -bufsize 4400k \
  -preset medium -tune animation \
  -c:a copy -movflags +faststart \
  04_成片/xxx.mp4
```

`-c:a copy` 免二次编码音轨。**烧字幕前先 `ps aux | grep ffmpeg` 确认没有别的 ffmpeg 在写同一路径**——并发写会整段损坏（`Invalid NAL unit size` / `moov atom not found`）。

## 7. 时间轴铁律

字幕的时间轴来自逐字对齐，**任何美化都不许改时间**。样式改动只在 ASS 的 `Style:` 行和每条的 override 标签里做，`Dialogue:` 的起止时间原样保留。改完用脚本核对一遍：条数不变、无重叠、无重复丢句。
