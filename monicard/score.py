#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
score.py — Cham diem "epic spotlight scene" (heuristic, khong dung model).

score_scene() lay mau vai frame trong doan, tinh 5 tieu chi va gop thanh diem
tong 0..100 de XEP HANG cac quyet dinh trong scenario TRUOC khi render:
  detail (bien Sobel) · motion (chenh lech frame) · contrast (do lech luma) ·
  color (Hasler-Susstrunk) · fit (nang luong bien nam trong khung crop 240x320).

Diem chi la tham khao/xep hang — quyet dinh cuoi van do nguoi/Claude nhin montage.
"""
from .config import (EPIC_PROC_W, EPIC_REF, EPIC_SAMPLES, EPIC_WEIGHTS)


def _colorfulness(bgr, np):
    """Hasler-Susstrunk colorfulness metric (cao = mau ruc/an tuong)."""
    b = bgr[..., 0].astype("float32")
    g = bgr[..., 1].astype("float32")
    r = bgr[..., 2].astype("float32")
    rg = r - g
    yb = 0.5 * (r + g) - b
    return float((rg.std() ** 2 + yb.std() ** 2) ** 0.5 +
                 0.3 * (rg.mean() ** 2 + yb.mean() ** 2) ** 0.5)


def _mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def score_scene(src, start, dur, crop):
    """Tra ve dict {total, available, sub{...}, raw{...}} cho 1 doan.

    total 0..100; available=False neu thieu OpenCV / khong doc duoc frame.
    """
    try:
        import cv2
        import numpy as np
    except Exception:
        return {"total": 0.0, "available": False, "note": "thieu OpenCV (opencv-python-headless)"}

    cap = cv2.VideoCapture(src)
    cw, ch, x, y = crop
    grays, details, contrasts, colors, fits = [], [], [], [], []
    for i in range(EPIC_SAMPLES):
        t = start + dur * (i + 0.5) / EPIC_SAMPLES
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        h0, w0 = frame.shape[:2]
        scale = EPIC_PROC_W / w0
        small = cv2.resize(frame, (EPIC_PROC_W, max(1, int(h0 * scale))))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype("float32")
        edge = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0)) + \
            np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1))
        details.append(float(edge.mean()))
        contrasts.append(float(gray.std()))
        colors.append(_colorfulness(small, np))
        # fit: nang luong bien trong khung crop / tong (crop o toa do goc -> scale ve proc)
        xs, ys = int(x * scale), int(y * scale)
        xe = min(edge.shape[1], xs + max(1, int(cw * scale)))
        ye = min(edge.shape[0], ys + max(1, int(ch * scale)))
        tot = float(edge.sum()) or 1.0
        fits.append(float(edge[ys:ye, xs:xe].sum()) / tot)
        grays.append(gray)
    cap.release()

    if not grays:
        return {"total": 0.0, "available": False, "note": "khong doc duoc frame"}

    motion = 0.0
    if len(grays) > 1:
        import numpy as np  # da import o tren; giu cho ro rang
        diffs = [float(np.abs(grays[i] - grays[i - 1]).mean())
                 for i in range(1, len(grays))]
        motion = _mean(diffs)

    raw = {"detail": _mean(details), "motion": motion, "contrast": _mean(contrasts),
           "color": _mean(colors), "fit": _mean(fits)}
    norm = {
        "detail": min(1.0, raw["detail"] / EPIC_REF["detail"]),
        "motion": min(1.0, raw["motion"] / EPIC_REF["motion"]),
        "contrast": min(1.0, raw["contrast"] / EPIC_REF["contrast"]),
        "color": min(1.0, raw["color"] / EPIC_REF["color"]),
        "fit": max(0.0, min(1.0, raw["fit"])),
    }
    total = 100.0 * sum(EPIC_WEIGHTS[k] * norm[k] for k in EPIC_WEIGHTS)
    return {
        "total": round(total, 1), "available": True,
        "sub": {k: round(v, 3) for k, v in norm.items()},
        "raw": {k: round(v, 2) for k, v in raw.items()},
    }
