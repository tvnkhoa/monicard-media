#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
export.py — Xuat GIF/MP4 qua registry Exporter.

Them dinh dang moi (vd 'webp') = them 1 class @register("webp") — khong sua dispatch.
"""
import os

from .ffmpeg import ff, seek_input

EXPORTERS = {}


def register(fmt):
    """Decorator: dang ky mot Exporter cho dinh dang `fmt`."""
    def deco(cls):
        EXPORTERS[fmt] = cls()
        return cls
    return deco


class Exporter:
    def export(self, src, start, dur, vf, cfg, workdir, out):
        raise NotImplementedError


@register("gif")
class GifExporter(Exporter):
    """palettegen + paletteuse trong MOT graph (giai ma + filter 1 lan).

    `split` tach chuoi filter da xu ly cho ca palettegen (nhin het frame) va
    paletteuse -> khong can file palette.png, khong giai ma + lanczos/eq/vignette
    hai lan. Ket qua tuong duong ban 2-luot cu nhung ~2x nhanh hon.
    """
    def export(self, src, start, dur, vf, cfg, workdir, out):
        print("[5/5] Xuat GIF (palettegen+paletteuse 1 graph) ...")
        ff([*seek_input(src, start, dur),
            "-lavfi",
            (f"[0:v]{vf},split[a][b];"
             f"[a]palettegen=max_colors={cfg.colors}:stats_mode=diff[p];"
             f"[b][p]paletteuse=dither={cfg.dither}:diff_mode=rectangle"),
            "-loop", str(cfg.loop), out])


@register("mp4")
class Mp4Exporter(Exporter):
    """H.264 (libx264) — muot hon GIF, khong gioi han mau/timing."""
    def export(self, src, start, dur, vf, cfg, workdir, out):
        pix_fmt, profile = cfg.pix_fmt, cfg.profile
        if pix_fmt == "yuv444p" and not profile.startswith("high444"):
            profile = "high444"
        print(f"[5/5] Xuat video MP4 (crf={cfg.crf}, {pix_fmt}, {profile}) ...")
        ff([*seek_input(src, start, dur),
            "-vf", vf, "-an",
            "-c:v", "libx264", "-preset", "veryslow", "-crf", str(cfg.crf),
            "-x264-params", "psy-rd=1.0:0.15:aq-mode=3",
            "-pix_fmt", pix_fmt, "-profile:v", profile,
            "-movflags", "+faststart", out])


def get_exporter(fmt):
    if fmt not in EXPORTERS:
        raise SystemExit(f"Dinh dang khong ho tro: {fmt} (co: {', '.join(EXPORTERS)})")
    return EXPORTERS[fmt]


def export_still(src, t, vf, out):
    """Xuat 1 khung tai giay `t` da qua chuoi filter `vf` (dung cho preview)."""
    ff(["-ss", f"{t:.3f}", "-i", src, "-frames:v", "1", "-vf", vf, out])


def export_thumbnails(src, candidates, workdir):
    """Xuat 1 anh dai dien cho moi doan ung vien (de xem truoc kich ban)."""
    d = os.path.join(workdir, "candidates")
    os.makedirs(d, exist_ok=True)
    paths = []
    for i, (s, e, _sc) in enumerate(candidates, 1):
        mid = (s + e) / 2
        p = os.path.join(d, f"cand{i}_{s:.1f}s.jpg")
        ff(["-ss", f"{mid:.3f}", "-i", src, "-frames:v", "1",
            "-vf", "scale=240:-2", p], check=False)
        paths.append(p)
    return paths
