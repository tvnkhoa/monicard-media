#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
focus.py — Chien luoc tim tam crop-zoom (khong dung model).

Kien truc mo rong (vua phai): moi cach dat tam la mot FocusStrategy trong
`FOCUS_STRATEGIES` (theo mode). Muon them chien luoc moi (vd FaceDetectorYN + ONNX)
chi can them 1 class va dang ky vao registry — `detect_focus` khong doi.

LUU Y: co y KHONG dung Haar cascade (OpenCV 5.x da bo khoi Python API).
EnergyFocus dung heuristic motion (frame differencing) + bien (Sobel).
"""
from ..config import (FOCUS_EDGE_W, FOCUS_FALLBACK, FOCUS_MOTION_W,
                      FOCUS_PROC_W, FOCUS_SAMPLES, TARGET_AR)


def _window_center(profile, win_frac: float, fallback: float):
    """Tim tam cua so (width = win_frac) co tong nang luong lon nhat tren 1 truc."""
    import numpy as np
    n = len(profile)
    if n == 0 or profile.sum() <= 1e-9:
        return fallback
    win = max(1, int(round(n * win_frac)))
    if win >= n:
        return fallback
    csum = np.concatenate([[0.0], np.cumsum(profile)])
    best_i, best_v = 0, -1.0
    for i in range(0, n - win + 1):
        v = csum[i + win] - csum[i]
        if v > best_v:
            best_v, best_i = v, i
    return (best_i + win / 2) / n


class FocusStrategy:
    def focus(self, src, start, dur, src_w, src_h):
        raise NotImplementedError


class CenterFocus(FocusStrategy):
    """Luon lay giua khung."""
    def focus(self, src, start, dur, src_w, src_h):
        return 0.5, 0.5


class EnergyFocus(FocusStrategy):
    """Bam vung nhieu chuyen dong + chi tiet nhat (0.7*motion + 0.3*bien)."""
    def focus(self, src, start, dur, src_w, src_h):
        try:
            import cv2
            import numpy as np
        except Exception:
            return FOCUS_FALLBACK

        cap = cv2.VideoCapture(src)
        energy, prev = None, None
        for i in range(FOCUS_SAMPLES):
            t = start + dur * (i + 0.5) / FOCUS_SAMPLES
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = cap.read()
            if not ok:
                continue
            h0, w0 = frame.shape[:2]
            scale = FOCUS_PROC_W / w0
            small = cv2.resize(frame, (FOCUS_PROC_W, max(1, int(h0 * scale))))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype("float32")
            # bien (chi tiet) bang Sobel
            edge = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0)) + \
                np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1))
            e = FOCUS_EDGE_W * edge
            # chuyen dong = chenh lech voi frame truoc
            if prev is not None and prev.shape == gray.shape:
                e = e + FOCUS_MOTION_W * np.abs(gray - prev) * \
                    (edge.max() / 255.0 if edge.max() else 1.0)
            prev = gray
            energy = e if energy is None else energy + e
        cap.release()

        if energy is None:
            return FOCUS_FALLBACK
        col = energy.sum(axis=0)   # nang luong theo cot -> truc X
        row = energy.sum(axis=1)   # nang luong theo hang -> truc Y
        wide = src_w / src_h > TARGET_AR
        fx = _window_center(col, TARGET_AR if wide else 1.0, 0.5)
        fy = _window_center(row, 1.0 if wide else (1 / TARGET_AR), 0.45)
        return fx, fy


# Registry theo mode. Them chien luoc = them 1 dong o day.
FOCUS_STRATEGIES = {
    "center": CenterFocus(),
    "auto": EnergyFocus(),
    "face": EnergyFocus(),
    "subject": EnergyFocus(),
}


def detect_focus(path: str, start: float, dur: float, src_w: int, src_h: int, mode: str):
    """Tra ve (focus_x, focus_y) chuan hoa 0..1 de dat tam crop."""
    strat = FOCUS_STRATEGIES.get(mode, FOCUS_STRATEGIES["auto"])
    return strat.focus(path, start, dur, src_w, src_h)


def crop_rect(src_w: int, src_h: int, focus_x: float, focus_y: float):
    """Tinh hinh chu nhat crop dung ti le 240:320 bam theo focus."""
    if src_w / src_h > TARGET_AR:      # nguon rong hon -> crop chieu ngang
        ch = src_h
        cw = int(round(src_h * TARGET_AR))
    else:                              # nguon cao hon -> crop chieu doc
        cw = src_w
        ch = int(round(src_w / TARGET_AR))
    cw -= cw % 2
    ch -= ch % 2
    x = int(round(focus_x * src_w - cw / 2))
    y = int(round(focus_y * src_h - ch / 2))
    x = max(0, min(src_w - cw, x))
    y = max(0, min(src_h - ch, y))
    return cw, ch, x, y
