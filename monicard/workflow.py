#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
workflow.py — Workflow 5 buoc (do Claude dieu khien), goi qua `python mc.py ...`.

    1. download : tai video YouTube ve source/<id>.mp4
    2. contact  : xuat contact sheet (khung + timestamp THAT) de xem & phan tich
    3. (kich ban): viet scenario.json
    4. render   : doc scenario.json -> output/<name>.<fmt> cho tung doan
    5. review   : ghep 1 khung giua moi clip thanh bang de danh gia

Toan bo core dung lai tu package `monicard` (khong nhan doi rendering).
"""
import argparse
import json
import math
import os
import shutil
import tempfile

from .config import RenderConfig, SIZE_WARN_KB
from .download import download_youtube
from .ffmpeg import ff, require_tools
from .probe import hhmmss_to_sec, probe
from .render import render_segment

FONT = r"C\:/Windows/Fonts/arial.ttf"
HAS_FONT = os.path.exists("C:/Windows/Fonts/arial.ttf")
_FONT_WARNED = False


def _warn_font_once():
    global _FONT_WARNED
    if not _FONT_WARNED:
        print("  [!] Khong tim thay font (arial.ttf) — bo qua nhan/timestamp tren anh.")
        _FONT_WARNED = True


def _label(text, size=16, raw=False):
    """Doan filter drawtext.

    raw=False: sanitize text tu do (bo ky tu de vo filtergraph).
    raw=True : truyen thang bieu thuc dong da escape san (vd '%{pts\\:hms}') —
               KHONG sanitize, de giu expansion cua ffmpeg.
    """
    if not HAS_FONT:
        _warn_font_once()
        return ""
    if raw:
        expr = str(text)
    else:
        expr = (str(text).replace("\\", " ").replace(":", " ")
                .replace(",", " ").replace("'", "").replace("%", " "))
    return (f",drawtext=fontfile='{FONT}':text='{expr}':x=6:y=6:fontsize={size}"
            f":fontcolor=yellow:box=1:boxcolor=black@0.6")


def _require(d, key, ctx):
    """Lay d[key] hoac bao loi ro rang (thay raw KeyError)."""
    if key not in d:
        raise SystemExit(f"Thieu khoa '{key}' trong {ctx}.")
    return d[key]


def _load_scenario(path):
    if not os.path.exists(path):
        raise SystemExit(f"Khong tim thay scenario: {path}")
    with open(path, "r", encoding="utf-8") as fh:
        try:
            return json.load(fh)
        except json.JSONDecodeError as e:
            raise SystemExit(f"scenario.json khong hop le: {e}")


def _stem(path):
    """Ten file (khong duoi) — dung lam ten nhom output theo source."""
    return os.path.splitext(os.path.basename(path))[0]


def _group_name(spec, src):
    """Ten nhom: field 'project' neu co, khong thi lay theo ten file source."""
    return spec.get("project") or _stem(src)


# ============================================================ step 1 =========
def cmd_download(args):
    src = download_youtube(args.url, args.source_dir, args.res)
    print(os.path.abspath(src))


# ============================================================ step 2 =========
def cmd_contact(args):
    """Xuat contact sheet(s) co dong dau timestamp THAT (giay) de phan tich."""
    video = os.path.abspath(args.video)
    group = args.group or _stem(video)
    outdir = os.path.join(args.outdir, group)   # gom theo source, tranh lan lon
    duration, sw, sh, sfps = probe(video)
    start = hhmmss_to_sec(args.start) if args.start else 0.0
    end = hhmmss_to_sec(args.end) if args.end else duration
    os.makedirs(outdir, exist_ok=True)

    step = max(1, int(round(args.interval * sfps)))   # 1 khung moi `interval` giay
    per_sheet = args.cols * args.rows
    span = per_sheet * args.interval                  # so giay moi sheet phu

    sheets, t, idx = [], start, 1
    while t < end - 1e-6:
        cs, ce = t, min(end, t + span)
        out = os.path.join(outdir, f"contact_{idx:02d}.png")
        vf = (f"select='between(t\\,{cs:.3f}\\,{ce:.3f})*not(mod(n\\,{step}))'"
              f",scale={args.width}:-1{_label('%{pts\\:hms}', raw=True)}"
              f",tile={args.cols}x{args.rows}:margin=4:padding=2")
        ff(["-i", video, "-vf", vf, "-frames:v", "1", "-an", out])
        sheets.append((out, cs, ce))
        t = ce
        idx += 1

    print(f"[contact] {video}")
    print(f"          {sw}x{sh}, {duration:.1f}s @ {sfps:.1f}fps | interval={args.interval}s")
    for out, cs, ce in sheets:
        print(f"          {out}  ({cs:.1f}s -> {ce:.1f}s)")


# ============================================================ step 4 =========
def cmd_render(args):
    spec = _load_scenario(args.scenario)
    src = os.path.abspath(_require(spec, "source", "scenario.json"))
    defaults = spec.get("defaults", {})
    scenes = _require(spec, "scenes", "scenario.json")
    if args.only:
        wanted = {n.strip() for n in args.only.split(",")}
        scenes = [s for s in scenes if s.get("name") in wanted]
        if not scenes:
            raise SystemExit(f"Khong co scene khop --only={args.only}")

    group = _group_name(spec, src)
    outdir = os.path.join(args.outdir, group)   # gom theo source, tranh lan lon
    os.makedirs(outdir, exist_ok=True)

    if not os.path.exists(src):
        raise SystemExit(f"Khong tim thay source: {src}")
    duration, sw, sh, _ = probe(src)
    print(f"[render] nhom '{group}' -> {outdir}/")

    workdir = tempfile.mkdtemp(prefix="mc_render_")
    manifest = []
    try:
        for i, scene in enumerate(scenes, 1):
            name = _require(scene, "name", f"scene #{i}")
            start = hhmmss_to_sec(_require(scene, "start", f"scene '{name}'"))
            cfg = RenderConfig.from_scene(scene, defaults)
            dur = min(cfg.duration, max(0.5, duration - start))
            out = os.path.join(outdir, name + "." + cfg.format)

            print(f"[{i}/{len(scenes)}] {name} [{cfg.format}]: {start:.1f}s +{dur:.1f}s "
                  f"focus={cfg.focus} @{cfg.resolved_fps():g}fps "
                  f"{'(dry)' if args.dry_run else ''}")
            plan = render_segment(src, start, dur, cfg, workdir, out, sw, sh,
                                  dry_run=args.dry_run)
            fx, fy = plan["focus"]
            crop = plan["crop"]
            size_kb = round(plan["size_kb"]) if plan["size_kb"] is not None else None
            if args.dry_run:
                print(f"        focus=({fx:.2f},{fy:.2f}) crop={crop[0]}x{crop[1]} (dry)")
            else:
                flag = "  [!] >4MB" if (cfg.format == "gif" and size_kb > SIZE_WARN_KB) else ""
                print(f"        -> {out}  ({size_kb} KB){flag}")
            manifest.append({"name": name, "format": cfg.format, "start": round(start, 2),
                             "duration": round(dur, 2), "fps": cfg.resolved_fps(),
                             "focus": cfg.focus,
                             "focus_xy": [round(fx, 3), round(fy, 3)],
                             "crop": {"w": crop[0], "h": crop[1], "x": crop[2], "y": crop[3]},
                             "vf": plan["vf"], "out": out, "size_kb": size_kb,
                             "note": scene.get("note", "")})
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    mpath = os.path.join(outdir, "render_manifest.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump({"source": src, "group": group, "scenes": manifest},
                  fh, ensure_ascii=False, indent=2)
    print(f"[render] manifest -> {mpath}")


# ============================================================ step 5 =========
def cmd_review(args):
    """Ghep 1 khung giua moi clip (theo scenario) thanh 1 bang de danh gia."""
    spec = _load_scenario(args.scenario)
    src = _require(spec, "source", "scenario.json")
    defaults = spec.get("defaults", {})
    scenes = _require(spec, "scenes", "scenario.json")

    group = _group_name(spec, src)
    mediadir = os.path.join(args.outdir, group)          # doc dung nhom da render
    out = args.out or os.path.join("review", group + ".png")  # montage theo source
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)

    W, H = args.tile_w, args.tile_h
    inputs, filters, labels = [], [], []
    present = 0
    for scene in scenes:
        name = _require(scene, "name", "scene")
        cfg = RenderConfig.from_scene(scene, defaults)
        media = os.path.join(mediadir, name + "." + cfg.format)
        if not os.path.exists(media):
            print(f"  [!] thieu {media} — bo qua")
            continue
        t = max(0.0, cfg.duration * args.frac)
        inputs += ["-ss", f"{t:.2f}", "-i", media]
        lbl = f"{name} {scene.get('start', '')}s"
        filters.append(f"[{present}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                       f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2{_label(lbl, 14)}[v{present}]")
        labels.append(f"[v{present}]")
        present += 1

    if present == 0:
        raise SystemExit("Khong co clip nao de review (chay `render` truoc).")

    cols = min(args.cols, present)
    rows = math.ceil(present / cols)
    layout = "|".join(f"{(i % cols) * W}_{(i // cols) * H}" for i in range(present))
    fc = ";".join(filters) + ";" + "".join(labels) + \
        f"xstack=inputs={present}:layout={layout}:fill=black"

    ff([*inputs, "-filter_complex", fc, "-frames:v", "1", out])
    print(f"[review] {group}: {present} clip ({cols}x{rows}) -> {out}")


# ============================================================ main ============
def main():
    ap = argparse.ArgumentParser(description="Workflow tao GIF/MP4 MoniCard (5 buoc).")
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
    p.add_argument("--outdir", default="review", help="Thu muc goc (sheet vao <outdir>/<group>/).")
    p.add_argument("--group", help="Ten nhom (mac dinh: theo ten file video).")
    p.set_defaults(func=cmd_contact)

    # parent chung cho render + review (scenario + --outdir)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("scenario", nargs="?", default="scenario.json")
    common.add_argument("--outdir", default="output")

    p = sub.add_parser("render", parents=[common], help="B4: render tu scenario.json")
    p.add_argument("--only", help="Chi render cac scene co ten nay (phan tach bang dau phay).")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("review", parents=[common], help="B5: ghep bang danh gia")
    p.add_argument("--out", default=None, help="File montage (mac dinh: review/<group>.png).")
    p.add_argument("--frac", type=float, default=0.4, help="Vi tri khung lay mau (0..1).")
    p.add_argument("--cols", type=int, default=4)
    p.add_argument("--tile-w", type=int, default=180)
    p.add_argument("--tile-h", type=int, default=240)
    p.set_defaults(func=cmd_review)

    args = ap.parse_args()
    require_tools()
    args.func(args)


if __name__ == "__main__":
    main()
