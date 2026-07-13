#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
monicard — Bo tao GIF/MP4 toi uu cho man hinh badge MoniCard (240x320).

Kien truc theo tang:
  config   : spec thiet bi, hang so, RENDER_DEFAULTS, RenderConfig
  ffmpeg   : run/ff/seek_input, require_tools
  probe    : doc metadata video
  download : yt-dlp
  detect/  : highlight (chon doan) + focus (tam crop)
  filters  : chuoi -vf dang stage
  export   : registry Exporter (gif/mp4)
  render   : render_segment (dung chung)
  cli      : pipeline 1-shot (python monicard_gif.py)
  workflow : workflow 5 buoc (python mc.py)
"""
from .config import (RENDER_DEFAULTS, RenderConfig, TARGET_AR, TARGET_H,
                     TARGET_W, snap_gif_fps)
from .detect.boundary import detect_shot_boundaries, optimize_cut
from .detect.focus import crop_rect, detect_focus
from .detect.highlight import compute_activity, pick_segments
from .download import download_youtube, extract_video_id
from .export import (EXPORTERS, export_still, export_thumbnails, get_exporter,
                     register)
from .ffmpeg import FFMPEG, FFPROBE, ff, require_tools, run, seek_input
from .filters import build_vf
from .probe import hhmmss_to_sec, probe
from .render import render_segment, warn_odd_fps
from .score import score_scene, tune_scene

__all__ = [
    "RENDER_DEFAULTS", "RenderConfig", "TARGET_W", "TARGET_H", "TARGET_AR",
    "run", "ff", "seek_input", "require_tools", "FFMPEG", "FFPROBE",
    "probe", "hhmmss_to_sec", "download_youtube", "extract_video_id",
    "compute_activity", "pick_segments", "detect_focus", "crop_rect",
    "detect_shot_boundaries", "optimize_cut", "snap_gif_fps",
    "build_vf", "get_exporter", "export_thumbnails", "export_still",
    "register", "EXPORTERS", "render_segment", "warn_odd_fps", "score_scene",
    "tune_scene",
]
