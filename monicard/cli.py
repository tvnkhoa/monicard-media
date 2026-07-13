#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cli.py — Pipeline 1-shot (download -> highlight -> crop -> spotlight -> export).

Duoc goi qua shim `python monicard_gif.py ...`. Toan bo core nam trong package
`monicard`; day chi lo argparse + dieu phoi + ghi CutScript.
"""
import argparse
import json
import os
import re
import shutil
import tempfile
from dataclasses import asdict, dataclass, field
from typing import List, Optional

from .config import (CUT_MIN_DUR, DEVICE_BUDGET_KB, RENDER_DEFAULTS,
                     RenderConfig, SIZE_WARN_KB, TARGET_H, TARGET_W)
from .detect.boundary import optimize_cut
from .detect.highlight import compute_activity, pick_segments
from .download import download_youtube
from .export import export_thumbnails
from .ffmpeg import require_tools
from .probe import hhmmss_to_sec, probe
from .render import render_segment


@dataclass
class CutScript:
    source: str
    duration_sec: float
    src_resolution: str
    target_resolution: str
    segment_len_sec: float
    candidates: List[dict] = field(default_factory=list)
    chosen: Optional[dict] = None
    focus: Optional[dict] = None
    crop: Optional[dict] = None
    gif: Optional[dict] = None
    ffmpeg_vf: Optional[str] = None


def _build_parser():
    ap = argparse.ArgumentParser(
        description="Tao GIF/MP4 240x320 cho MoniCard tu video YouTube.")
    ap.add_argument("source", help="URL YouTube hoac duong dan file video local.")
    ap.add_argument("-o", "--out", default="output/monicard.gif",
                    help="File dau ra (mac dinh trong thu muc output/).")
    # chon doan
    ap.add_argument("--start", help="Moc bat dau (vd 00:31). Bo qua auto-highlight neu dat.")
    ap.add_argument("--duration", type=float, default=RENDER_DEFAULTS["duration"],
                    help="Do dai doan cat toi da (giay). Best-cut co the chon ngan hon.")
    ap.add_argument("--min-duration", type=float, default=CUT_MIN_DUR,
                    help="Do dai toi thieu khi best-cut tu chon (giay).")
    ap.add_argument("--auto-duration", action=argparse.BooleanOptionalAction, default=True,
                    help="Tu toi uu do dai: snap canh + cat doan chet (khong thua khong thieu).")
    ap.add_argument("--candidates", type=int, default=5, help="So doan ung vien trong kich ban.")
    # crop
    ap.add_argument("--focus", choices=["auto", "face", "center"],
                    default=RENDER_DEFAULTS["focus"],
                    help="Cach dat tam crop-zoom (auto=nang luong, fallback giua).")
    # spotlight / enhance
    ap.add_argument("--no-spotlight", action="store_true", help="Tat hieu ung den spotlight.")
    ap.add_argument("--spotlight-strength", type=float,
                    default=RENDER_DEFAULTS["spotlight_strength"], help="Do manh vignette 0..1.")
    ap.add_argument("--no-enhance", action="store_true", help="Tat tang tuong phan/mau.")
    ap.add_argument("--contrast", type=float, default=RENDER_DEFAULTS["contrast"],
                    help="eq contrast (mac dinh 1.04). Chi ap dung khi enhance bat.")
    ap.add_argument("--saturation", type=float, default=RENDER_DEFAULTS["saturation"],
                    help="eq saturation (mac dinh 1.12). Cao hon = mau ruc hon.")
    ap.add_argument("--brightness", type=float, default=RENDER_DEFAULTS["brightness"],
                    help="eq brightness (mac dinh 0.01).")
    ap.add_argument("--sharpen", type=float, default=RENDER_DEFAULTS["sharpen"],
                    help="Do lam sac (unsharp), vd 0.8-1.5. 0 = tat.")
    ap.add_argument("--grain", type=float, default=RENDER_DEFAULTS["grain"],
                    help="Hat nhieu mo phong dither GIF (vd 4). Lam file MP4 to hon.")
    # format
    ap.add_argument("--format", choices=["gif", "mp4"], default=RENDER_DEFAULTS["format"],
                    help="Dinh dang dau ra. mp4 muot hon & nhe hon, khong gioi han mau.")
    ap.add_argument("--fps", type=float, default=None,
                    help="FPS. Mac dinh 12.5 (gif) / 30 (mp4). GIF nen chia het 100.")
    ap.add_argument("--crf", type=int, default=RENDER_DEFAULTS["crf"],
                    help="Chat luong MP4 (thap = net hon, 16-18 tot).")
    ap.add_argument("--pix-fmt", default=RENDER_DEFAULTS["pix_fmt"],
                    help="MP4 pixel format. yuv444p net nhat (can ho tro).")
    ap.add_argument("--profile", default=RENDER_DEFAULTS["profile"],
                    help="MP4 H.264 profile (high/main/baseline).")
    ap.add_argument("--colors", type=int, default=RENDER_DEFAULTS["colors"], help="So mau GIF (<=256).")
    ap.add_argument("--dither", default=RENDER_DEFAULTS["dither"], help="Kieu dither paletteuse.")
    ap.add_argument("--loop", type=int, default=RENDER_DEFAULTS["loop"], help="So lan lap (0 = vo han).")
    ap.add_argument("--max-kb", type=int, default=DEVICE_BUDGET_KB,
                    help="Ngan sach GIF (KB): tu giam mau/dither de xuong duoi. 0 = tat.")
    # khac
    ap.add_argument("--res", type=int, default=1080, help="Do phan giai toi da khi tai (p).")
    ap.add_argument("--source-dir", default="source",
                    help="Thu muc luu video tai tu YouTube (giu lai, dung lai lan sau).")
    ap.add_argument("--workdir", help="Thu muc lam viec (mac dinh: tam).")
    ap.add_argument("--keep", action="store_true", help="Giu lai file trung gian.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Chi xuat kich ban cut + thumbnail, khong render.")
    return ap


def main():
    args = _build_parser().parse_args()
    require_tools()

    workdir = args.workdir or tempfile.mkdtemp(prefix="monicard_")
    os.makedirs(workdir, exist_ok=True)
    cleanup = (not args.keep) and (args.workdir is None)

    # chuyen duoi file cho khop format
    if args.format == "mp4" and args.out.lower().endswith(".gif"):
        args.out = args.out[:-4] + ".mp4"
    elif args.format == "gif" and args.out.lower().endswith(".mp4"):
        args.out = args.out[:-4] + ".gif"

    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)

    try:
        # 1) nguon
        is_url = re.match(r"https?://", args.source)
        src = download_youtube(args.source, args.source_dir, args.res) if is_url else args.source
        if not os.path.exists(src):
            raise SystemExit(f"Khong tim thay file: {src}")
        # duong dan tuyet doi: cac buoc ffmpeg detection chay voi cwd=workdir (thu muc tam)
        src = os.path.abspath(src)

        duration, sw, sh, sfps = probe(src)
        seg_len = min(args.duration, max(1.0, duration))
        print(f"      Nguon: {sw}x{sh}, {duration:.1f}s, {sfps:.1f}fps")

        cfg = RenderConfig.from_args(args)
        script = CutScript(
            source=args.source, duration_sec=round(duration, 2),
            src_resolution=f"{sw}x{sh}", target_resolution=f"{TARGET_W}x{TARGET_H}",
            segment_len_sec=seg_len,
        )

        # 2) chon doan
        if args.start is not None:
            start = hhmmss_to_sec(args.start)
            candidates = [(start, min(start + seg_len, duration), None)]
            print(f"[2/5] Doan thu cong: {start:.1f}s -> {start + seg_len:.1f}s")
        else:
            print("[2/5] Phat hien highlight (motion + audio) ...")
            activity = compute_activity(src, workdir, duration)
            candidates = pick_segments(activity, seg_len, args.candidates)
            if not candidates:
                candidates = [(0.0, seg_len, 0.0)]
            start = candidates[0][0]
            print(f"      Chon doan hay nhat: {start:.1f}s -> {start + seg_len:.1f}s "
                  f"(score {candidates[0][2]})")

        script.candidates = [
            {"rank": i + 1, "start": round(s, 2), "end": round(e, 2), "score": sc}
            for i, (s, e, sc) in enumerate(candidates)
        ]

        # best-cut: toi uu (start, do dai) — snap canh + cat doan chet.
        # Neu nguoi dung tu dat --start thi TON TRONG moc do (snap_start=False),
        # chi toi uu DO DAI trong gioi han --duration (duoc coi la do dai TOI DA).
        if args.auto_duration:
            min_dur = min(args.min_duration, seg_len)
            o_start, o_dur = optimize_cut(src, workdir, start, min_dur, seg_len,
                                          duration, snap_start=(args.start is None))
            if abs(o_start - start) > 0.05 or abs(o_dur - seg_len) > 0.05:
                print(f"      Best-cut: {start:.1f}s +{seg_len:.1f}s -> "
                      f"{o_start:.1f}s +{o_dur:.1f}s (khong thua khong thieu)")
            start, seg_len = o_start, o_dur

        chosen_score = candidates[0][2] if candidates else None
        script.chosen = {"rank": 1, "start": round(start, 2),
                         "end": round(start + seg_len, 2), "score": chosen_score}
        script.segment_len_sec = round(seg_len, 3)

        # thumbnails de xem truoc kich ban
        export_thumbnails(src, candidates, workdir)

        # 3) + 4) crop-zoom + filter, ghi cut script truoc khi render
        print("[3/5] Do chu the & tinh khung crop 240x320 ...")

        def _after_plan(plan):
            fx, fy = plan["focus"]
            crop = plan["crop"]
            script.focus = {"mode": args.focus, "x": round(fx, 3), "y": round(fy, 3)}
            script.crop = {"w": crop[0], "h": crop[1], "x": crop[2], "y": crop[3]}
            print(f"      focus=({fx:.2f},{fy:.2f})  crop={crop[0]}x{crop[1]} "
                  f"@({crop[2]},{crop[3]})")
            script.ffmpeg_vf = plan["vf"]
            script.gif = {"format": cfg.format, "fps": plan.get("fps", cfg.resolved_fps()),
                          "colors": cfg.colors, "dither": cfg.dither, "loop": cfg.loop,
                          "spotlight": cfg.spotlight,
                          "spotlight_strength": cfg.spotlight_strength}
            print(f"[4/5] Filter: {plan['vf']}")
            script_path = os.path.splitext(args.out)[0] + ".cutscript.json"
            with open(script_path, "w", encoding="utf-8") as fh:
                json.dump(asdict(script), fh, ensure_ascii=False, indent=2)
            print(f"      Kich ban cut -> {script_path}")
            print(f"      Thumbnail ung vien -> {os.path.join(workdir, 'candidates')}")

        # 5) render (dung chung render_segment; before_export ghi cutscript ngay ca khi dry-run)
        plan = render_segment(src, start, seg_len, cfg, workdir, args.out, sw, sh,
                              dry_run=args.dry_run, before_export=_after_plan)
        if args.dry_run:
            print("[5/5] --dry-run: bo qua render.")
        else:
            size_kb = plan["size_kb"]
            print(f"\n[OK] {cfg.format.upper()}: {args.out}  "
                  f"({TARGET_W}x{TARGET_H}, {size_kb:.0f} KB)")
            # nguong canh bao = ngan sach --max-kb neu co, khong thi 4MB (SIZE_WARN_KB)
            budget = cfg.max_kb if cfg.max_kb and cfg.max_kb > 0 else SIZE_WARN_KB
            if cfg.format == "gif" and size_kb > budget:
                lim = f"{budget / 1024:.0f}MB" if budget >= 1024 else f"{budget:.0f}KB"
                print(f"      [!] File > {lim} — can nhac giam "
                      "--fps / --duration / --colors, hoac dung --format mp4 (nhe & muot hon).")
    finally:
        if cleanup:
            shutil.rmtree(workdir, ignore_errors=True)
        else:
            print(f"      (File trung gian: {workdir})")


if __name__ == "__main__":
    main()
