#!/usr/bin/env python3
"""
一键环境配置脚本（支持 HyperFrames / Remotion / Python 像素管线）。
默认安全透明：支持 --dry-run 仅打印将要执行的官方安装命令与下载链接；
实际运行时只调用官方包管理器（pip / npm / npx / winget），并在完成后复检环境。

注意：HTML 渲染路径（capture_frames.py --html）依赖 Python playwright，
本脚本会顺带装上 Python 包；浏览器二进制已存在时不会重复下载。
"""

import argparse
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

OFFICIAL_LINKS = {
    "ffmpeg": "https://ffmpeg.org/",
    "node": "https://nodejs.org/",
    "python": "https://www.python.org/",
    "hyperframes": "https://github.com/heygen-com/hyperframes",
    "remotion": "https://www.remotion.dev/",
}

CN_MIRRORS = {
    "npm_registry": "https://registry.npmmirror.com",
    "pypi_index": "https://pypi.tuna.tsinghua.edu.cn/simple",
    "hf_endpoint": "https://hf-mirror.com",
    "node_download": "https://npmmirror.com/mirrors/node/",
    "python_download": "https://npmmirror.com/mirrors/python/",
    "playwright_host": "https://npmmirror.com/mirrors/playwright",
    "chrome_base_url": "https://npmmirror.com/mirrors/chrome-for-testing",
}

PYTHON_DEPS = ["numpy", "pillow", "faster-whisper", "fonttools"]
PYTHON_IMPORT_MAP = {
    "numpy": "numpy",
    "pillow": "PIL",
    "faster-whisper": "faster_whisper",
    "fonttools": "fontTools",
}


def has_cmd(name: str) -> bool:
    return shutil.which(name) is not None


def has_pkg(pkg_pip_name: str) -> bool:
    mod = PYTHON_IMPORT_MAP.get(pkg_pip_name, pkg_pip_name)
    return importlib.util.find_spec(mod) is not None


def playwright_browsers_dir() -> Path | None:
    """返回已下载的 Playwright 浏览器目录（找不到返回 None）。"""
    roots: list[Path] = []
    env_dir = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if env_dir:
        roots.append(Path(env_dir))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        roots.append(Path(local) / "ms-playwright")
    roots.append(Path.home() / ".cache" / "ms-playwright")
    for r in roots:
        try:
            if r.is_dir() and any(p.name.startswith("chromium-") for p in r.iterdir()):
                return r
        except OSError:
            continue
    return None


