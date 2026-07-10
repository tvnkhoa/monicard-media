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


def score_scene(src, start, dur, crop, samples=None):
    """Tra ve dict {total, available, sub{...}, raw{...}} cho 1 doan.

    total 0..100; available=False neu thieu OpenCV / khong doc duoc frame.
    `crop` = (wf, hf, xf, yf) dang PHAN SO (0..1) cua khung hinh -> score_scene
    doc lap do phan giai: chay tren source that hay proxy thu nho deu ra cung diem.
    `samples`: so frame lay mau (mac dinh EPIC_SAMPLES); giam de quet nhanh (tune).
    """
    try:
        import cv2
        import numpy as np
    except Exception:
        return {"total": 0.0, "available": False, "note": "thieu OpenCV (opencv-python-headless)"}

    n = max(2, int(samples)) if samples else EPIC_SAMPLES
    cap = cv2.VideoCapture(src)
    wf, hf, xf, yf = crop
    grays, details, contrasts, colors, fits = [], [], [], [], []
    for i in range(n):
        t = start + dur * (i + 0.5) / n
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
        # fit: nang luong bien trong khung crop / tong (crop phan so -> px cua proc frame)
        ph, pw = edge.shape[:2]
        xs, ys = int(xf * pw), int(yf * ph)
        xe = min(pw, xs + max(1, int(wf * pw)))
        ye = min(ph, ys + max(1, int(hf * ph)))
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


def tune_scene(src, base_start, dur, crop, window, step, total_dur, samples=3,
               workers=1):
    """Quet cac moc bat dau quanh `base_start` de tim doan diem epic cao nhat.

    Cham diem tung ung vien bang CUNG mot khung crop va `samples` frame (mac dinh
    3 — coarse, chi de XEP HANG cac cua so; caller do lai focus + cham lai day du
    tai moc thang cuoc). `workers`>1 => cham cac ung vien song song (cv2 nha GIL).
    Tra ve (best_start, best_total, scan) voi scan = list[(start, total)].
    """
    lo, hi = 0.0, max(0.0, total_dur - dur)
    n = max(0, int(round(window / step))) if step > 0 else 0
    offs = [i * step for i in range(-n, n + 1)]
    seen, cands = set(), []
    for o in offs:
        s = min(hi, max(lo, base_start + o))
        key = round(s, 3)
        if key not in seen:
            seen.add(key)
            cands.append(key)

    def _score(s):
        sc = score_scene(src, s, dur, crop, samples=samples)
        return (s, sc.get("total", 0.0)) if sc.get("available") else None

    if workers and workers > 1 and len(cands) > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(workers, len(cands))) as ex:
            scan = [r for r in ex.map(_score, cands) if r]
    else:
        scan = [r for r in (_score(s) for s in cands) if r]

    if not scan:
        return base_start, 0.0, scan
    best = max(scan, key=lambda r: r[1])
    return best[0], best[1], scan
