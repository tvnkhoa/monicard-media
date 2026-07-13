#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
filters.py — Chuoi filter ffmpeg (-vf) dang stage to hop.

Moi stage la ham (crop, cfg) -> str | None. `build_vf` chay qua VF_STAGES theo
thu tu va bo qua stage tra None (bi tat). Them hieu ung = them 1 stage vao list.
Thu tu: fps -> crop -> scale -> eq? -> unsharp? -> vignette? -> noise?
"""
from .config import TARGET_H, TARGET_W, VIGNETTE_MIN, VIGNETTE_RANGE


def _s_fps(crop, cfg):
    return f"fps={cfg.resolved_fps()}"


def _s_crop(crop, cfg):
    cw, ch, x, y = crop
    return f"crop={cw}:{ch}:{x}:{y}"


def _s_scale(crop, cfg):
    return f"scale={TARGET_W}:{TARGET_H}:flags=lanczos"


def _s_eq(crop, cfg):
    # mau/tuong phan chinh per-scene (contrast/saturation/brightness tu cfg)
    if not cfg.enhance:
        return None
    return (f"eq=contrast={cfg.contrast:.3f}:saturation={cfg.saturation:.3f}"
            f":brightness={cfg.brightness:.3f}")


def _s_unsharp(crop, cfg):
    # unsharp mask tren kenh luma (chroma giu nguyen) -> sac canh hon
    if cfg.sharpen and cfg.sharpen > 0:
        return f"unsharp=5:5:{cfg.sharpen:.2f}:5:5:0.0"
    return None


def _s_vignette(crop, cfg):
    if not cfg.spotlight:
        return None
    # angle lon -> vignette manh hon; map strength 0..1 -> [MIN .. MIN+RANGE] rad
    strength = max(0.0, min(1.0, cfg.spotlight_strength))
    angle = VIGNETTE_MIN + strength * VIGNETTE_RANGE
    return f"vignette=angle={angle:.3f}"


def _s_noise(crop, cfg):
    # nhieu thoi gian (nhap nhay theo frame) mo phong hat dither GIF.
    # LUU Y: lam file MP4 to hon nhieu (nhieu kho nen).
    if cfg.grain and cfg.grain > 0:
        return f"noise=alls={int(round(cfg.grain))}:allf=t+u"
    return None


VF_STAGES = [_s_fps, _s_crop, _s_scale, _s_eq, _s_unsharp, _s_vignette, _s_noise]
# Khung tinh (preview): bo fps + noise (khong lien quan 1 anh); giu crop/scale/look.
VF_STILL_STAGES = [_s_crop, _s_scale, _s_eq, _s_unsharp, _s_vignette]


def build_vf(crop, cfg, still=False):
    """Ghep chuoi -vf tu cac stage bat trong cfg.

    still=True: dung cho preview 1 khung (bo fps/noise) — cung look crop/spotlight
    nhu ban render nhung khong lien quan toc do khung.
    """
    stages = VF_STILL_STAGES if still else VF_STAGES
    parts = [stage(crop, cfg) for stage in stages]
    return ",".join(p for p in parts if p)
