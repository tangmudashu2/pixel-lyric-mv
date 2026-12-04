#!/usr/bin/env python3
"""
环境预检与项目目录初始化脚本。
检查 ffmpeg / ffprobe / faster-whisper / hyperframes 可用性，
可选校验中文字体是否覆盖完整歌词（零缺字），并初始化标准 5 目录结构。
"""

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

# Chrome / Edge 在 Windows 上默认不写入 PATH，必须回落到常见安装路径，
# 否则 HTML 截图链路会被误报成“没有浏览器”。
BROWSER_CANDIDATES = {
    "chrome": {
        "Windows": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ],
        "Darwin": ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"],
        "Linux": ["/usr/bin/google-chrome", "/usr/bin/google-chrome-stable"],
    },
    "msedge": {
        "Windows": [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ],
        "Darwin": ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"],
        "Linux": ["/usr/bin/microsoft-edge", "/usr/bin/microsoft-edge-stable"],
    },
}


def check_cmd(name: str) -> dict:
    path = shutil.which(name)
    if not path:
        return {"available": False, "path": None, "version": None}
    version = None
    try:
        flag = "-version" if name in ("ffmpeg", "ffprobe") else "--version"
        proc = subprocess.run(
            [path, flag],
            capture_output=True,
            text=True,
            timeout=10,
            errors="replace",
        )
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        version = out[0] if out else None
    except Exception:
        version = "unknown"
    return {"available": True, "path": path, "version": version}


def check_python_pkg(pkg_name: str) -> bool:
    return importlib.util.find_spec(pkg_name) is not None


def find_browser(kind: str) -> dict:
    """先查 PATH，再回落到各平台常见安装路径。"""
    aliases = [kind]
    if kind == "chrome":
        aliases += ["google-chrome", "chrome.exe"]
    elif kind == "msedge":
        aliases += ["microsoft-edge", "msedge.exe"]
    for name in aliases:
        path = shutil.which(name)
        if path:
            return {"available": True, "path": path, "source": "PATH"}
    for cand in BROWSER_CANDIDATES.get(kind, {}).get(platform.system(), []):
        if Path(cand).exists():
            return {"available": True, "path": cand, "source": "install_path"}
    return {"available": False, "path": None, "source": None}


def find_playwright_browsers() -> dict:
    """Playwright 浏览器二进制是否已下载——与 Python 包是否安装是两件事。"""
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
            if not r.is_dir():
                continue
            builds = sorted(p.name for p in r.iterdir() if p.name.startswith("chromium-"))
        except OSError:
            continue
        if builds:
            return {"dir": str(r), "chromium_builds": builds}
    return {}


def check_font_coverage(font_path: Path, lyrics_path: Path) -> dict:
    if not font_path.exists():
        return {"status": "error", "message": f"字体文件不存在: {font_path}"}
    if not lyrics_path.exists():
        return {"status": "error", "message": f"歌词文件不存在: {lyrics_path}"}

    text = lyrics_path.read_text(encoding="utf-8")
    chars = sorted({ch for ch in text if not ch.isspace()})

    if not check_python_pkg("fontTools"):
        return {
            "status": "skipped",
            "message": "未安装 fontTools，跳过字形缺字自动检测（可运行 pip install fonttools 启用）",
            "unique_chars": len(chars),
        }

    from fontTools.ttLib import TTFont  # type: ignore

    tt = TTFont(str(font_path), fontNumber=0)
    family_names = sorted(
        {
            rec.toUnicode().strip()
            for rec in tt["name"].names
            if rec.nameID in (1, 16) and rec.toUnicode().strip()
        }
    )
    cmap = set()
    for table in tt["cmap"].tables:
        if table.isUnicode():
            cmap.update(table.cmap.keys())
    missing = [ch for ch in chars if ord(ch) not in cmap]
    return {
        "status": "pass" if not missing else "fail",
        "font_families": family_names,
        "unique_chars": len(chars),
        "missing_count": len(missing),
        "missing_chars": missing,
    }


