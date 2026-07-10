#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mc.py — Workflow driver tao GIF MoniCard (240x320) theo 5 buoc, do Claude dieu khien.

    1. download : tai video YouTube ve source/<id>.mp4
    2. contact  : xuat contact sheet (nhieu khung + timestamp) de XEM & PHAN TICH
    3. (kich ban): viet scenario.json — danh sach cac doan spotlight (start/duration/focus...)
    4. render   : doc scenario.json -> xuat output/<name>.gif cho tung doan
    5. review   : ghep 1 khung giua moi GIF thanh bang de DANH GIA & dieu chinh

Vi du mot vong lam viec:
    python mc.py download "https://youtu.be/XXXX"
    python mc.py contact source/XXXX.mp4 --interval 2          # -> review/contact_*.png  (Claude xem)
    # ... Claude viet scenario.json ...
    python mc.py render scenario.json                          # -> output/*.gif
    python mc.py review scenario.json                          # -> review/review.png  (Claude danh gia)

scenario.json:
    {
      "source": "source/XXXX.mp4",
      "defaults": {"duration": 9.0, "fps": 18, "colors": 256, "focus": "auto",
                   "spotlight": true, "spotlight_strength": 0.6, "enhance": true, "loop": 0},
      "scenes": [
        {"name": "scene_1_yae", "start": 4.0, "note": "Yae Miko intro"},
        {"name": "scene_7_sword", "start": 99.0, "focus": "center", "note": "rut kiem"}
      ]
    }
