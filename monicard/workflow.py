#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
workflow.py — Workflow 5 buoc (do Claude dieu khien), goi qua `python mc.py ...`.

    1. download : tai video YouTube ve source/<id>.mp4
    2. contact  : xuat contact sheet (khung + timestamp THAT) de xem & phan tich
    3. (kich ban): viet scenario.json (theo rubric "epic spotlight scene")
    4. preview  : dung khung 240x320 + CHAM DIEM epic cho tung scene, KHONG render
                  -> kiem tra quyet dinh (crop/focus/diem) TRUOC khi ton cong render
    5. render   : doc scenario.json -> output/<group>/<name>.<fmt> cho tung doan

Output gom theo source (output/<group>/, review/<group>/) de khong lan lon giua
cac video. Toan bo core dung lai tu package `monicard` (khong nhan doi rendering).
"""
import argparse
import json
import math
import os
import shutil
import tempfile

from .config import EPIC_LOW, RenderConfig, SIZE_WARN_KB
from .detect.focus import crop_rect, detect_focus
from .download import download_youtube
from .export import export_still
from .ffmpeg import ff, require_tools
from .filters import build_vf
from .probe import hhmmss_to_sec, probe
from .render import render_segment
from .score import score_scene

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


# ============================================================ step 4 (preview) =
def cmd_preview(args):
    """Preview 240x320 + CHAM DIEM epic cho tung scene TRUOC khi render.

    Voi moi scene: do focus -> crop -> dung 1 khung tinh 240x320 (co spotlight)
    va cham diem epic (score.py). Ghep montage + xuat scorecard JSON + in bang
    xep hang. Muc dich: kiem tra quyet dinh (crop/focus/diem) truoc khi ton cong
    render — KHONG tao GIF/MP4.
    """
    spec = _load_scenario(args.scenario)
    src = os.path.abspath(_require(spec, "source", "scenario.json"))
    defaults = spec.get("defaults", {})
    scenes = _require(spec, "scenes", "scenario.json")
    if not os.path.exists(src):
        raise SystemExit(f"Khong tim thay source: {src}")

    group = _group_name(spec, src)
    out = args.out or os.path.join("review", group + ".preview.png")
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    duration, sw, sh, _ = probe(src)

    W, H = args.tile_w, args.tile_h
    workdir = tempfile.mkdtemp(prefix="mc_preview_")
    inputs, filters, labels = [], [], []
    cards, present = [], 0
    try:
        for i, scene in enumerate(scenes, 1):
            name = _require(scene, "name", f"scene #{i}")
            start = hhmmss_to_sec(_require(scene, "start", f"scene '{name}'"))
            cfg = RenderConfig.from_scene(scene, defaults)
            dur = min(cfg.duration, max(0.5, duration - start))
            fx, fy = detect_focus(src, start, dur, sw, sh, cfg.focus)
            crop = crop_rect(sw, sh, fx, fy)
            vf = build_vf(crop, cfg, still=True)
            t = start + dur * args.frac
            still = os.path.join(workdir, f"{present:02d}_{name}.png")
            export_still(src, t, vf, still)
            sc = score_scene(src, start, dur, crop)

            cards.append({"name": name, "start": round(start, 2), "format": cfg.format,
                          "focus": cfg.focus, "focus_xy": [round(fx, 3), round(fy, 3)],
                          "crop": {"w": crop[0], "h": crop[1], "x": crop[2], "y": crop[3]},
                          "score": sc, "note": scene.get("note", "")})

            inputs += ["-i", still]
            stotal = sc.get("total", 0.0)
            lbl = f"{name} {start:.0f}s S={stotal:.0f}"
            filters.append(f"[{present}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                           f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2{_label(lbl, 14)}[v{present}]")
            labels.append(f"[v{present}]")
            present += 1

        if present == 0:
            raise SystemExit("scenario.json khong co scene nao.")

        cols = min(args.cols, present)
        rows = math.ceil(present / cols)
        layout = "|".join(f"{(i % cols) * W}_{(i // cols) * H}" for i in range(present))
        fc = ";".join(filters) + ";" + "".join(labels) + \
            f"xstack=inputs={present}:layout={layout}:fill=black"
        ff([*inputs, "-filter_complex", fc, "-frames:v", "1", out])
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    scpath = os.path.splitext(out)[0] + ".scores.json"
    ranked = sorted(cards, key=lambda c: c["score"].get("total", 0.0), reverse=True)
    with open(scpath, "w", encoding="utf-8") as fh:
        json.dump({"source": src, "group": group, "scenes_by_score": ranked},
                  fh, ensure_ascii=False, indent=2)

    print(f"[preview] {group}: {present} scene ({cols}x{rows}) -> {out}")
    print(f"          scorecard -> {scpath}")
    if cards and not cards[0]["score"].get("available", False):
        print("          [!] khong cham diem duoc (thieu OpenCV?) — chi co montage.")
    print("          xep hang epic (cao = nen giu):")
    for c in ranked:
        s = c["score"]
        sub = s.get("sub", {})
        subs = " ".join(f"{k}={sub[k]:.2f}" for k in
                        ("detail", "motion", "contrast", "color", "fit")) if sub else ""
        low = "  <-- can nhac bo" if s.get("total", 0.0) < EPIC_LOW else ""
        print(f"          {s.get('total', 0):5.1f}  {c['name']:<22} {c['start']:.0f}s  {subs}{low}")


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

    p = sub.add_parser("preview", parents=[common], aliases=["review"],
                       help="B4: preview 240x320 + cham diem epic TRUOC khi render")
    p.add_argument("--out", default=None,
                   help="File montage (mac dinh: review/<group>.preview.png).")
    p.add_argument("--frac", type=float, default=0.4, help="Vi tri khung lay mau (0..1).")
    p.add_argument("--cols", type=int, default=4)
    p.add_argument("--tile-w", type=int, default=180)
    p.add_argument("--tile-h", type=int, default=240)
    p.set_defaults(func=cmd_preview)

    args = ap.parse_args()
    require_tools()
    args.func(args)


if __name__ == "__main__":
    main()
