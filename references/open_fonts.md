# 开源可商用中文字体清单（像素风歌词 MV 推荐）

为避免商业字体版权风险与静默回退到系统默认黑体，优先从以下**免费可商用（OFL 1.1 / Apache 2.0）**风格化中文字体中按曲风挑选，并在制作前用 `scripts/check_env.py --font <ttf/otf> --lyrics <lyrics.txt>` 确认**零缺字**与**实际命中的 CSS `font-family` 名称**。

| 字体名称 | 常见 CSS `font-family` | 开源协议 | 适用曲风与气质 | 获取地址 |
| :--- | :--- | :--- | :--- | :--- |
| **霞鹜文楷**（LXGW WenKai） | `"LXGW WenKai"`, `"LXGW WenKai GB"` | OFL 1.1（免费商用） | 治愈民谣、校园青春、抒情叙事、书信感（极推荐） | https://github.com/lxgw/LxgwWenKai |
| **思源宋体**（Noto Serif SC / Source Han Serif） | `"Noto Serif SC"`, `"Source Han Serif SC"` | OFL 1.1（免费商用） | 电影感抒情、摇滚叙事、文艺版画、雨夜情绪 | https://github.com/adobe-fonts/source-han-serif |
| **思源黑体**（Noto Sans SC / Source Han Sans） | `"Noto Sans SC"`, `"Source Han Sans SC"` | OFL 1.1（免费商用） | 现代都市、极简刊物风、赛博/电子 | https://github.com/adobe-fonts/source-han-sans |
| **得意黑**（Smiley Sans） | `"Smiley Sans"` | OFL 1.1（免费商用） | 复古流行、元气轻快、斜体动感标题与封面 | https://github.com/atelier-anchor/smiley-sans |
| **缝合像素字体**（Fusion Pixel） | `"Fusion Pixel 12px Proportional zh_hans"` | OFL 1.1（免费商用） | 纯正复古像素、RPG 对话框、像素水印与 UI 彩蛋 | https://github.com/TakWolf/fusion-pixel-font |
| **站酷系列**（站酷文艺体 / 快乐体 / 小薇 LOGO 体） | `"zcool-gdh"`, `"ZCOOL XiaoWei"` | 免费商用（站酷授权） | 温暖轻快、文艺标题、3:4 竖屏海报大字 | https://www.zcool.com.cn/special/zcoolfonts/ |
| **朱雀仿宋**（Zhuque Fangsong） | `"Zhuque Fangsong"` | OFL 1.1（免费商用） | 诗意古风、胶片文艺、细腻留白 | https://github.com/TrionesType/zhuque |

---

## 字体避坑检查清单

1. **先测零缺字**：部分艺术字/手书体对生僻字、繁体字或全角标点覆盖不全，必须运行：
   ```bash
   python scripts/check_env.py --font "<font_file.ttf>" --lyrics "<work_root>/01_audio/lyrics.txt"
   ```
2. **确认 CSS 真正命中**：`check_env.py` 会直接打印该字体文件内嵌的真实 `font-family` 名称；HTML/SVG 中必须使用 `@font-face` 引入本地字体文件或使用该精确家族名，避免浏览器静默回退到系统默认字体。
3. **慎用未授权商业字体**：Windows/macOS 预装的方正、汉仪、华文、微软雅黑等字体在公开商业发布时可能涉及授权问题；如非个人学习测试或已购授权，统一优先选用上表开源可商用字体。
