#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
render.py — Render 1 doan (dung chung cho CLI 1-shot va workflow).

render_segment() gom ca chuoi: detect_focus -> crop_rect -> build_vf ->
warn_odd_fps (neu GIF) -> exporter. Tra ve dict ke hoach; caller tu bom ket qua
vao CutScript (CLI) hoac render_manifest.json (workflow).
"""
import dataclasses
import os

from .config import CS_PER_SEC, ODD_FPS_TOL, SIZE_LADDER, snap_gif_fps
from .detect.focus import crop_rect, detect_focus
from .export import get_exporter
from .filters import build_vf


def warn_odd_fps(fps):
    """Canh bao neu fps khong chia het 100 (guard — render da tu snap ve fps sach)."""
    cs = CS_PER_SEC / fps
    if abs(cs - round(cs)) > ODD_FPS_TOL:
        print(f"      [!] fps={fps} -> {cs:.2f} cs/khung (le), GIF co the giat. "
              f"Nen dung 25/20/12.5/10.")


def _kb(path):
    return os.path.getsize(path) / 1024


def fit_gif_to_budget(src, start, dur, vf, cfg, workdir, out_path, max_kb):
    """Ep GIF xuong <= max_kb bang cach di theo SIZE_LADDER (giam mau -> bayer).

    GIF da xuat 1 lan voi cfg goc (goi trong render_segment). Neu con vuot, thu
    lan luot cac nac co so mau <= cfg.colors (chi giam, khong tang), re-export
    voi CUNG vf (colors/dither khong nam trong vf) va dung o nac dau tien dat.
    Tra ve size_kb cuoi cung. In tung lan thu.
    """
    exporter = get_exporter("gif")
    size = _kb(out_path)
    if size <= max_kb:
        return size
    print(f"      [size] {size:.0f}KB > {max_kb}KB — toi uu theo nac ...")
    tried = {(cfg.colors, cfg.dither)}
    for step in SIZE_LADDER:
        if step["colors"] > cfg.colors:
            continue                       # chi giam, khong tang so mau
        # cung so mau: chi thu neu doi sang bayer (nen tot hon) — tranh re-encode
        # sierra2_4a nang hon khi cfg da dung dither nhe.
        if step["colors"] == cfg.colors and "bayer" not in step["dither"]:
            continue
        key = (step["colors"], step["dither"])
        if key in tried:
            continue
        tried.add(key)
        trial = dataclasses.replace(cfg, colors=step["colors"], dither=step["dither"])
        exporter.export(src, start, dur, vf, trial, workdir, out_path)
        size = _kb(out_path)
        print(f"      [size] colors={step['colors']} dither={step['dither']} "
              f"-> {size:.0f}KB", flush=True)
        if size <= max_kb:
            return size
    print(f"      [size] van {size:.0f}KB > {max_kb}KB — can nhac giam "
          f"--duration/--fps hoac dung --format mp4 (nhe ~3x).")
    return size


def render_segment(src, start, dur, cfg, workdir, out_path, src_w, src_h,
                   dry_run=False, before_export=None):
    """Render mot doan theo cfg. Tra ve {focus, crop, vf, out, size_kb, fps}.

    before_export(plan): hook goi sau khi da dung vf, TRUOC khi xuat (du dry_run) —
    dung de CLI ghi cutscript.json trong moi truong hop.

    Voi GIF: fps duoc SNAP ve gia tri sach (chia het 100) truoc khi build vf —
    ca filter lan manifest deu bao fps da snap; va neu cfg.max_kb>0 thi tu ep
    kich thuoc xuong duoi ngan sach sau khi xuat.
    """
    # GIF: snap fps ve gia tri sach (khong giat) va dung cfg da snap tu day tro di.
    if cfg.format == "gif":
        snapped = snap_gif_fps(cfg.resolved_fps())
        if abs(snapped - cfg.resolved_fps()) > 1e-6:
            print(f"      [fps] {cfg.resolved_fps():g} -> {snapped:g} (snap, GIF muot)")
            cfg = dataclasses.replace(cfg, fps=snapped)
        warn_odd_fps(cfg.resolved_fps())

    fx, fy = detect_focus(src, start, dur, src_w, src_h, cfg.focus)
    crop = crop_rect(src_w, src_h, fx, fy)
    vf = build_vf(crop, cfg)

    plan = {"focus": (fx, fy), "crop": crop, "vf": vf, "out": out_path,
            "size_kb": None, "fps": cfg.resolved_fps()}
    if before_export:
        before_export(plan)
    if not dry_run:
        get_exporter(cfg.format).export(src, start, dur, vf, cfg, workdir, out_path)
        size = _kb(out_path)
        if cfg.format == "gif" and cfg.max_kb and cfg.max_kb > 0:
            size = fit_gif_to_budget(src, start, dur, vf, cfg, workdir, out_path,
                                     cfg.max_kb)
        plan["size_kb"] = size
    return plan
