#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
render.py — Render 1 doan (dung chung cho CLI 1-shot va workflow).

render_segment() gom ca chuoi: detect_focus -> crop_rect -> build_vf ->
warn_odd_fps (neu GIF) -> exporter. Tra ve dict ke hoach; caller tu bom ket qua
vao CutScript (CLI) hoac render_manifest.json (workflow).
"""
import os

from .config import CS_PER_SEC, ODD_FPS_TOL
from .detect.focus import crop_rect, detect_focus
from .export import get_exporter
from .filters import build_vf


def warn_odd_fps(fps):
    """Canh bao neu fps khong chia het 100 (chi lien quan GIF)."""
    cs = CS_PER_SEC / fps
    if abs(cs - round(cs)) > ODD_FPS_TOL:
        print(f"      [!] fps={fps} -> {cs:.2f} cs/khung (le), GIF co the giat. "
              f"Nen dung 25/20/12.5/10.")


def render_segment(src, start, dur, cfg, workdir, out_path, src_w, src_h,
                   dry_run=False, before_export=None):
    """Render mot doan theo cfg. Tra ve {focus, crop, vf, out, size_kb}.

    before_export(plan): hook goi sau khi da dung vf, TRUOC khi xuat (du dry_run) —
    dung de CLI ghi cutscript.json trong moi truong hop.
    """
    fx, fy = detect_focus(src, start, dur, src_w, src_h, cfg.focus)
    crop = crop_rect(src_w, src_h, fx, fy)
    vf = build_vf(crop, cfg)
    if cfg.format == "gif":
        warn_odd_fps(cfg.resolved_fps())

    plan = {"focus": (fx, fy), "crop": crop, "vf": vf, "out": out_path, "size_kb": None}
    if before_export:
        before_export(plan)
    if not dry_run:
        get_exporter(cfg.format).export(src, start, dur, vf, cfg, workdir, out_path)
        plan["size_kb"] = os.path.getsize(out_path) / 1024
    return plan
