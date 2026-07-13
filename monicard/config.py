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


def snap_gif_fps(fps):
    """Snap fps GIF ve gia tri 'sach' gan nhat (chia het 100 -> khong giat).

    Chon phan tu gan nhat trong CLEAN_GIF_FPS; hoa (deu khoang cach) -> chon gia
    tri CAO hon cho muot. Chi dung cho GIF (MP4 khong bi rang buoc centisecond).
    """
    # CLEAN_GIF_FPS la global (dinh nghia ben duoi) — resolve khi GOI, khong khi def.
    return min(CLEAN_GIF_FPS, key=lambda c: (abs(c - fps), -c))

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
# fps GIF "sach" (chia het 100 -> do tre khung deu centisecond -> khong giat).
# render_segment tu snap fps GIF ve gia tri gan nhat trong day nay.
CLEAN_GIF_FPS = [25.0, 20.0, 12.5, 10.0, 5.0]

# ---- Enhance / vignette ------------------------------------------------------
# Mac dinh eq (mau/tuong phan) — cac gia tri nay la default cho knob per-scene
# contrast/saturation/brightness; filters._s_eq dung cfg de dung chuoi eq=.
EQ_CONTRAST = 1.04
EQ_SATURATION = 1.12
EQ_BRIGHTNESS = 0.01
VIGNETTE_MIN = 0.35         # angle vignette khi strength=0
VIGNETTE_RANGE = 0.80       # bien do them theo strength (0..1)

# ---- Size --------------------------------------------------------------------
SIZE_WARN_KB = 4096         # canh bao neu GIF vuot ~4MB (bo nho thiet bi)
DEVICE_BUDGET_KB = 6144     # ngan sach 1 clip tren thiet bi (~6MB, xem CLAUDE.md)
# Nac giam kich thuoc GIF khi vuot ngan sach: giam so mau truoc, roi doi sang
# dither bayer (co chu ky, nen tot hon nhieu so voi error-diffusion sierra2_4a).
SIZE_LADDER = [
    {"colors": 256, "dither": "sierra2_4a"},
    {"colors": 192, "dither": "sierra2_4a"},
    {"colors": 128, "dither": "bayer:bayer_scale=2"},
    {"colors": 96, "dither": "bayer:bayer_scale=3"},
    {"colors": 64, "dither": "bayer:bayer_scale=3"},
]

# ---- Best-cut (toi uu do dai doan — "khong thua khong thieu") -----------------
CUT_MIN_DUR = 2.0           # do dai toi thieu 1 doan (khong thieu)
SCDET_THRESHOLD = 10.0      # nguong scdet (thang 0..100): cao hon -> chi cut ro moi tinh
CUT_SNAP_TOL = 1.0          # snap start ve ranh gioi canh trong +/- giay nay
CUT_BOUNDARY_PAD = 1.5      # noi rong vung quet ranh gioi (giay) 2 dau
CUT_PROBE_FPS = 10          # fps lay mau khi quet ranh gioi canh (vung nho)
TAIL_ACTIVITY_FRAC = 0.5    # cat duoi khi motion tut duoi ti le nay so voi dinh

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
    "contrast": EQ_CONTRAST,        # eq mau/tuong phan — chinh per-scene khi enhance=True
    "saturation": EQ_SATURATION,
    "brightness": EQ_BRIGHTNESS,
    "sharpen": 0.0,
    "grain": 0.0,
    "max_kb": 0,   # 0 = tat auto-fit; >0 = ep GIF xuong duoi nguong (KB)
    # cach fit khi vuot max_kb:
    #   "quality" = giam mau/dither theo SIZE_LADDER (giu do dai) — mac dinh, hop MV thuong.
    #   "trim"    = giu nguyen mau/net, CAT bot tung SHOT nguyen tu cuoi (snap ve hard-cut)
    #               cho den khi lot ngan sach — "khong thua": khong cat lung giua 1 doan.
    "fit_mode": "quality",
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
    contrast: float = RENDER_DEFAULTS["contrast"]
    saturation: float = RENDER_DEFAULTS["saturation"]
    brightness: float = RENDER_DEFAULTS["brightness"]
    sharpen: float = RENDER_DEFAULTS["sharpen"]
    grain: float = RENDER_DEFAULTS["grain"]
    max_kb: int = RENDER_DEFAULTS["max_kb"]
    fit_mode: str = RENDER_DEFAULTS["fit_mode"]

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
            enhance=not args.no_enhance,
            contrast=getattr(args, "contrast", RENDER_DEFAULTS["contrast"]),
            saturation=getattr(args, "saturation", RENDER_DEFAULTS["saturation"]),
            brightness=getattr(args, "brightness", RENDER_DEFAULTS["brightness"]),
            sharpen=args.sharpen, grain=args.grain,
            max_kb=int(getattr(args, "max_kb", 0) or 0),
            fit_mode=getattr(args, "fit_mode", RENDER_DEFAULTS["fit_mode"]),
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
            enhance=bool(r("enhance")),
            contrast=float(r("contrast")), saturation=float(r("saturation")),
            brightness=float(r("brightness")),
            sharpen=float(r("sharpen")),
            grain=float(r("grain")), max_kb=int(r("max_kb")),
            fit_mode=str(r("fit_mode")),
        )
