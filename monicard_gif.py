#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
monicard_gif.py — Shim giu lenh cu `python monicard_gif.py ...`.

Code thuc te da chuyen vao package `monicard/` (xem monicard/cli.py va CLAUDE.md).
File nay chi:
  - goi monicard.cli.main() khi chay truc tiep, va
  - re-export cac ham core cho ai dang `import monicard_gif as core`.
"""
from monicard import (  # noqa: F401  (re-export cho tuong thich nguoc)
    FFMPEG, FFPROBE, RenderConfig, build_vf, crop_rect, detect_focus,
    download_youtube, extract_video_id, ff, hhmmss_to_sec, probe,
    render_segment, require_tools, run, seek_input, warn_odd_fps,
)
from monicard.cli import main
from monicard.export import export_thumbnails, get_exporter  # noqa: F401

if __name__ == "__main__":
    main()
