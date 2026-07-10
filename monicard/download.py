#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""download.py — Tai video YouTube bang yt-dlp (giu lai & dung lai)."""
import os
import re
import sys

from .ffmpeg import run


def extract_video_id(url: str):
    """Lay video id tu cac dang URL YouTube pho bien (11 ky tu)."""
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/embed/)([\w-]{11})", url)
    return m.group(1) if m else None


def download_youtube(url: str, source_dir: str, res: int) -> str:
    """Tai video (<=res p) ve source_dir/<id>.mp4 va GIU LAI. Dung lai neu da co."""
    os.makedirs(source_dir, exist_ok=True)
    vid = extract_video_id(url)
    # da tai truoc do -> dung lai, khong tai lai
    if vid:
        for ext in ("mp4", "mkv", "webm"):
            p = os.path.join(source_dir, f"{vid}.{ext}")
            if os.path.exists(p):
                print(f"[1/5] Dung lai video da tai: {p}")
                return p

    # snapshot thu muc truoc khi tai de nhan dien file MOI (fallback an toan)
    before = {f for f in os.listdir(source_dir)}

    out_tmpl = os.path.join(source_dir, "%(id)s.%(ext)s")
    fmt = (f"bestvideo[height<={res}][ext=mp4]+bestaudio[ext=m4a]/"
           f"best[height<={res}][ext=mp4]/best[height<={res}]/best")
    print(f"[1/5] Tai video: {url}  (<= {res}p)  -> {source_dir}/")
    run([
        sys.executable, "-m", "yt_dlp",
        "-f", fmt, "--merge-output-format", "mp4",
        "--no-playlist", "--quiet", "--no-warnings",
        "-o", out_tmpl, url,
    ], capture=True)

    # uu tien khop theo id
    if vid:
        for ext in ("mp4", "mkv", "webm"):
            p = os.path.join(source_dir, f"{vid}.{ext}")
            if os.path.exists(p):
                return p
    # fallback: chi xet file MOI xuat hien sau khi tai (khong vo nham file cu)
    new_files = [os.path.join(source_dir, f) for f in os.listdir(source_dir)
                 if f not in before]
    new_files = [f for f in new_files if os.path.isfile(f)]
    if new_files:
        return max(new_files, key=os.path.getmtime)
    raise RuntimeError("Khong tim thay file video sau khi tai.")
