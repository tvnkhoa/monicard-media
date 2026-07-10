#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ffmpeg.py — Vo boc chay subprocess + helper dung lenh ffmpeg.

- run()          : chay 1 lenh, tra (returncode, stdout, stderr).
- require_tools() : xac nhan ffmpeg/ffprobe co tren PATH (bao loi som, ro rang).
- ff()           : dung lenh ffmpeg voi prefix [-v <level> -y ...].
- seek_input()   : sinh doan '-ss <start> -t <dur> -i <src>' (input seeking).
"""
import shutil
import subprocess
import sys

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def run(cmd, cwd=None, capture=True, check=True):
    """Chay 1 lenh, tra ve (returncode, stdout, stderr)."""
    proc = subprocess.run(
        cmd, cwd=cwd,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        text=True, encoding="utf-8", errors="replace",
    )
    if check and proc.returncode != 0:
        sys.stderr.write((proc.stderr or "")[-2000:] + "\n")
        raise RuntimeError(f"Lenh that bai ({proc.returncode}): {' '.join(cmd[:4])} ...")
    return proc.returncode, (proc.stdout or ""), (proc.stderr or "")


def require_tools():
    """Bao loi ro rang neu thieu ffmpeg/ffprobe tren PATH."""
    missing = [name for name in ("ffmpeg", "ffprobe") if not shutil.which(name)]
    if missing:
        raise SystemExit(
            "Thieu cong cu tren PATH: " + ", ".join(missing) +
            ". Cai FFmpeg va dam bao ffmpeg/ffprobe co the goi tu terminal.")


def ff(args, cwd=None, check=True, loglevel="error"):
    """Chay ffmpeg voi prefix chuan [FFMPEG -v <level> -y ...]."""
    return run([FFMPEG, "-v", loglevel, "-y", *args], cwd=cwd, check=check)


def seek_input(src, start, dur):
    """Doan input co seek: -ss <start> -t <dur> -i <src> (chinh xac & nhanh)."""
    return ["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src]