"""

import argparse
import json
import math
import os
import sys

import monicard_gif as core  # dung lai lLoI: download, probe, detect_focus, crop_rect, build_vf, export_gif

FONT = r"C\:/Windows/Fonts/arial.ttf"
HAS_FONT = os.path.exists("C:/Windows/Fonts/arial.ttf")


def _label(text, size=16):
    """Tao mot doan filter drawtext an toan (bo ky tu de vo filtergraph)."""
    if not HAS_FONT:
        return ""
    safe = (str(text).replace("\\", " ").replace(":", " ")
            .replace(",", " ").replace("'", "").replace("%", " "))
    return (f",drawtext=fontfile='{FONT}':text='{safe}':x=6:y=6:fontsize={size}"
            f":fontcolor=yellow:box=1:boxcolor=black@0.6")


# ============================================================ step 1 =========
def cmd_download(args):
    src = core.download_youtube(args.url, args.source_dir, args.res)
    print(os.path.abspath(src))


# ============================================================ step 2 =========
def cmd_contact(args):
    """Xuat contact sheet(s) co dong dau thoi gian THAT (giay) de Claude phan tich."""
    video = os.path.abspath(args.video)
    duration, sw, sh, sfps = core.probe(video)
    start = core.hhmmss_to_sec(args.start) if args.start else 0.0
    end = core.hhmmss_to_sec(args.end) if args.end else duration
    os.makedirs(args.outdir, exist_ok=True)

    step = max(1, int(round(args.interval * sfps)))   # lay 1 khung moi `interval` giay
    per_sheet = args.cols * args.rows
    span = per_sheet * args.interval                  # so giay moi sheet phu

    sheets, t, idx = [], start, 1
    while t < end - 1e-6:
        cs, ce = t, min(end, t + span)
        out = os.path.join(args.outdir, f"contact_{idx:02d}.png")
        vf = (f"select='between(t\\,{cs:.3f}\\,{ce:.3f})*not(mod(n\\,{step}))'"
              f",scale={args.width}:-1{_label('%{pts\\:hms}')}"
              f",tile={args.cols}x{args.rows}:margin=4:padding=2")
        core.run([core.FFMPEG, "-v", "error", "-y", "-i", video,
                  "-vf", vf, "-frames:v", "1", "-an", out])
        sheets.append((out, cs, ce))
        t = ce
        idx += 1

    print(f"[contact] {video}")
    print(f"          {sw}x{sh}, {duration:.1f}s @ {sfps:.1f}fps | interval={args.interval}s")
    for out, cs, ce in sheets:
        print(f"          {out}  ({cs:.1f}s -> {ce:.1f}s)")


# ============================================================ step 4 =========
def _resolve(scene, defaults, key, default):
    return scene.get(key, defaults.get(key, default))


def cmd_render(args):
    with open(args.scenario, "r", encoding="utf-8") as fh:
        spec = json.load(fh)
    src = os.path.abspath(spec["source"])
    defaults = spec.get("defaults", {})
    scenes = spec["scenes"]
    if args.only:
        wanted = {n.strip() for n in args.only.split(",")}
        scenes = [s for s in scenes if s["name"] in wanted]
        if not scenes:
            raise SystemExit(f"Khong co scene khop --only={args.only}")
    os.makedirs(args.outdir, exist_ok=True)

    if not os.path.exists(src):
        raise SystemExit(f"Khong tim thay source: {src}")
    duration, sw, sh, _ = core.probe(src)

    import tempfile
    workdir = tempfile.mkdtemp(prefix="mc_render_")
    manifest = []
    try:
        for i, scene in enumerate(scenes, 1):
            name = scene["name"]
            start = core.hhmmss_to_sec(scene["start"])
            dur = float(_resolve(scene, defaults, "duration", 4.0))
            dur = min(dur, max(0.5, duration - start))
            focus = _resolve(scene, defaults, "focus", "auto")
            fmt = _resolve(scene, defaults, "format", "gif")
            if fmt == "mp4":
                fps = float(scene.get("fps", defaults.get("mp4_fps", 30)))
            else:
                fps = float(scene.get("fps", defaults.get("fps", 12.5)))
                cs = 100.0 / fps
                if abs(cs - round(cs)) > 0.02:
                    print(f"        [!] fps={fps} -> {cs:.2f} cs/khung (le) co the GIAT. "
                          f"Nen dung fps chia het 100: 25, 20, 12.5, 10.")
            colors = int(_resolve(scene, defaults, "colors", 256))
            dither = _resolve(scene, defaults, "dither", "sierra2_4a")
            loop = int(_resolve(scene, defaults, "loop", 0))
            crf = int(_resolve(scene, defaults, "crf", 18))
            pix_fmt = _resolve(scene, defaults, "pix_fmt", "yuv420p")
            profile = _resolve(scene, defaults, "profile", "high")
            spot = bool(_resolve(scene, defaults, "spotlight", True))
            strength = float(_resolve(scene, defaults, "spotlight_strength", 0.6))
            enhance = bool(_resolve(scene, defaults, "enhance", True))
            sharpen = float(_resolve(scene, defaults, "sharpen", 0.0))
            grain = float(_resolve(scene, defaults, "grain", 0.0))
            out = os.path.join(args.outdir, name + ("." + fmt))

            fx, fy = core.detect_focus(src, start, dur, sw, sh, focus)
            crop = core.crop_rect(sw, sh, fx, fy)
            vf = core.build_vf(crop, fps, spot, strength, enhance, sharpen, grain)

            print(f"[{i}/{len(scenes)}] {name} [{fmt}]: {start:.1f}s +{dur:.1f}s  focus={focus}"
                  f"({fx:.2f},{fy:.2f}) @{fps:g}fps  {'(dry)' if args.dry_run else ''}")
            size_kb = None
            if not args.dry_run:
                if fmt == "mp4":
                    core.export_mp4(src, start, dur, vf, out, crf=crf,
                                    pix_fmt=pix_fmt, profile=profile)
                else:
                    core.export_gif(src, start, dur, vf, colors, dither, loop, workdir, out)
                size_kb = round(os.path.getsize(out) / 1024)
                flag = "  [!] >4MB" if (fmt == "gif" and size_kb > 4096) else ""
                print(f"        -> {out}  ({size_kb} KB){flag}")
            manifest.append({"name": name, "format": fmt, "start": round(start, 2),
                             "duration": round(dur, 2), "fps": fps, "focus": focus,
                             "crop": {"w": crop[0], "h": crop[1], "x": crop[2], "y": crop[3]},
                             "vf": vf, "out": out, "size_kb": size_kb,
                             "note": scene.get("note", "")})
    finally:
        import shutil
        shutil.rmtree(workdir, ignore_errors=True)

    mpath = os.path.join(args.outdir, "render_manifest.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump({"source": src, "scenes": manifest}, fh, ensure_ascii=False, indent=2)
    print(f"[render] manifest -> {mpath}")


# ============================================================ step 5 =========
def cmd_review(args):
    """Ghep 1 khung giua moi GIF (theo scenario) thanh 1 bang de danh gia."""
    with open(args.scenario, "r", encoding="utf-8") as fh:
        spec = json.load(fh)
    defaults = spec.get("defaults", {})
    scenes = spec["scenes"]
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)

    W, H = args.tile_w, args.tile_h
    inputs, filters, labels = [], [], []
    present = 0
    for scene in scenes:
        name = scene["name"]
        fmt = _resolve(scene, defaults, "format", "gif")
        media = os.path.join(args.outdir, name + "." + fmt)
        if not os.path.exists(media):
            print(f"  [!] thieu {media} — bo qua")
            continue
        dur = float(_resolve(scene, defaults, "duration", 4.0))
        t = max(0.0, dur * args.frac)
        inputs += ["-ss", f"{t:.2f}", "-i", media]
        lbl = f"{name} {scene['start']}s"
        filters.append(f"[{present}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                       f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2{_label(lbl, 14)}[v{present}]")
        labels.append(f"[v{present}]")
        present += 1

    if present == 0:
        raise SystemExit("Khong co GIF nao de review (chay `render` truoc).")

    cols = min(args.cols, present)
    rows = math.ceil(present / cols)
    layout = "|".join(f"{(i % cols) * W}_{(i // cols) * H}" for i in range(present))
    fc = ";".join(filters) + ";" + "".join(labels) + \
        f"xstack=inputs={present}:layout={layout}:fill=black"

    cmd = [core.FFMPEG, "-v", "error", "-y", *inputs,
           "-filter_complex", fc, "-frames:v", "1", args.out]
    core.run(cmd)
    print(f"[review] {present} clip ({cols}x{rows}) -> {args.out}")


# ============================================================ main ============
def main():
    ap = argparse.ArgumentParser(description="Workflow tao GIF MoniCard (5 buoc).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("download", help="B1: tai video YouTube ve source/")
    p.add_argument("url")
    p.add_argument("--source-dir", default="source")
    p.add_argument("--res", type=int, default=1080)
    p.set_defaults(func=cmd_download)

    p = sub.add_parser("contact", help="B2: xuat contact sheet de phan tich")
    p.add_argument("video")
    p.add_argument("--interval", type=float, default=2.0, help="Giay giua cac khung mau.")
    p.add_argument("--start", help="Bat dau (vd 01:30).")
    p.add_argument("--end", help="Ket thuc (vd 02:00).")
    p.add_argument("--cols", type=int, default=8)
    p.add_argument("--rows", type=int, default=11)
    p.add_argument("--width", type=int, default=240, help="Be rong moi o (px).")
    p.add_argument("--outdir", default="review")
    p.set_defaults(func=cmd_contact)

    p = sub.add_parser("render", help="B4: render GIF tu scenario.json")
    p.add_argument("scenario", nargs="?", default="scenario.json")
    p.add_argument("--outdir", default="output")
    p.add_argument("--only", help="Chi render cac scene co ten nay (phan tach bang dau phay).")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("review", help="B5: ghep bang danh gia cac GIF da render")
    p.add_argument("scenario", nargs="?", default="scenario.json")
    p.add_argument("--outdir", default="output")
    p.add_argument("--out", default="review/review.png")
    p.add_argument("--frac", type=float, default=0.4, help="Vi tri khung lay mau (0..1 cua do dai).")
    p.add_argument("--cols", type=int, default=4)
    p.add_argument("--tile-w", type=int, default=180)
    p.add_argument("--tile-h", type=int, default=240)
    p.set_defaults(func=cmd_review)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
