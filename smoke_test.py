#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
smoke_test.py — Test khoi (khong can pytest) cho monicard-media.

Tao 1 clip synth bang ffmpeg lavfi roi chay CA HAI pipeline qua CLI:
  - monicard_gif.py : 1-shot -> GIF va MP4 (+ .cutscript.json)
  - mc.py           : workflow -> contact sheet + render (GIF) tu scenario nho

Chi kiem tra "chay duoc va ra file khong rong" (smoke), khong so pixel.
Dung lam moc truoc/sau khi refactor. Chay:  python smoke_test.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def _run(cmd, **kw):
    print("  $ " + " ".join(str(c) for c in cmd))
    r = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                       errors="replace", **kw)
    if r.returncode != 0:
        print(r.stdout)
        raise SystemExit(f"[FAIL] lenh loi ({r.returncode})")
    return r.stdout


def _assert_file(path, min_bytes=256):
    if not os.path.exists(path):
        raise SystemExit(f"[FAIL] thieu file: {path}")
    sz = os.path.getsize(path)
    if sz < min_bytes:
        raise SystemExit(f"[FAIL] file qua nho ({sz}B): {path}")
    print(f"  [ok] {path}  ({sz} B)")


def make_clip(path):
    """Clip 6s 1280x720 co chuyen dong + am thanh (co highlight de detect)."""
    _run([
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=6",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
        path,
    ])


def main():
    tmp = tempfile.mkdtemp(prefix="monicard_smoke_")
    clip = os.path.join(tmp, "clip.mp4")
    print(f"[smoke] workdir: {tmp}")
    try:
        print("[1] tao clip synth")
        make_clip(clip)
        _assert_file(clip)

        print("[2] monicard_gif.py -> GIF")
        gif = os.path.join(tmp, "out.gif")
        _run([PY, "monicard_gif.py", clip, "--start", "1", "--duration", "2",
              "-o", gif])
        _assert_file(gif)
        _assert_file(os.path.splitext(gif)[0] + ".cutscript.json")

        print("[3] monicard_gif.py -> MP4")
        mp4 = os.path.join(tmp, "out.mp4")
        _run([PY, "monicard_gif.py", clip, "--start", "1", "--duration", "2",
              "--format", "mp4", "-o", mp4])
        _assert_file(mp4)

        print("[4] mc.py contact (gom theo source: review/clip/)")
        review = os.path.join(tmp, "review")
        _run([PY, "mc.py", "contact", clip, "--interval", "1",
              "--cols", "3", "--rows", "2", "--outdir", review])
        _assert_file(os.path.join(review, "clip", "contact_01.png"))

        print("[5] mc.py render (GIF + MP4, gom theo source: output/clip/)")
        scenario = os.path.join(tmp, "scenario.json")
        outdir = os.path.join(tmp, "output")
        with open(scenario, "w", encoding="utf-8") as fh:
            json.dump({
                "source": clip,
                "defaults": {"duration": 2.0, "fps": 12.5, "colors": 128,
                             "focus": "auto"},
                "scenes": [
                    {"name": "s1_gif", "start": 1.0, "format": "gif"},
                    {"name": "s2_mp4", "start": 3.0, "format": "mp4", "focus": "center"},
                ],
            }, fh)
        _run([PY, "mc.py", "render", scenario, "--outdir", outdir])
        grp = os.path.join(outdir, "clip")   # group = ten file source (clip.mp4)
        _assert_file(os.path.join(grp, "s1_gif.gif"))
        _assert_file(os.path.join(grp, "s2_mp4.mp4"))
        _assert_file(os.path.join(grp, "render_manifest.json"))

        print("[6] mc.py preview (240x320 stills + epic score, pre-render)")
        prev = os.path.join(tmp, "preview.png")
        _run([PY, "mc.py", "preview", scenario, "--out", prev])
        _assert_file(prev)
        _assert_file(os.path.splitext(prev)[0] + ".scores.json")

        print("[7] import shim + package")
        _run([PY, "-c", "import monicard_gif, mc; import monicard; monicard.score_scene"])

        print("\n[PASS] tat ca smoke test deu xanh.")
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