def detect_non_system_drives() -> list[dict]:
    drives = []
    if platform.system() == "Windows":
        for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
            root = Path(f"{letter}:\\")
            if root.exists():
                try:
                    usage = shutil.disk_usage(root)
                    drives.append(
                        {
                            "drive": f"{letter}:\\",
                            "free_gb": round(usage.free / (1024**3), 2),
                        }
                    )
                except OSError:
                    pass
    return drives


def scaffold_project(work_root: Path) -> list[str]:
    dirs = [
        work_root / "01_audio",
        work_root / "02_design",
        work_root / "03_project",
        work_root / "04_qa",
        work_root / "05_deliverables" / "shots",
        work_root / "05_deliverables" / "cover",
    ]
    created = []
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
        created.append(str(d))
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description="像素风 MV 技能环境预检与目录初始化")
    parser.add_argument("--init-dir", type=Path, help="初始化标准 5 目录结构的目标路径（推荐非系统盘）")
    parser.add_argument("--font", type=Path, help="待校验的风格化字体文件路径（.ttf/.otf/.ttc）")
    parser.add_argument("--lyrics", type=Path, help="完整歌词文本文件路径（UTF-8）")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    args = parser.parse_args()

    report: dict = {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "tools": {
            "ffmpeg": check_cmd("ffmpeg"),
            "ffprobe": check_cmd("ffprobe"),
            "hyperframes": check_cmd("hyperframes"),
            "node": check_cmd("node"),
            "chrome": find_browser("chrome"),
            "msedge": find_browser("msedge"),
        },
        "playwright_browsers": find_playwright_browsers(),
        "python_packages": {
            "faster_whisper": check_python_pkg("faster_whisper"),
            "fontTools": check_python_pkg("fontTools"),
            "numpy": check_python_pkg("numpy"),
            "PIL": check_python_pkg("PIL"),
            "playwright": check_python_pkg("playwright"),
        },
        "non_system_drives": detect_non_system_drives(),
    }

    if args.font and args.lyrics:
        report["font_coverage"] = check_font_coverage(args.font, args.lyrics)

    if args.init_dir:
        report["scaffolded_dirs"] = scaffold_project(args.init_dir)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("=== 环境预检结果 ===")
        for k, v in report["tools"].items():
            mark = "OK" if v["available"] else "MISSING"
            detail = v.get("version") or v.get("path") or "未找到"
            if v.get("source") == "install_path":
                detail = f"{detail}（按安装路径找到，未在 PATH 中）"
            print(f"  [{mark}] {k}: {detail}")
        for k, ok in report["python_packages"].items():
            mark = "OK" if ok else "MISSING"
            print(f"  [{mark}] python/{k}")
        pw = report.get("playwright_browsers") or {}
        if pw:
            print(f"  [OK] playwright 浏览器已下载: {pw['dir']} (chromium: {', '.join(pw['chromium_builds']) or '无'})")
        if not report["python_packages"].get("playwright"):
            if pw:
                print("  [INFO] playwright 浏览器已就绪，但 Python 包缺失：只需 pip install playwright，无需再 playwright install")
            else:
                print("  [INFO] playwright 缺失，HTML 截图路径不可用：pip install playwright && python -m playwright install chromium")
        if report["non_system_drives"]:
            drives_str = ", ".join(
                f"{d['drive']} ({d['free_gb']} GB 可用)" for d in report["non_system_drives"]
            )
            print(f"  [INFO] 可用非系统盘: {drives_str}")
        if "font_coverage" in report:
            fc = report["font_coverage"]
            print(f"  [FONT] 状态={fc['status']} {fc.get('message', '')}")
            if fc.get("font_families"):
                print(f"         实际内嵌 font-family: {', '.join(fc['font_families'])}")
            if fc.get("missing_chars"):
                print(f"         缺失字符({fc['missing_count']}): {''.join(fc['missing_chars'])}")
        if "scaffolded_dirs" in report:
            print(f"  [INIT] 已初始化目录树: {args.init_dir}")

    if not (report["tools"]["ffmpeg"]["available"] and report["tools"]["ffprobe"]["available"]):
        return 1
    if report.get("font_coverage", {}).get("status") == "fail":
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
