#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
monicard_gif.py
================
Tao GIF toi uu cho man hinh MoniCard (2.8", 240 x 320) tu video YouTube.

Pipeline (1 lenh, chay end-to-end):
    1. Download  : tai video tu YouTube bang yt-dlp (hoac dung file local).
    2. Highlight : tu dong phat hien "khoanh khac hay" (motion + audio loudness),
                   xuat ra "kich ban cut" (danh sach doan ung vien + doan duoc chon).
    3. Crop-zoom : crop/zoom bam chu the (dò mat bang OpenCV) ve dung khung 240x320 doc.
    4. Spotlight : hieu ung den san khau (vignette lam toi vien, sang trung tam).
    5. Export    : xuat GIF toi uu bang palettegen/paletteuse (uu tien chat luong/muot).

Vi du:
    python monicard_gif.py "https://youtu.be/XXXX" -o idol.gif
    python monicard_gif.py video.mp4 --start 00:31 --duration 4 -o clip.gif
    python monicard_gif.py "https://youtu.be/XXXX" --dry-run     # chi xuat kich ban, khong render
"""

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, asdict, field
from typing import List, Optional, Tuple

# ---- Thong so man hinh MoniCard (tu spec.md) ---------------------------------
TARGET_W = 240
TARGET_H = 320
TARGET_AR = TARGET_W / TARGET_H  # 0.75 (w/h), khung doc

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


# ============================================================ helpers =========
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


def hhmmss_to_sec(v: str) -> float:
    """Chuyen '90', '1:30', '00:01:30.5' -> giay (float)."""
    if v is None:
        return None
    v = str(v).strip()
    if re.fullmatch(r"[\d.]+", v):
        return float(v)
    parts = v.split(":")
    parts = [float(p) for p in parts]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    h, m, s = parts[-3], parts[-2], parts[-1]
    return h * 3600 + m * 60 + s


def probe(path: str):
    """Tra ve (duration, width, height, fps)."""
    _, out, _ = run([
        FFPROBE, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate:format=duration",
        "-of", "json", path,
    ])
    data = json.loads(out)
    st = data["streams"][0]
    w, h = int(st["width"]), int(st["height"])
    num, den = (st.get("avg_frame_rate") or "25/1").split("/")
    fps = float(num) / float(den) if float(den) else 25.0
    dur = float(data["format"]["duration"])
    return dur, w, h, fps


# ============================================================ download ========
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
    # tim file vua tai
    if vid:
        for ext in ("mp4", "mkv", "webm"):
            p = os.path.join(source_dir, f"{vid}.{ext}")
            if os.path.exists(p):
                return p
    files = [os.path.join(source_dir, f) for f in os.listdir(source_dir)]
    files = [f for f in files if os.path.isfile(f)]
    if files:
        return max(files, key=os.path.getmtime)
    raise RuntimeError("Khong tim thay file video sau khi tai.")


# ==================================================== highlight detection =====
def _sample_motion(path: str, workdir: str) -> List[Tuple[float, float]]:
    """Diem chuyen dong theo thoi gian (dung scdet tren video da thu nho)."""
    scores_file = "motion.txt"
    run([
        FFMPEG, "-v", "error", "-i", path,
        "-vf", "fps=5,scale=160:-2,scdet=s=0,metadata=print:file=" + scores_file,
        "-an", "-f", "null", "-",
    ], cwd=workdir, capture=True)
    path_txt = os.path.join(workdir, scores_file)
    out = []
    cur_t = None
    with open(path_txt, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = re.search(r"pts_time:([\d.]+)", line)
            if m:
                cur_t = float(m.group(1))
            m = re.search(r"lavfi\.scd\.score=([\d.]+)", line)
            if m and cur_t is not None:
                out.append((cur_t, float(m.group(1))))
    return out


def _sample_audio(path: str, workdir: str) -> List[Tuple[float, float]]:
    """Do lon (momentary loudness, LUFS) theo thoi gian bang ebur128."""
    _, _, err = run([
        FFMPEG, "-v", "info", "-i", path,
        "-af", "ebur128=metadata=1", "-f", "null", "-",
    ], cwd=workdir, capture=True, check=False)
    out = []
    for m in re.finditer(r"t:\s*([\d.]+)\s.*?M:\s*(-?[\d.]+)", err):
        t = float(m.group(1))
        lufs = float(m.group(2))
        if lufs > -70:  # bo qua khoang lang gan tuyet doi
            out.append((t, lufs))
    return out


def _grid(duration: float, motion, audio, step=1.0):
    """Gop motion + audio ve luoi theo giay, tra ve mang activity da chuan hoa."""
    n = max(1, int(math.ceil(duration / step)))
    mo = [0.0] * n
    au = [-70.0] * n
    for t, s in motion:
        i = min(n - 1, int(t / step))
        mo[i] = max(mo[i], s)
    for t, l in audio:
        i = min(n - 1, int(t / step))
        au[i] = max(au[i], l)

    def norm(arr, lo, hi):
        rng = (hi - lo) or 1.0
        return [max(0.0, min(1.0, (x - lo) / rng)) for x in arr]

    if any(m > 0 for m in mo):
        hi = max(mo)
        mo_n = norm(mo, 0.0, hi)
    else:
        mo_n = [0.0] * n
    real_au = [x for x in au if x > -70]
    if real_au:
        au_n = norm(au, min(real_au), max(real_au))
    else:
        au_n = [0.0] * n
    # activity = 60% chuyen dong + 40% am thanh
    activity = [0.6 * mo_n[i] + 0.4 * au_n[i] for i in range(n)]
    return activity


def pick_segments(activity, seg_len: float, n_candidates: int, step=1.0):
    """Cua so truot -> danh sach doan ung vien (start, end, score), sap xep giam dan."""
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
        if all(abs(seg[0] - p[0]) >= seg_len * 0.5 for p in picked):
            picked.append(seg)
        if len(picked) >= n_candidates:
            break
    return picked


# ==================================================== crop-zoom (focus) =======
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


def detect_focus(path: str, start: float, dur: float, src_w: int, src_h: int, mode: str):
    """Tra ve (focus_x, focus_y) chuan hoa 0..1 de dat tam crop.

    'center' -> giua khung. 'auto'/'subject'/'face' -> bam vung nhieu chuyen dong
    va chi tiet nhat (nang luong = 0.7*motion + 0.3*bien), khong can model.
    """
    if mode == "center":
        return 0.5, 0.5
    try:
        import cv2
        import numpy as np
    except Exception:
        return 0.5, 0.45

    cap = cv2.VideoCapture(path)
    proc_w = 160
    energy = None
    prev = None
    samples = 16
    for i in range(samples):
        t = start + dur * (i + 0.5) / samples
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        h0, w0 = frame.shape[:2]
        scale = proc_w / w0
        small = cv2.resize(frame, (proc_w, max(1, int(h0 * scale))))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype("float32")
        # bien (chi tiet) bang Sobel
        edge = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0)) + \
            np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1))
        e = 0.3 * edge
        # chuyen dong = chenh lech voi frame truoc
        if prev is not None and prev.shape == gray.shape:
            e = e + 0.7 * np.abs(gray - prev) * (edge.max() / (255.0) if edge.max() else 1.0)
        prev = gray
        energy = e if energy is None else energy + e
    cap.release()

    if energy is None:
        return 0.5, 0.45
    col = energy.sum(axis=0)   # nang luong theo cot -> truc X
    row = energy.sum(axis=1)   # nang luong theo hang -> truc Y
    fx = _window_center(col, TARGET_AR if src_w / src_h > TARGET_AR else 1.0, 0.5)
    fy = _window_center(row, 1.0 if src_w / src_h > TARGET_AR else (1 / TARGET_AR), 0.45)
    return fx, fy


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


# ==================================================== filter + export =========
def warn_odd_fps(fps):
    """Canh bao neu fps khong chia het 100 (chi lien quan GIF)."""
    cs = 100.0 / fps
    if abs(cs - round(cs)) > 0.02:
        print(f"      [!] fps={fps} -> {cs:.2f} cs/khung (le), GIF co the giat. "
              f"Nen dung 25/20/12.5/10.")


def build_vf(crop, fps, spotlight, spot_strength, enhance, sharpen=0.0, grain=0.0):
    cw, ch, x, y = crop
    parts = [
        f"fps={fps}",
        f"crop={cw}:{ch}:{x}:{y}",
        f"scale={TARGET_W}:{TARGET_H}:flags=lanczos",
    ]
    if enhance:
        parts.append("eq=contrast=1.04:saturation=1.12:brightness=0.01")
    if sharpen and sharpen > 0:
        # unsharp mask tren kenh luma (chroma giu nguyen) -> sac canh hon
        parts.append(f"unsharp=5:5:{sharpen:.2f}:5:5:0.0")
    if spotlight:
        # angle lon -> vignette manh hon; map strength 0..1 -> [0.35 .. 1.15] rad
        angle = 0.35 + max(0.0, min(1.0, spot_strength)) * 0.80
        parts.append(f"vignette=angle={angle:.3f}")
    if grain and grain > 0:
        # nhieu thoi gian (nhap nhay theo frame) -> mo phong hat dither cua GIF.
        # LUU Y: lam file MP4 to hon nhieu (nhieu kho nen).
        parts.append(f"noise=alls={int(round(grain))}:allf=t+u")
    return ",".join(parts)


def export_gif(src, start, dur, vf, colors, dither, loop, workdir, out_path):
    palette = os.path.join(workdir, "palette.png")
    print("[5/5] Tao palette + xuat GIF ...")
    run([
        FFMPEG, "-v", "error", "-y",
        "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src,
        "-vf", f"{vf},palettegen=max_colors={colors}:stats_mode=diff",
        palette,
    ])
    run([
        FFMPEG, "-v", "error", "-y",
        "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src,
        "-i", palette,
        "-lavfi", f"[0:v]{vf}[s];[s][1:v]paletteuse=dither={dither}:diff_mode=rectangle",
        "-loop", str(loop),
        out_path,
    ])


def export_mp4(src, start, dur, vf, out, crf=18, pix_fmt="yuv420p", profile="high"):
    """Xuat video MP4 (H.264) — muot hon GIF, khong gioi han mau/timing.

    Net hon GIF khi: crf thap (16-18) + profile high (CABAC/B-frame) + preset slow.
    pix_fmt='yuv444p' bo chroma subsampling -> cạnh mau net nhat (can may/thiet bi
    ho tro profile high444). Neu thiet bi kho tinh, dat profile='baseline'.
    """
    if pix_fmt == "yuv444p" and not profile.startswith("high444"):
        profile = "high444"
    print(f"[5/5] Xuat video MP4 (crf={crf}, {pix_fmt}, {profile}) ...")
    run([
        FFMPEG, "-v", "error", "-y",
        "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src,
        "-vf", vf, "-an",
        "-c:v", "libx264", "-preset", "veryslow", "-crf", str(crf),
        "-x264-params", "psy-rd=1.0:0.15:aq-mode=3",
        "-pix_fmt", pix_fmt, "-profile:v", profile,
        "-movflags", "+faststart",
        out,
    ])


def export_thumbnails(src, candidates, workdir):
    """Xuat 1 anh dai dien cho moi doan ung vien (de xem truoc kich ban)."""
    d = os.path.join(workdir, "candidates")
    os.makedirs(d, exist_ok=True)
    paths = []
    for i, (s, e, _sc) in enumerate(candidates, 1):
        mid = (s + e) / 2
        p = os.path.join(d, f"cand{i}_{s:.1f}s.jpg")
        run([FFMPEG, "-v", "error", "-y", "-ss", f"{mid:.3f}", "-i", src,
             "-frames:v", "1", "-vf", "scale=240:-2", p], check=False)
        paths.append(p)
    return paths


# ============================================================ main ============
@dataclass
class CutScript:
    source: str
    duration_sec: float
    src_resolution: str
    target_resolution: str
    segment_len_sec: float
    candidates: List[dict] = field(default_factory=list)
    chosen: Optional[dict] = None
    focus: Optional[dict] = None
    crop: Optional[dict] = None
    gif: Optional[dict] = None
    ffmpeg_vf: Optional[str] = None


def main():
    ap = argparse.ArgumentParser(
        description="Tao GIF 240x320 cho MoniCard tu video YouTube.")
    ap.add_argument("source", help="URL YouTube hoac duong dan file video local.")
    ap.add_argument("-o", "--out", default="output/monicard.gif",
                    help="File GIF dau ra (mac dinh trong thu muc output/).")
    # chon doan
    ap.add_argument("--start", help="Mốc bat dau (vd 00:31). Bo qua auto-highlight neu dat.")
    ap.add_argument("--duration", type=float, default=4.0, help="Do dai doan cat (giay).")
    ap.add_argument("--candidates", type=int, default=5, help="So doan ung vien trong kich ban.")
    # crop
    ap.add_argument("--focus", choices=["auto", "face", "center"], default="auto",
                    help="Cach dat tam crop-zoom (auto=do mat, fallback giua).")
    # spotlight
    ap.add_argument("--no-spotlight", action="store_true", help="Tat hieu ung den spotlight.")
    ap.add_argument("--spotlight-strength", type=float, default=0.6, help="Do manh vignette 0..1.")
    ap.add_argument("--no-enhance", action="store_true", help="Tat tang tuong phan/mau.")
    ap.add_argument("--sharpen", type=float, default=0.0,
                    help="Do lam sac (unsharp), vd 0.8-1.5. 0 = tat.")
    ap.add_argument("--grain", type=float, default=0.0,
                    help="Hat nhieu mo phong dither GIF (vd 4). Lam file MP4 to hon.")
    # gif (uu tien chat luong/muot)
    ap.add_argument("--format", choices=["gif", "mp4"], default="gif",
                    help="Dinh dang dau ra. mp4 muot hon & nhe hon, khong gioi han mau.")
    ap.add_argument("--fps", type=float, default=None,
                    help="FPS. Mac dinh 12.5 (gif) / 30 (mp4). GIF nen chia het 100.")
    ap.add_argument("--crf", type=int, default=18, help="Chat luong MP4 (thap = net hon, 16-18 tot).")
    ap.add_argument("--pix-fmt", default="yuv420p", help="MP4 pixel format. yuv444p net nhat (can ho tro).")
    ap.add_argument("--profile", default="high", help="MP4 H.264 profile (high/main/baseline).")
    ap.add_argument("--colors", type=int, default=256, help="So mau GIF (<=256).")
    ap.add_argument("--dither", default="sierra2_4a", help="Kieu dither paletteuse.")
    ap.add_argument("--loop", type=int, default=0, help="So lan lap (0 = vo han).")
    # khac
    ap.add_argument("--res", type=int, default=1080, help="Do phan giai toi da khi tai (p).")
    ap.add_argument("--source-dir", default="source",
                    help="Thu muc luu video tai tu YouTube (giu lai, dung lai lan sau).")
    ap.add_argument("--workdir", help="Thu muc lam viec (mac dinh: tam).")
    ap.add_argument("--keep", action="store_true", help="Giu lai file trung gian.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Chi xuat kich ban cut + thumbnail, khong render GIF.")
    args = ap.parse_args()

    workdir = args.workdir or tempfile.mkdtemp(prefix="monicard_")
    os.makedirs(workdir, exist_ok=True)
    cleanup = (not args.keep) and (args.workdir is None)

    # fps mac dinh theo dinh dang; chuyen duoi file cho khop format
    if args.fps is None:
        args.fps = 30.0 if args.format == "mp4" else 12.5
    if args.format == "mp4" and args.out.lower().endswith(".gif"):
        args.out = args.out[:-4] + ".mp4"
    elif args.format == "gif" and args.out.lower().endswith(".mp4"):
        args.out = args.out[:-4] + ".gif"

    # tu tao thu muc dau ra (vd output/) neu chua co
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)

    try:
        # 1) nguon
        is_url = re.match(r"https?://", args.source)
        src = download_youtube(args.source, args.source_dir, args.res) if is_url else args.source
        if not os.path.exists(src):
            raise SystemExit(f"Khong tim thay file: {src}")
        # duong dan tuyet doi: cac buoc ffmpeg chay voi cwd=workdir (thu muc tam)
        src = os.path.abspath(src)

        duration, sw, sh, sfps = probe(src)
        seg_len = min(args.duration, max(1.0, duration))
        print(f"      Nguon: {sw}x{sh}, {duration:.1f}s, {sfps:.1f}fps")

        script = CutScript(
            source=args.source, duration_sec=round(duration, 2),
            src_resolution=f"{sw}x{sh}", target_resolution=f"{TARGET_W}x{TARGET_H}",
            segment_len_sec=seg_len,
        )

        # 2) chon doan
        if args.start is not None:
            start = hhmmss_to_sec(args.start)
            candidates = [(start, min(start + seg_len, duration), None)]
            print(f"[2/5] Doan thu cong: {start:.1f}s -> {start + seg_len:.1f}s")
        else:
            print("[2/5] Phat hien highlight (motion + audio) ...")
            motion = _sample_motion(src, workdir)
            audio = _sample_audio(src, workdir)
            activity = _grid(duration, motion, audio)
            candidates = pick_segments(activity, seg_len, args.candidates)
            if not candidates:
                candidates = [(0.0, seg_len, 0.0)]
            start = candidates[0][0]
            print(f"      Chon doan hay nhat: {start:.1f}s -> {start + seg_len:.1f}s "
                  f"(score {candidates[0][2]})")

        script.candidates = [
            {"rank": i + 1, "start": round(s, 2), "end": round(e, 2), "score": sc}
            for i, (s, e, sc) in enumerate(candidates)
        ]
        script.chosen = script.candidates[0]

        # thumbnails de xem truoc kich ban
        export_thumbnails(src, candidates, workdir)

        # 3) crop-zoom bam chu the
        print("[3/5] Do chu the & tinh khung crop 240x320 ...")
        fx, fy = detect_focus(src, start, seg_len, sw, sh, args.focus)
        crop = crop_rect(sw, sh, fx, fy)
        script.focus = {"mode": args.focus, "x": round(fx, 3), "y": round(fy, 3)}
        script.crop = {"w": crop[0], "h": crop[1], "x": crop[2], "y": crop[3]}
        print(f"      focus=({fx:.2f},{fy:.2f})  crop={crop[0]}x{crop[1]} @({crop[2]},{crop[3]})")

        # 4) filter (spotlight + enhance)
        spotlight = not args.no_spotlight
        vf = build_vf(crop, args.fps, spotlight, args.spotlight_strength,
                      not args.no_enhance, args.sharpen, args.grain)
        if args.format == "gif":
            warn_odd_fps(args.fps)
        script.ffmpeg_vf = vf
        script.gif = {"format": args.format, "fps": args.fps, "colors": args.colors,
                      "dither": args.dither, "loop": args.loop, "spotlight": spotlight,
                      "spotlight_strength": args.spotlight_strength}
        print(f"[4/5] Filter: {vf}")

        # ghi kich ban cut
        script_path = os.path.splitext(args.out)[0] + ".cutscript.json"
        with open(script_path, "w", encoding="utf-8") as fh:
            json.dump(asdict(script), fh, ensure_ascii=False, indent=2)
        print(f"      Kich ban cut -> {script_path}")
        print(f"      Thumbnail ung vien -> {os.path.join(workdir, 'candidates')}")

        # 5) xuat
        if args.dry_run:
            print("[5/5] --dry-run: bo qua render.")
        else:
            if args.format == "mp4":
                export_mp4(src, start, seg_len, vf, args.out, crf=args.crf,
                           pix_fmt=args.pix_fmt, profile=args.profile)
            else:
                export_gif(src, start, seg_len, vf, args.colors, args.dither,
                           args.loop, workdir, args.out)
            size_kb = os.path.getsize(args.out) / 1024
            print(f"\n[OK] {args.format.upper()}: {args.out}  "
                  f"({TARGET_W}x{TARGET_H}, {size_kb:.0f} KB)")
            if args.format == "gif" and size_kb > 4096:
                print("      [!] File > 4MB — cân nhac giam --fps / --duration / --colors, "
                      "hoac dung --format mp4 (nhe & muot hon).")
    finally:
        if cleanup:
            shutil.rmtree(workdir, ignore_errors=True)
        else:
            print(f"      (File trung gian: {workdir})")


if __name__ == "__main__":
    main()
