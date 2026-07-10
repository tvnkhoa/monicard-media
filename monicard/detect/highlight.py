#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
highlight.py — Chon "khoanh khac hay" bang cach gop nhieu tin hieu.

Kien truc mo rong (vua phai): moi tin hieu la mot Scorer trong `SCORERS`.
Muon them tin hieu moi (vd phat hien mat/text) chi can them 1 Scorer vao list —
`compute_activity` tu dong grid + normalize + gop theo trong so. Giu nguyen ky
thuat cu (scdet cho motion, ebur128 cho audio; chay voi cwd=workdir + file metadata
tuong doi — rang buoc co y de tranh escape dau ':' cua drive-letter Windows).
"""
import math
import os
import re

from ..config import (ACT_AUDIO_W, ACT_MOTION_W, DEDUP_OVERLAP, LUFS_SILENCE,
                      MOTION_SAMPLE_FPS, MOTION_SCALE_W)
from ..ffmpeg import FFMPEG, run


def _norm(arr, lo, hi):
    rng = (hi - lo) or 1.0
    return [max(0.0, min(1.0, (x - lo) / rng)) for x in arr]


class Scorer:
    """Mot tin hieu cham diem. `sample` tra list (t, gia_tri); `normalize` chuan hoa luoi."""
    name = "base"
    weight = 1.0
    fill = 0.0

    def sample(self, src, workdir, duration):
        raise NotImplementedError

    def normalize(self, grid):
        raise NotImplementedError


class MotionScorer(Scorer):
    name = "motion"
    weight = ACT_MOTION_W
    fill = 0.0

    def sample(self, src, workdir, duration):
        """Diem chuyen dong theo thoi gian (scdet tren video da thu nho)."""
        scores_file = "motion.txt"
        run([
            FFMPEG, "-v", "error", "-i", src,
            "-vf", (f"fps={MOTION_SAMPLE_FPS},scale={MOTION_SCALE_W}:-2,"
                    f"scdet=s=0,metadata=print:file={scores_file}"),
            "-an", "-f", "null", "-",
        ], cwd=workdir, capture=True)
        path_txt = os.path.join(workdir, scores_file)
        out, cur_t = [], None
        with open(path_txt, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = re.search(r"pts_time:([\d.]+)", line)
                if m:
                    cur_t = float(m.group(1))
                m = re.search(r"lavfi\.scd\.score=([\d.]+)", line)
                if m and cur_t is not None:
                    out.append((cur_t, float(m.group(1))))
        return out

    def normalize(self, grid):
        if any(m > 0 for m in grid):
            return _norm(grid, 0.0, max(grid))
        return [0.0] * len(grid)


class AudioScorer(Scorer):
    name = "audio"
    weight = ACT_AUDIO_W
    fill = LUFS_SILENCE

    def sample(self, src, workdir, duration):
        """Do lon (momentary loudness, LUFS) theo thoi gian bang ebur128."""
        _, _, err = run([
            FFMPEG, "-v", "info", "-i", src,
            "-af", "ebur128=metadata=1", "-f", "null", "-",
        ], cwd=workdir, capture=True, check=False)
        out = []
        for m in re.finditer(r"t:\s*([\d.]+)\s.*?M:\s*(-?[\d.]+)", err):
            t, lufs = float(m.group(1)), float(m.group(2))
            if lufs > LUFS_SILENCE:  # bo qua khoang lang gan tuyet doi
                out.append((t, lufs))
        return out

    def normalize(self, grid):
        real = [x for x in grid if x > LUFS_SILENCE]
        if real:
            return _norm(grid, min(real), max(real))
        return [0.0] * len(grid)


# Danh sach tin hieu — them 1 Scorer vao day de mo rong.
SCORERS = [MotionScorer(), AudioScorer()]


def compute_activity(src, workdir, duration, step=1.0):
    """Gop tat ca Scorer ve luoi activity theo giay (da chuan hoa + gop trong so)."""
    n = max(1, int(math.ceil(duration / step)))
    total = [0.0] * n
    for sc in SCORERS:
        grid = [sc.fill] * n
        for t, v in sc.sample(src, workdir, duration):
            i = min(n - 1, int(t / step))
            grid[i] = max(grid[i], v)
        norm = sc.normalize(grid)
        for i in range(n):
            total[i] += sc.weight * norm[i]
    return total


def pick_segments(activity, seg_len: float, n_candidates: int, step=1.0):
    """Cua so truot -> danh sach doan ung vien (start, end, score), giam dan."""
    win = max(1, int(round(seg_len / step)))
    total = len(activity)
    scored = []
    for i in range(0, max(1, total - win + 1)):
        s = sum(activity[i:i + win]) / win
        scored.append((i * step, min((i + win) * step, total * step), round(s, 4)))
    scored.sort(key=lambda x: x[2], reverse=True)
    # loc trung lap (cac doan cach nhau >= nua do dai)
    picked = []
    for seg in scored:
        if all(abs(seg[0] - p[0]) >= seg_len * DEDUP_OVERLAP for p in picked):
            picked.append(seg)
        if len(picked) >= n_candidates:
            break
    return picked
