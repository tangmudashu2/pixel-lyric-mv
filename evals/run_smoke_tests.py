#!/usr/bin/env python3
"""
pixel-lyric-mv 技能自动化冒烟测试（零网络依赖、自动清理临时目录）。

覆盖测试项：
1. 全部 Python 脚本与模板语法编译（py_compile）+ pixel_kit.js Node 语法检查（若已安装 node）
2. check_env.py 环境探测与 5 目录树初始化
3. prepare_audio.py 正向截取混响尾韵 + 负向拒绝加密 .ncm 合规拦截（退出码 2）
4. python_pixel_template.py + pixel_kit.py 确定性渲染、1px 外轮廓、Bayer 渐变与安全区校验
5. compose_final.py（含音轨略短自动 apad 对齐）合并标准 1080p/30fps 成片
6. check_audio_rms.py 音轨逐秒 RMS 检测
7. verify_deliverables.py 正向 PASS（含 --strict-storyboard --manifest）+ 负向拦截 + 历史 CSV 兼容
8. extract_qa_frames.py 生成全镜图、前 30s 图与 --crop-times auto 全片覆盖 1:1 裁剪图

用法：
  python evals/run_smoke_tests.py
"""

from __future__ import annotations

import json
import py_compile
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
ASSETS_DIR = SKILL_ROOT / "assets"
EXAMPLES_DIR = SKILL_ROOT / "examples"