def run_step(
    desc: str,
    cmd: list[str],
    dry_run: bool,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> bool:
    cmd_str = " ".join(f'"{c}"' if " " in c else c for c in cmd)
    if dry_run:
        print(f"  [DRY-RUN] {desc}\n            -> {cmd_str}")
        return True
    print(f"  [RUN] {desc}\n        -> {cmd_str}")
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env)
    if proc.returncode != 0:
        print(f"  [FAIL] 退出码 {proc.returncode}: {desc}")
        return False
    print(f"  [OK] {desc}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="像素风歌词 MV 技能一键环境配置（HyperFrames / Remotion / Python）"
    )
    parser.add_argument(
        "--engine",
        choices=["hyperframes", "remotion", "python", "all"],
        default="hyperframes",
        help="选择要配置的渲染引擎（默认: hyperframes）",
    )
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=None,
        help="当 --engine 包含 remotion 时，指定一键初始化 Remotion 工程的目标目录",
    )
    parser.add_argument(
        "--install-hf-skill",
        action="store_true",
        help="顺带执行 npx skills add heygen-com/hyperframes 安装官方 HyperFrames Agent Skill",
    )
    parser.add_argument(
        "--cn-mirror",
        action="store_true",
        help="启用国内镜像加速（npmmirror / 清华 PyPI / hf-mirror / Playwright 国内镜像）",
    )
    parser.add_argument(
        "--skip-playwright",
        action="store_true",
        help="跳过 Playwright 安装（仅用纯 Python 渲染路径时可选）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅打印将要执行的安装命令与缺失项提示，不实际修改系统环境",
    )
    args = parser.parse_args()

    is_win = platform.system() == "Windows"
    is_mac = platform.system() == "Darwin"

    run_env = os.environ.copy()
    if args.cn_mirror:
        run_env["npm_config_registry"] = CN_MIRRORS["npm_registry"]
        run_env["HF_ENDPOINT"] = CN_MIRRORS["hf_endpoint"]
        run_env["PLAYWRIGHT_DOWNLOAD_HOST"] = CN_MIRRORS["playwright_host"]
        run_env["PUPPETEER_DOWNLOAD_BASE_URL"] = CN_MIRRORS["chrome_base_url"]

    print(f"=== 一键环境配置（engine={args.engine}, cn_mirror={args.cn_mirror}, dry_run={args.dry_run}）===")
    if args.cn_mirror:
        print(f"  [MIRROR] npm={CN_MIRRORS['npm_registry']}")
        print(f"  [MIRROR] pypi={CN_MIRRORS['pypi_index']}")
        print(f"  [MIRROR] hf={CN_MIRRORS['hf_endpoint']}")

    # 1. 检查基础系统工具（ffmpeg / node）
    missing_base = []
    if not has_cmd("ffmpeg") or not has_cmd("ffprobe"):
        missing_base.append(
            (
                "FFmpeg / FFprobe",
                OFFICIAL_LINKS["ffmpeg"],
                "winget install Gyan.FFmpeg" if is_win else ("brew install ffmpeg" if is_mac else "sudo apt install ffmpeg"),
            )
        )
    need_node = args.engine in ("hyperframes", "remotion", "all")
    if need_node and (not has_cmd("node") or not has_cmd("npm") or not has_cmd("npx")):
        node_url = CN_MIRRORS["node_download"] if args.cn_mirror else OFFICIAL_LINKS["node"]
        missing_base.append(
            (
                "Node.js (v22+)",
                node_url,
                "winget install OpenJS.NodeJS.LTS" if is_win else ("brew install node@22" if is_mac else "请参考镜像/官网安装 Node.js 22+"),
            )
        )

    if missing_base:
        print("\n[!] 检测到以下系统级基础工具缺失，请先安装并重启终端：")
        for name, url, hint in missing_base:
            print(f"    - {name}\n      下载地址: {url}\n      一键命令: {hint}")
        if not args.dry_run:
            return 2

    all_ok = True

    # 2. 安装缺失的 Python 依赖
    missing_py = [pkg for pkg in PYTHON_DEPS if not has_pkg(pkg)]
    if missing_py:
        pip_cmd = [sys.executable, "-m", "pip", "install"]
        if args.cn_mirror:
            pip_cmd += ["-i", CN_MIRRORS["pypi_index"]]
        pip_cmd += missing_py
        ok = run_step(
            f"安装 Python 依赖 ({', '.join(missing_py)})",
            pip_cmd,
            args.dry_run,
            env=run_env,
        )
        all_ok = all_ok and ok
    else:
        print("  [SKIP] Python 核心依赖已全部就绪 (numpy, pillow, faster-whisper, fonttools)")

    # 2b. Playwright：HTML 渲染路径的截图依赖（capture_frames.py --html）
    if args.skip_playwright:
        print("  [SKIP] 按 --skip-playwright 跳过 Playwright（仅纯 Python 渲染路径可跳过）")
    else:
        if has_pkg("playwright"):
            print("  [SKIP] python playwright 已安装")
        else:
            pip_cmd = [sys.executable, "-m", "pip", "install"]
            if args.cn_mirror:
                pip_cmd += ["-i", CN_MIRRORS["pypi_index"]]
            pip_cmd.append("playwright")
            ok = run_step(
                "安装 python playwright（HTML 截图依赖）",
                pip_cmd,
                args.dry_run,
                env=run_env,
            )
            all_ok = all_ok and ok
        pw_dir = playwright_browsers_dir()
        if pw_dir:
            print(f"  [SKIP] Playwright 浏览器已下载: {pw_dir}")
        else:
            ok = run_step(
                "下载 Playwright chromium 浏览器",
                [sys.executable, "-m", "playwright", "install", "chromium"],
                args.dry_run,
                env=run_env,
            )
            all_ok = all_ok and ok

    npm_cmd = "npm.cmd" if is_win else "npm"
    npx_cmd = "npx.cmd" if is_win else "npx"

    # 3. 配置 HyperFrames
    if args.engine in ("hyperframes", "all"):
        print(f"\n--- 配置 HyperFrames（官方仓库: {OFFICIAL_LINKS['hyperframes']}）---")
        if not has_cmd("hyperframes"):
            hf_install = [npm_cmd, "install", "-g", "hyperframes"]
            if args.cn_mirror:
                hf_install.append(f"--registry={CN_MIRRORS['npm_registry']}")
            ok = run_step("全局安装 HyperFrames CLI", hf_install, args.dry_run, env=run_env)
            all_ok = all_ok and ok
        else:
            print("  [SKIP] hyperframes 已安装")

        ok = run_step("补齐 HyperFrames 无头浏览器环境", [npx_cmd, "hyperframes", "browser", "ensure"], args.dry_run, env=run_env)
        all_ok = all_ok and ok

        if args.install_hf_skill:
            ok = run_step(
                "安装官方 HyperFrames Agent Skill（需访问 GitHub）",
                [npx_cmd, "skills", "add", "heygen-com/hyperframes"],
                args.dry_run,
                env=run_env,
            )
            all_ok = all_ok and ok

    # 4. 配置 Remotion
    if args.engine in ("remotion", "all"):
        print(f"\n--- 配置 Remotion（官网: {OFFICIAL_LINKS['remotion']}）---")
        if args.project_dir is None:
            print("  [INFO] 未指定 --project-dir，跳过工程脚手架创建。")
            reg_hint = f"npm_config_registry={CN_MIRRORS['npm_registry']} " if args.cn_mirror else ""
            print(f'         需要创建工程时运行: {reg_hint}npx create-video@latest --yes --blank "<work_root>/03_project"')
        else:
            if args.project_dir.exists() and any(args.project_dir.iterdir()):
                print(f"  [SKIP] 目标目录非空，跳过初始化: {args.project_dir}")
            else:
                ok = run_step(
                    f"初始化 Remotion 空白工程至 {args.project_dir}",
                    [npx_cmd, "create-video@latest", "--yes", "--blank", str(args.project_dir)],
                    args.dry_run,
                    env=run_env,
                )
                all_ok = all_ok and ok

    # 5. 复检
    check_script = Path(__file__).parent / "check_env.py"
    if not args.dry_run and check_script.exists():
        print("\n--- 配置完成后环境复检 ---")
        subprocess.run([sys.executable, str(check_script)])

    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
