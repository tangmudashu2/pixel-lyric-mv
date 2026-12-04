# 一键环境配置手册（HyperFrames / Remotion / Python 像素管线）

本技能支持 **HyperFrames**、**Remotion** 与 **Python（NumPy + Pillow + FFmpeg）** 三种渲染引擎。新机器首次使用前，先运行环境预检，再按需执行对应引擎的一键配置命令即可。

---

## 0. 一键检测与自动配置（推荐，支持国内镜像 `--cn-mirror`）

```bash
# 1. 检测当前机器缺什么
python scripts/check_env.py

# 2. 国内网络推荐加上 --cn-mirror（自动切换 npmmirror / 清华 PyPI / hf-mirror）
python scripts/setup_env.py --engine hyperframes --cn-mirror --dry-run

# 3. 确认后一键安装 Python 依赖 + HyperFrames（含浏览器环境自检）
python scripts/setup_env.py --engine hyperframes --cn-mirror

# 或：一键初始化 Remotion 工程（走国内 npm 镜像）
python scripts/setup_env.py --engine remotion --cn-mirror --project-dir "<work_root>/03_project"

# 或：仅安装 Python 纯代码像素渲染依赖（无需 Node.js，走清华 PyPI 镜像）
python scripts/setup_env.py --engine python --cn-mirror
```

---

## 国内网络镜像源速查表（无需科学上网）

| 场景 | 国内官方/高校镜像地址 | 一键使用方式 |
| :--- | :--- | :--- |
| **npm / HyperFrames / Remotion** | 淘宝 npmmirror：`https://registry.npmmirror.com` | `npm install -g hyperframes --registry=https://registry.npmmirror.com` |
| **Python / PyPI 依赖** | 清华 TUNA：`https://pypi.tuna.tsinghua.edu.cn/simple`（备选阿里云 `https://mirrors.aliyun.com/pypi/simple/`） | `pip install -i https://pypi.tuna.tsinghua.edu.cn/simple faster-whisper numpy pillow fonttools` |
| **faster-whisper 语音模型下载** | HF-Mirror：`https://hf-mirror.com` | PowerShell: `$env:HF_ENDPOINT="https://hf-mirror.com"`<br>Bash: `export HF_ENDPOINT=https://hf-mirror.com` |
| **Node.js 安装包** | npmmirror：`https://npmmirror.com/mirrors/node/`<br>清华 TUNA：`https://mirrors.tuna.tsinghua.edu.cn/nodejs-release/` | 下载对应系统 LTS 安装包（v22+） |
| **Python 安装包** | npmmirror：`https://npmmirror.com/mirrors/python/` | 下载 Python 3.12 安装包 |
| **无头浏览器（Chrome / Playwright）** | npmmirror：`https://npmmirror.com/mirrors/chrome-for-testing` / `https://npmmirror.com/mirrors/playwright` | `setup_env.py --cn-mirror` 会自动注入对应下载镜像环境变量 |

> **提示**：`npx skills add heygen-com/hyperframes` 会直接访问 GitHub；国内若拉取超时，可只用 `npm install -g hyperframes --registry=https://registry.npmmirror.com` 安装 CLI，无需额外拉取 GitHub 技能仓库。

---

## 1. 基础必备工具（全引擎通用）

| 工具 | 官方地址 | Windows 一键安装 | macOS 一键安装 |
| :--- | :--- | :--- | :--- |
| **FFmpeg / FFprobe** | https://ffmpeg.org/ | `winget install Gyan.FFmpeg` | `brew install ffmpeg` |
| **Node.js (v22+)**（使用 HyperFrames / Remotion 时必需） | https://nodejs.org/ | `winget install OpenJS.NodeJS.LTS` | `brew install node@22` |
| **Python (3.10+)**（逐字对齐、验收脚本与纯像素渲染必需） | https://www.python.org/ | `winget install Python.Python.3.12` | `brew install python@3.12` |

**Python 核心依赖一键安装**：
```bash
pip install faster-whisper numpy pillow fonttools
```
> 说明：`faster-whisper` 用于歌词逐字时间轴对齐；`fonttools` 用于中文字体**零缺字**覆盖率检测；`numpy` + `pillow` 用于纯代码像素资产与动画渲染。

---

## 2. 引擎 A：HyperFrames（HTML/CSS/Canvas 2.5D 视差合成，推荐）

- **官方仓库**：https://github.com/heygen-com/hyperframes （Apache 2.0 开源）
- **前置要求**：Node.js 22+、FFmpeg
- **一键安装命令**：
  ```bash
  # 方式 1：全局安装 CLI（推荐）
  npm install -g hyperframes

  # 方式 2：为 AI Coding Agent 一键安装官方 HyperFrames 技能包
  npx skills add heygen-com/hyperframes

  # 安装后自检 & 自动补齐无头浏览器
  npx hyperframes doctor
  npx hyperframes browser ensure
  ```
- **常用工作流命令**：
  ```bash
  npx hyperframes init "<work_root>/03_project" --skip-skills
  npx hyperframes preview
  npx hyperframes render --quality delivery -o "<work_root>/05_deliverables/out.mp4"
  ```

---

## 3. 引擎 B：Remotion（React 组件化视频工程）

- **官方网站**：https://www.remotion.dev/
- **官方仓库**：https://github.com/remotion-dev/remotion
- **前置要求**：Node.js 20+（推荐 22+）、FFmpeg
- **一键创建工程命令**：
  ```bash
  # 非交互式一键生成空白 Remotion 工程
  npx create-video@latest --yes --blank "<work_root>/03_project"

  # 进入工程并启动 Studio 可视化预览
  cd "<work_root>/03_project"
  npx remotion studio
  ```
- **常用渲染命令**：
  ```bash
  npx remotion render <CompositionId> "<work_root>/05_deliverables/out.mp4" --codec=h264 --crf=22
  ```

---

## 4. 引擎 C：Python + NumPy + Pillow + FFmpeg（高密度纯像素多进程管线）

- **适用场景**：无需 Node.js / 浏览器环境，直接在原生 `320×180`（`6×`）或 `480×270`（`4×`）逻辑像素网格上进行多进程渲染与 FFmpeg 管道压制（`examples/` 中 EP003 / EP008 / EP009 均采用此管线实测通过）。
- **一键安装命令**：
  ```bash
  pip install numpy pillow faster-whisper fonttools
  ```