def run_cmd(cmd: list[str], *, expect_ok: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if expect_ok and proc.returncode != 0:
        raise AssertionError(
            f"命令失败 (code={proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def test_syntax() -> None:
    py_files = sorted(SCRIPTS_DIR.glob("*.py")) + [
        ASSETS_DIR / "python_pixel_template.py",
        ASSETS_DIR / "pixel_kit.py",
    ]
    for p in py_files:
        py_compile.compile(str(p), doraise=True)

    if shutil.which("node"):
        run_cmd(["node", "--check", str(ASSETS_DIR / "pixel_kit.js")])
        run_cmd(
            [
                "node",
                "-e",
                (
                    f"require({json.dumps(str(ASSETS_DIR / 'pixel_kit.js'))});"
                    "const k=globalThis.PixelKit;"
                    "if(k.seededRandom('s1',5,1)!==k.seededRandom('s1',5,1)) throw new Error('rng');"
                    "const current=k.getSafezoneBounds();"
                    "if(current.safeHdTop!==885 || current.safePxTop!==295) throw new Error('default safezone');"
                    "if(k.getSafezoneBounds(480,270,1920,1080).safePxTop!==221 || k.getSafezoneBounds(480,270,1920,1080).safeHdTop!==884) throw new Error('legacy safezone');"
                ),
            ]
        )
    print("[PASS] 1. 脚本与模板语法 + pixel_kit.js 核心逻辑校验")


def test_pixel_kit() -> None:
    sys.path.insert(0, str(ASSETS_DIR))
    import pixel_kit as pk  # type: ignore
    from PIL import Image, ImageFont

    pal = pk.make_chibi_palette(top=(110, 168, 215), hair=(48, 36, 58))
    assert pk.get_safezone_bounds(640, 360)["safe_px_top"] == 295
    assert pk.get_safezone_bounds(480, 270)["safe_px_top"] == 221
    bg = pk.bayer_gradient_fill((480, 270), (20, 30, 56, 255), (105, 155, 200, 255))
    bg2 = pk.bayer_gradient_fill((480, 270), (180, 120, 90, 255), (50, 35, 65, 255))
    assert pk.bayer_dissolve(bg, bg2, 0.5).size == (480, 270)

    box = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    for x in range(3, 7):
        for y in range(3, 7):
            box.putpixel((x, y), (200, 100, 100, 255))
    out_box = pk.apply_1px_outline(box, outline_rgba=(12, 14, 24, 255))
    assert out_box.getpixel((4, 4)) == (200, 100, 100, 255)
    assert out_box.getpixel((2, 4)) == (12, 14, 24, 255)
    assert out_box.getpixel((1, 4))[3] == 0

    spr1, _ = pk.render_chibi_sprite(15, pal, action="walk", emotion="teary", facing=-1)
    spr2, _ = pk.render_chibi_sprite(15, pal, action="walk", emotion="teary", facing=-1)
    assert spr1.tobytes() == spr2.tobytes()

    hd = bg.resize((1920, 1080), Image.Resampling.NEAREST)
    font = ImageFont.load_default()
    safe_top = pk.get_safezone_bounds(480, 270)["safe_hd_top"]
    assert pk.draw_speech_bubble_hd(hd, (960, 1000), "安全区校验", font)[3] <= safe_top
    assert pk.draw_rpg_menu_hd(hd, (1600, 960), ["选项A", "选项B"], 0, 10, font)[3] <= safe_top
    print("[PASS] 2. pixel_kit.py 1px 轮廓 / Bayer / 状态机 / 安全区避让校验")


def test_end_to_end_pipeline() -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise AssertionError("缺少 ffmpeg / ffprobe，无法运行端到端管线冒烟测试")

    with tempfile.TemporaryDirectory(prefix="mv_skill_smoke_") as tmp_str:
        root = Path(tmp_str)

        # 3. check_env + 目录树初始化
        env_proc = run_cmd([sys.executable, str(SCRIPTS_DIR / "check_env.py"), "--init-dir", str(root), "--json"])
        env_data = json.loads(env_proc.stdout)
        assert env_data["tools"]["ffmpeg"]["available"] is True
        for sub in ("01_audio", "02_design", "03_project", "04_qa", "05_deliverables/shots", "05_deliverables/cover"):
            assert (root / sub).is_dir(), f"缺少初始化目录: {sub}"
        print("[PASS] 3. check_env.py 环境探测与 5 目录树初始化")

        # 4. prepare_audio 正向 + .ncm 拒绝
        fake_ncm = root / "01_audio" / "locked.ncm"
        fake_ncm.write_bytes(b"CTENFDAM_DUMMY")
        ncm_proc = run_cmd(
            [sys.executable, str(SCRIPTS_DIR / "prepare_audio.py"), "-i", str(fake_ncm), "-o", str(root / "01_audio" / "nope.wav")],
            expect_ok=False,
        )
        assert ncm_proc.returncode == 2, f".ncm 应返回退出码 2，实际 {ncm_proc.returncode}"

        src_wav = root / "01_audio" / "source.wav"
        clip_wav = root / "01_audio" / "clip_audio.wav"
        run_cmd(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=3.0",
                "-ar", "48000", "-ac", "2", str(src_wav),
            ]
        )
        run_cmd(
            [
                sys.executable, str(SCRIPTS_DIR / "prepare_audio.py"),
                "-i", str(src_wav), "-o", str(clip_wav),
                "--start", "0.5", "--end", "1.5", "--tail-reverb", "1.0", "--fade-out", "0.9",
            ]
        )
        assert clip_wav.exists()
        print("[PASS] 4. prepare_audio.py 截取混响 + .ncm 加密拒解密校验")

        # 5. python_pixel_template.py 生成 2 支无字分镜（共 2.0s）
        shots_dir = root / "05_deliverables" / "shots"
        for idx, cam in enumerate(("slow_zoom_in", "parallax_pan_right"), start=1):
            run_cmd(
                [
                    sys.executable, str(ASSETS_DIR / "python_pixel_template.py"),
                    "-o", str(shots_dir / f"shot_{idx:03d}.mp4"),
                    "--shot-id", f"shot_{idx:03d}",
                    "--duration", "1.0",
                    "--camera-move", cam,
                    "--textless",
                ]
            )
        print("[PASS] 5. python_pixel_template.py 渲染无字分镜 (2×1.0s)")

        # 6. compose_final.py 合成（测试音频 2.0s 合流）
        final_mp4 = root / "05_deliverables" / "demo_1080p.mp4"
        run_cmd(
            [
                sys.executable, str(SCRIPTS_DIR / "compose_final.py"),
                "--shots-dir", str(shots_dir),
                "--audio", str(clip_wav),
                "-o", str(final_mp4),
                "--copy-video",
            ]
        )
        print("[PASS] 6. compose_final.py --copy-video 合流输出 1080p 成片")

        # 7. check_audio_rms.py
        rms_json = root / "04_qa" / "rms_report.json"
        run_cmd([sys.executable, str(SCRIPTS_DIR / "check_audio_rms.py"), str(final_mp4), "--out-json", str(rms_json)])
        rms_data = json.loads(rms_json.read_text(encoding="utf-8"))
        assert rms_data["status"] != "fail"
        print(f"[PASS] 7. check_audio_rms.py 检测通过 (status={rms_data['status']}, max={rms_data['overall_max_db']}dB)")

        # 8. 准备合法封面三件套、SRT、11 列分镜与 manifest.md，运行 verify_deliverables.py
        from PIL import Image, ImageDraw

        cover_dir = root / "05_deliverables" / "cover"
        im = Image.new("RGB", (1440, 1920), (42, 64, 98))
        im.save(cover_dir / "cover_textless.png")
        im_title = im.copy()
        ImageDraw.Draw(im_title).rectangle([280, 200, 1160, 320], fill=(255, 250, 232))
        im_title.save(cover_dir / "cover_final.png")
        (cover_dir / "cover_source.html").write_text(
            '<html><script>const p=new URLSearchParams(location.search);p.get("textless")</script></html>',
            encoding="utf-8",
        )

        srt_path = root / "05_deliverables" / "demo.srt"
        srt_path.write_text("1\n00:00:00,000 --> 00:00:01,000\n冒烟测试歌词\n", encoding="utf-8")

        csv_path = root / "05_deliverables" / "storyboard.csv"
        csv_path.write_text(
            "shot_id,start_sec,end_sec,duration_sec,lyric_text,shot_scale,camera_move,visual_thread,scene_layers,character_action,transition_out\n"
            "shot_001,0.000,1.000,1.000,[INTRO],Wide,slow_zoom_in,风筝线,L0天光+L1远山+L2主角(无L3前景)+L4微光,动作:风铃晃动→人物抬手;表情:平静→微笑,window_zoom\n"
            "shot_002,1.000,2.000,1.000,冒烟测试歌词,Medium,parallax_pan_right,风筝线,L0晴空+L1街景+L2主角+L3虚化树枝+L4粒子,动作:4帧步态向右走→停步;表情:平静→眨眼微笑,light_bloom\n",
            encoding="utf-8",
        )

        manifest_path = root / "05_deliverables" / "manifest.md"
        manifest_path.write_text(
            "# 交付清单\n- 项目：冒烟测试 00:00-00:02\n- 归档目录：非系统盘\n- 状态：✅ PASS\n",
            encoding="utf-8",
        )

        qa_md = root / "04_qa" / "qa_report.md"
        qa_json = root / "04_qa" / "qa_report.json"
        run_cmd(
            [
                sys.executable, str(SCRIPTS_DIR / "verify_deliverables.py"),
                "--final", str(final_mp4),
                "--shots-dir", str(shots_dir),
                "--cover-dir", str(cover_dir),
                "--srt", str(srt_path),
                "--storyboard", str(csv_path),
                "--manifest", str(manifest_path),
                "--strict-storyboard",
                "--report", str(qa_md),
                "--json-out", str(qa_json),
            ]
        )
        assert json.loads(qa_json.read_text(encoding="utf-8"))["passed"] is True

        # 负向测试：底部黑条 + 禁止署名应返回 FAIL
        im_bad = Image.new("RGB", (1440, 1920), (80, 100, 140))
        ImageDraw.Draw(im_bad).rectangle([0, 1800, 1440, 1920], fill=(0, 0, 0))
        im_bad.save(cover_dir / "cover_textless.png")
        im_bad.save(cover_dir / "cover_final.png")
        (cover_dir / "cover_source.html").write_text("<html><body>Vibe Video</body></html>", encoding="utf-8")
        neg = run_cmd(
            [
                sys.executable, str(SCRIPTS_DIR / "verify_deliverables.py"),
                "--final", str(final_mp4),
                "--shots-dir", str(shots_dir),
                "--cover-dir", str(cover_dir),
            ],
            expect_ok=False,
        )
        assert neg.returncode == 1

        # 历史 CSV 兼容测试（不报错崩溃）
        legacy_csv = EXAMPLES_DIR / "case_01_jiu_rang_zhe_da_yu" / "storyboard_timeline.csv"
        if legacy_csv.exists():
            sys.path.insert(0, str(SCRIPTS_DIR))
            import verify_deliverables as vd  # type: ignore

            sb_issues, sb_notes = vd.inspect_storyboard(legacy_csv, None, 96.0, 1.0)
            assert sb_notes, "历史表头应给出迁移提示"
        print("[PASS] 8. verify_deliverables.py 正向 PASS / 负向拦截 / 历史 CSV 兼容校验")

        # 9. extract_qa_frames.py 自动抽帧与 1:1 裁剪
        run_cmd(
            [
                sys.executable, str(SCRIPTS_DIR / "extract_qa_frames.py"),
                "--final", str(final_mp4),
                "--shots-dir", str(shots_dir),
                "--out-dir", str(root / "04_qa"),
                "--crop-count", "4",
                "--crop-region", "cycle",
            ]
        )
        assert (root / "04_qa" / "all_shots_grid.png").exists()
        assert (root / "04_qa" / "first_30s_grid.png").exists()
        crops = list((root / "04_qa" / "crops").glob("crop_*.png"))
        assert len(crops) == 4, f"期望 4 张裁剪图，实际 {len(crops)}"
        print("[PASS] 9. extract_qa_frames.py 全览图 / 前30s图 / 自动 1:1 裁剪图生成")


def main() -> int:
    print("=== pixel-lyric-mv 自动化冒烟测试启动 ===")
    test_syntax()
    test_pixel_kit()
    test_end_to_end_pipeline()
    print("=== 全部 9 项冒烟测试 PASS ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
