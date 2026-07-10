#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe.py — Doc metadata video (ffprobe) + parse thoi gian."""
import json
import re
from typing import Optional

from .ffmpeg import FFPROBE, run


def hhmmss_to_sec(v) -> Optional[float]:
    """Chuyen '90', '1:30', '00:01:30.5' -> giay (float). None neu input None."""
    if v is None:
        return None
    v = str(v).strip()
    if re.fullmatch(r"[\d.]+", v):
        return float(v)
    parts = [float(p) for p in v.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    h, m, s = parts[-3], parts[-2], parts[-1]
    return h * 3600 + m * 60 + s


def probe(path: str):
    """Tra ve (duration, width, height, fps). Bao loi ro neu file thieu luong video."""
    _, out, _ = run([
        FFPROBE, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate:format=duration",
        "-of", "json", path,
    ])
    try:
        data = json.loads(out)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"ffprobe tra ve JSON khong hop le cho: {path} ({e})")

    streams = data.get("streams") or []
    if not streams:
        raise RuntimeError(f"Khong tim thay luong video (co the la file audio-only/hong): {path}")
    st = streams[0]
    try:
        w, h = int(st["width"]), int(st["height"])
    except (KeyError, TypeError, ValueError):
        raise RuntimeError(f"Thieu width/height trong luong video: {path}")

    num, den = (st.get("avg_frame_rate") or "25/1").split("/")
    fps = float(num) / float(den) if float(den) else 25.0

    dur_raw = (data.get("format") or {}).get("duration")
    if dur_raw is None:
        raise RuntimeError(f"Thieu thong tin duration: {path}")
    return float(dur_raw), w, h, fps
