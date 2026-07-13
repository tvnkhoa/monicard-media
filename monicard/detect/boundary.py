#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
boundary.py — Toi uu do dai doan cat ("khong thua khong thieu").

Y tuong: mot doan dep bat dau tren mot canh (shot) moi, khong vat qua hard-cut,
va khong keo dai qua phan "chet" cuoi. `optimize_cut` chi quet MOT VUNG NHO quanh
moc bat dau (khong quet ca video) nen rat nhanh — tai su dung ky thuat scdet +
metadata da chung minh trong detect/highlight.py (chay cwd=workdir + file metadata
tuong doi de tranh escape dau ':' cua drive-letter Windows).
"""
import os
import re
import uuid

from ..config import (CUT_BOUNDARY_PAD, CUT_MIN_DUR, CUT_PROBE_FPS, CUT_SNAP_TOL,
                      MOTION_SCALE_W, SCDET_THRESHOLD, TAIL_ACTIVITY_FRAC)
from ..ffmpeg import FFMPEG, run


def detect_shot_boundaries(src, workdir, t0, t1):
    """Quet scdet trong vung [t0, t1] -> (boundaries, profile).

    boundaries: list moc (giay, TUYET DOI) noi scdet phat hien chuyen canh.
    profile:    list (t, score) moi frame — score = do chenh giua cac frame,
                dung lam proxy "hoat dong" de cat duoi doan chet.
    Dung input-seek (-ss/-t truoc -i) nen pts_time la TUONG DOI voi t0 -> cong t0.
    """
    dur = max(0.1, t1 - t0)
    # Ten file metadata DUY NHAT moi lan goi: cmd_preview chay cac scene song song
    # tren cung workdir -> ten co dinh se dam nhau. Van la ten TUONG DOI + cwd=workdir
    # (rang buoc Windows: tranh escape ':' cua drive-letter trong filtergraph).
    meta = f"boundary_{uuid.uuid4().hex}.txt"
    run([
        FFMPEG, "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", src,
        "-vf", (f"fps={CUT_PROBE_FPS},scale={MOTION_SCALE_W}:-2,"
                f"scdet=threshold={SCDET_THRESHOLD},metadata=print:file={meta}"),
        "-an", "-f", "null", "-",
    ], cwd=workdir, capture=True)

    path_txt = os.path.join(workdir, meta)
    boundaries, profile, cur_t = [], [], None
    if not os.path.exists(path_txt):
        return boundaries, profile
    try:
        with open(path_txt, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = re.search(r"pts_time:([\d.]+)", line)
                if m:
                    cur_t = t0 + float(m.group(1))
                    continue
                if cur_t is None:
                    continue
                m = re.search(r"lavfi\.scd\.score=([\d.]+)", line)
                if m:
                    profile.append((cur_t, float(m.group(1))))
                # scdet chi dat lavfi.scd.time tren frame co chuyen canh (>= threshold)
                if "lavfi.scd.time=" in line:
                    boundaries.append(cur_t)
    finally:
        try:
            os.remove(path_txt)
        except OSError:
            pass
    return boundaries, profile


def _trim_tail(profile, start, end, min_dur, boundaries=()):
    """Keo `end` ve moc hoat dong cuoi cung (cat duoi doan chet) — "khong thua".

    Chi cat khi co doan duoi ro rang chet: giu it nhat min_dur, va chi cat neu
    tiet kiem >= 0.3s de tranh cat vun. Neu profile rong -> giu nguyen end.

    Bo cac mau trung voi hard-cut: scd.score tai chuyen canh la GAI rat cao, neu
    tinh vao `peak` se lam nguong hoat dong bi keo len -> sai. (Cua so co the vat
    qua 1 canh khi buoc noi min_dur o optimize_cut.)
    """
    tol = 1.0 / CUT_PROBE_FPS
    seg = [(t, s) for (t, s) in profile if start <= t <= end
           and all(abs(t - b) > tol for b in boundaries)]
    if len(seg) < 3:
        return end
    peak = max(s for _t, s in seg) or 1.0
    floor_t = start + min_dur
    last_active = start
    for t, s in seg:
        if s >= TAIL_ACTIVITY_FRAC * peak:
            last_active = t
    cand = max(floor_t, last_active + 1.0 / CUT_PROBE_FPS)
    if cand < end - 0.3:
        return cand
    return end


def optimize_cut(src, workdir, base_start, min_dur, max_dur, total_dur,
                 snap_start=True):
    """Tim (start, dur) toi uu quanh base_start: snap canh + cat duoi doan chet.

    - start: (khi snap_start) snap ve ranh gioi canh trong +/- CUT_SNAP_TOL (uu tien
      ranh gioi ngay TRUOC base_start -> bat dau tren shot moi); nguoc lai giu nguyen.
      Dat snap_start=False khi caller da tu chot start (vd epic-tune trong workflow)
      va chi muon lay DO DAI do tu dung start do -> tranh cap (start,dur) lech nhau.
    - end  : dung o hard-cut ke tiep (khong vat qua canh) va toi da start+max_dur;
      neu ngan hon min_dur thi noi den min_dur (khong thieu); cat duoi doan chet.
    Tra ve (start, dur). An toan khi khong phat hien duoc gi -> (base_start, max_dur).
    """
    min_dur = max(0.5, min(min_dur, max_dur))
    t0 = max(0.0, base_start - CUT_BOUNDARY_PAD)
    t1 = min(total_dur, base_start + max_dur + CUT_BOUNDARY_PAD)
    boundaries, profile = detect_shot_boundaries(src, workdir, t0, t1)

    # 1) snap start ve ranh gioi canh gan (uu tien ngay truoc base_start)
    start = base_start
    if snap_start:
        near = [b for b in boundaries if abs(b - base_start) <= CUT_SNAP_TOL]
        if near:
            before = [b for b in near if b <= base_start + 1e-3]
            start = max(before) if before else min(near, key=lambda b: abs(b - base_start))
    start = max(0.0, min(start, max(0.0, total_dur - min_dur)))

    # 2) end: dung o hard-cut ke tiep, toi da start+max_dur
    hard_cap = min(total_dur, start + max_dur)
    future = [b for b in boundaries if start + 1e-3 < b <= hard_cap]
    end = min(future) if future else hard_cap

    # 3) khong thieu: noi den min_dur neu qua ngan (chap nhan vat qua 1 canh ngan)
    if end - start < min_dur:
        end = min(total_dur, start + min_dur)

    # 4) khong thua: cat duoi doan chet (bo gai scd tai cac hard-cut)
    end = _trim_tail(profile, start, end, min_dur, boundaries)

    dur = max(min_dur if total_dur - start >= min_dur else total_dur - start,
              end - start)
    dur = min(dur, max_dur, total_dur - start)
    return round(start, 3), round(dur, 3)
