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
from concurrent.futures import ThreadPoolExecutor

from .config import EPIC_LOW, RenderConfig, SIZE_WARN_KB
from .detect.focus import crop_rect, detect_focus
from .download import download_youtube
from .export import export_still
from .ffmpeg import ff, require_tools
from .filters import build_vf
from .probe import hhmmss_to_sec, probe
from .render import render_segment
from .score import score_scene, tune_scene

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
    cards = []
    # Scoring/tune quet rat nhieu moc -> seek file 1080p goc rat cham. Cham diem
    # tren PROXY thu nho (score_scene tu ha ve 240px nen diem gan nhu y het), con
    # focus + still van dung source that. score_src duoc gan trong `try` ben duoi.
    score_src = src

    def _cf(crop):  # crop px (cw,ch,x,y) -> phan so (0..1) de score_scene doc lap res.
        return (crop[0] / sw, crop[1] / sh, crop[2] / sw, crop[3] / sh)

    def _do_scene(i, scene):
        """Xu ly 1 scene (do focus -> cham diem -> tune? -> still). Chay song song."""
        name = _require(scene, "name", f"scene #{i}")
        base_start = hhmmss_to_sec(_require(scene, "start", f"scene '{name}'"))
        cfg = RenderConfig.from_scene(scene, defaults)
        dur = min(cfg.duration, max(0.5, duration - base_start))
        # focus tra ve (fx,fy) dang phan so + proxy giu nguyen ti le -> chay tren
        # proxy cho nhanh; crop_rect van dung sw/sh that. still van dung source.
        fx, fy = detect_focus(score_src, base_start, dur, sw, sh, cfg.focus)
        crop = crop_rect(sw, sh, fx, fy)
        base_sc = score_scene(score_src, base_start, dur, _cf(crop))

        # Moc/focus/diem dung de render montage (mac dinh = quyet dinh hien tai).
        start, sc, suggest = base_start, base_sc, None
        if args.tune and base_sc.get("available"):
            need = base_sc.get("total", 0.0) + args.tune_min_gain
            b_start, b_total, _scan = tune_scene(
                score_src, base_start, dur, _cf(crop), args.tune_window,
                args.tune_step, duration, workers=args.tune_workers)
            # Quet coarse (3 mau) chi de LOC ung vien; xac nhan bang cham day
            # du + do lai focus tai moc thang cuoc truoc khi chap nhan.
            if b_total >= need and abs(b_start - base_start) > 1e-3:
                fx2, fy2 = detect_focus(score_src, b_start, dur, sw, sh, cfg.focus)
                crop2 = crop_rect(sw, sh, fx2, fy2)
                sc2 = score_scene(score_src, b_start, dur, _cf(crop2))
                if sc2.get("total", 0.0) >= need:
                    fx, fy, crop, sc, start = fx2, fy2, crop2, sc2, b_start
                    suggest = {"start": round(b_start, 2),
                               "from": round(base_start, 2),
                               "delta": round(sc.get("total", 0.0)
                                              - base_sc.get("total", 0.0), 1)}
                    print(f"  [tune] {name}: {base_start:.1f}s -> {b_start:.1f}s "
                          f"(S {base_sc.get('total', 0):.1f} -> {sc.get('total', 0):.1f}, "
                          f"+{suggest['delta']:.1f})", flush=True)
                else:
                    print(f"  [tune] {name}: giu {base_start:.1f}s (quet hut, cham lai "
                          f"{sc2.get('total', 0):.1f} < {need:.1f})", flush=True)
            else:
                print(f"  [tune] {name}: giu {base_start:.1f}s "
                      f"(S={base_sc.get('total', 0):.1f}, khong tot hon dang ke)", flush=True)

        vf = build_vf(crop, cfg, still=True)
        t = start + dur * args.frac
        still = os.path.join(workdir, f"{i:02d}_{name}.png")
        export_still(src, t, vf, still)
        card = {"name": name, "start": round(start, 2), "format": cfg.format,
                "focus": cfg.focus, "focus_xy": [round(fx, 3), round(fy, 3)],
                "crop": {"w": crop[0], "h": crop[1], "x": crop[2], "y": crop[3]},
                "score": sc, "base_score": base_sc.get("total", 0.0),
                "suggest": suggest, "note": scene.get("note", "")}
        stotal = sc.get("total", 0.0)
        tag = "*" if suggest else ""
        lbl = f"{name} {start:.0f}s{tag} S={stotal:.0f}"
        return {"i": i, "card": card, "still": still, "lbl": lbl}

    try:
        # Proxy thu nho + nhieu keyframe -> seek khi cham diem gan nhu mien phi.
        # Chi lam khi co OpenCV (co cham diem) va co loi (nhieu lan seek: tune,
        # hoac nhieu scene). Focus/still van dung source that.
        try:
            import cv2  # noqa: F401
            has_cv2 = True
        except Exception:
            has_cv2 = False
        if has_cv2 and args.proxy_w > 0 and (args.tune or len(scenes) > 1):
            proxy = os.path.join(workdir, "proxy.mp4")
            print(f"[preview] tao proxy thu nho ({args.proxy_w}px, nhieu keyframe) "
                  "de cham diem nhanh ...", flush=True)
            ff(["-i", src, "-vf", f"scale={args.proxy_w}:-2", "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
                "-g", "8", "-keyint_min", "8", "-sc_threshold", "0", proxy])
            score_src = proxy

        # Cac scene doc lap -> chay song song (cv2 decode + ffmpeg deu nha GIL).
        jobs = list(enumerate(scenes, 1))
        workers = max(1, min(args.workers, len(jobs)))
        if workers > 1:
            print(f"[preview] xu ly {len(jobs)} scene song song ({workers} luong) ...",
                  flush=True)
            with ThreadPoolExecutor(max_workers=workers) as ex:
                results = list(ex.map(lambda a: _do_scene(*a), jobs))
        else:
            results = [_do_scene(i, s) for i, s in jobs]
        results.sort(key=lambda r: r["i"])

        present = len(results)
        if present == 0:
            raise SystemExit("scenario.json khong co scene nao.")
        for k, r in enumerate(results):
            inputs += ["-i", r["still"]]
            filters.append(f"[{k}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                           f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2{_label(r['lbl'], 14)}[v{k}]")
            labels.append(f"[v{k}]")
            cards.append(r["card"])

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

    # --tune: bao cao de xuat moc tot hon + ghi scenario da tinh chinh de review/ap dung.
    if args.tune:
        tuned = [c for c in cards if c.get("suggest")]
        if not tuned:
            print("          [tune] khong tim thay moc nao tot hon (>= +"
                  f"{args.tune_min_gain:g} diem) trong +/-{args.tune_window:g}s.")
        else:
            print(f"          [tune] de xuat doi moc cho {len(tuned)} scene:")
            for c in tuned:
                sg = c["suggest"]
                print(f"            {c['name']:<22} {sg['from']:.1f}s -> "
                      f"{sg['start']:.1f}s  (+{sg['delta']:.1f} diem)")
            tuned_path = os.path.splitext(args.scenario)[0] + ".tuned.json"
            new_spec = json.loads(json.dumps(spec))  # deep copy
            sug_by = {c["name"]: c["suggest"]["start"] for c in tuned}
            for scene in new_spec.get("scenes", []):
                if scene.get("name") in sug_by:
                    scene["start"] = sug_by[scene["name"]]
            with open(tuned_path, "w", encoding="utf-8") as fh:
                json.dump(new_spec, fh, ensure_ascii=False, indent=2)
            print(f"          [tune] scenario da tinh chinh -> {tuned_path}"
                  "  (xem lai roi copy de len scenario.json)")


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
    p.add_argument("--workers", type=int, default=min(8, (os.cpu_count() or 4)),
                   help="So scene cham song song (mac dinh: min(8, so CPU)).")
    p.add_argument("--proxy-w", type=int, default=360,
                   help="Be rong proxy thu nho de cham diem nhanh (px). 0 = tat, cham tren source.")
    p.add_argument("--tune", action="store_true",
                   help="Quet quanh moi scene de de xuat moc epic hon (-> scenario.tuned.json).")
    p.add_argument("--tune-window", type=float, default=2.0,
                   help="Ban kinh quet moc (giay) quanh start moi scene.")
    p.add_argument("--tune-step", type=float, default=0.5,
                   help="Buoc quet (giay).")
    p.add_argument("--tune-min-gain", type=float, default=2.0,
                   help="Chi de xuat neu diem tang >= nguong nay.")
    p.add_argument("--tune-workers", type=int, default=1,
                   help="So ung vien tune cham song song trong 1 scene (nhan voi --workers; "
                        "de 1 khi da song song theo scene).")
    p.set_defaults(func=cmd_preview)

    args = ap.parse_args()
    require_tools()
    args.func(args)


if __name__ == "__main__":
    main()
