#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
config.py — Thong so thiet bi, hang so, va cau hinh render.

MOT nguon su that duy nhat cho:
  - spec cung cua man hinh MoniCard (TARGET_*),
  - moi "magic number" cua pipeline (detection / focus / vignette / size),
  - default cho tung tham so render (RENDER_DEFAULTS),
  - dataclass RenderConfig (goi tham so 1 doan).
"""
from dataclasses import dataclass
from typing import Optional

# ---- Thong so man hinh MoniCard (tu spec/spec.md) — SPEC CUNG, khong doi ------
TARGET_W = 240
TARGET_H = 320
TARGET_AR = TARGET_W / TARGET_H  # 0.75 (w/h), khung doc

# ---- Highlight detection -----------------------------------------------------
MOTION_SAMPLE_FPS = 5       # fps lay mau cho scdet (video da thu nho)
MOTION_SCALE_W = 160        # be rong scale khi do motion
LUFS_SILENCE = -70.0        # duoi nguong nay coi la khoang lang
ACT_MOTION_W = 0.6          # trong so chuyen dong khi gop activity
ACT_AUDIO_W = 0.4           # trong so am thanh khi gop activity
DEDUP_OVERLAP = 0.5         # cac doan ung vien phai cach nhau >= nua do dai

# ---- Crop-zoom (focus) -------------------------------------------------------
FOCUS_PROC_W = 160          # be rong xu ly khi do nang luong
FOCUS_SAMPLES = 16          # so khung lay mau trong doan
FOCUS_MOTION_W = 0.7        # trong so chuyen dong trong nang luong focus
FOCUS_EDGE_W = 0.3          # trong so bien (Sobel) trong nang luong focus
FOCUS_FALLBACK = (0.5, 0.45)  # tam mac dinh khi khong do duoc

# ---- fps / timing GIF --------------------------------------------------------
CS_PER_SEC = 100.0          # GIF do tre khung tinh theo centisecond
ODD_FPS_TOL = 0.02          # dung sai khi kiem tra fps chia het 100
DEFAULT_GIF_FPS = 12.5
DEFAULT_MP4_FPS = 30.0

# ---- Enhance / vignette ------------------------------------------------------
EQ_FILTER = "eq=contrast=1.04:saturation=1.12:brightness=0.01"
VIGNETTE_MIN = 0.35         # angle vignette khi strength=0
VIGNETTE_RANGE = 0.80       # bien do them theo strength (0..1)

# ---- Size --------------------------------------------------------------------
SIZE_WARN_KB = 4096         # canh bao neu GIF vuot ~4MB (bo nho thiet bi)

# ---- Cham diem "epic spotlight scene" (heuristic — chi de tham khao/xep hang) -
# 5 tieu chi (khop rubric trong CLAUDE.md/README):
#   detail   : chu the sac net (nang luong bien Sobel)
#   motion   : khoanh khac dong (chenh lech giua cac frame)
#   contrast : anh sang tuong phan manh (do lech chuan luma)
#   color    : mau ruc / an tuong (Hasler-Susstrunk colorfulness)
#   fit      : diem nhan nam gon trong khung crop 240x320
EPIC_SAMPLES = 6            # so frame lay mau moi scene khi cham diem
EPIC_PROC_W = 240          # be rong xu ly khi cham diem
EPIC_WEIGHTS = {"detail": 0.25, "motion": 0.20, "contrast": 0.20,
                "color": 0.15, "fit": 0.20}          # tong = 1.0
EPIC_REF = {"detail": 55.0, "motion": 32.0, "contrast": 70.0, "color": 90.0}  # ~tran de chuan hoa 0..1
EPIC_LOW = 45.0            # tong diem duoi nguong nay -> goi y "can nhac bo scene"


# ---- Default cho tung tham so render (nguon su that duy nhat) -----------------
RENDER_DEFAULTS = {
    "format": "gif",
    "duration": 4.0,
    "focus": "auto",
    "colors": 256,
    "dither": "sierra2_4a",
    "loop": 0,
    "crf": 18,
    "pix_fmt": "yuv420p",
    "profile": "high",
    "spotlight": True,
    "spotlight_strength": 0.6,
    "enhance": True,
    "sharpen": 0.0,
    "grain": 0.0,
}


@dataclass
class RenderConfig:
    """Goi tham so render cho 1 doan (dung chung cho CLI 1-shot va workflow)."""
    format: str = RENDER_DEFAULTS["format"]
    fps: Optional[float] = None            # None -> lay default theo format
    duration: float = RENDER_DEFAULTS["duration"]
    focus: str = RENDER_DEFAULTS["focus"]
    colors: int = RENDER_DEFAULTS["colors"]
    dither: str = RENDER_DEFAULTS["dither"]
    loop: int = RENDER_DEFAULTS["loop"]
    crf: int = RENDER_DEFAULTS["crf"]
    pix_fmt: str = RENDER_DEFAULTS["pix_fmt"]
    profile: str = RENDER_DEFAULTS["profile"]
    spotlight: bool = RENDER_DEFAULTS["spotlight"]
    spotlight_strength: float = RENDER_DEFAULTS["spotlight_strength"]
    enhance: bool = RENDER_DEFAULTS["enhance"]
    sharpen: float = RENDER_DEFAULTS["sharpen"]
    grain: float = RENDER_DEFAULTS["grain"]

    def resolved_fps(self) -> float:
        """fps thuc te: dung fps neu co, khong thi default theo format."""
        if self.fps is not None:
            return float(self.fps)
        return DEFAULT_MP4_FPS if self.format == "mp4" else DEFAULT_GIF_FPS

    @classmethod
    def from_args(cls, args) -> "RenderConfig":
        """Dung cho CLI 1-shot (argparse Namespace)."""
        return cls(
            format=args.format, fps=args.fps, duration=args.duration,
            focus=args.focus, colors=args.colors, dither=args.dither,
            loop=args.loop, crf=args.crf, pix_fmt=args.pix_fmt,
            profile=args.profile, spotlight=not args.no_spotlight,
            spotlight_strength=args.spotlight_strength,
            enhance=not args.no_enhance, sharpen=args.sharpen, grain=args.grain,
        )

    @classmethod
    def from_scene(cls, scene: dict, defaults: dict) -> "RenderConfig":
        """Dung cho workflow: merge scene -> defaults -> RENDER_DEFAULTS."""
        def r(key):
            return scene.get(key, defaults.get(key, RENDER_DEFAULTS[key]))

        fmt = r("format")
        # fps: giu dung quy tac cu — mp4 dung 'mp4_fps', gif dung 'fps'
        if "fps" in scene:
            fps = float(scene["fps"])
        elif fmt == "mp4":
            fps = float(defaults["mp4_fps"]) if "mp4_fps" in defaults else None
        else:
            fps = float(defaults["fps"]) if "fps" in defaults else None

        return cls(
            format=fmt, fps=fps, duration=float(r("duration")), focus=r("focus"),
            colors=int(r("colors")), dither=r("dither"), loop=int(r("loop")),
            crf=int(r("crf")), pix_fmt=r("pix_fmt"), profile=r("profile"),
            spotlight=bool(r("spotlight")),
            spotlight_strength=float(r("spotlight_strength")),
            enhance=bool(r("enhance")), sharpen=float(r("sharpen")),
            grain=float(r("grain")),
        )
