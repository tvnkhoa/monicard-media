# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Two entry points

- **`monicard_gif.py`** — one-shot auto pipeline (download → auto-highlight → cut → GIF). Best for a single video where audio/motion detection is good enough. Holds all core functions.
- **`mc.py`** — the **5-step human-in-the-loop workflow** for multi-shot videos (MVs, trailers) where picking scenes by eye beats auto-detection. Subcommands: `download` (→ `source/`), `contact` (timestamped contact sheets → `review/` for Claude to view), `render` (reads `scenario.json` → `output/<name>.gif` + `render_manifest.json`), `review` (montage of rendered GIFs → `review/review.png`). Between `contact` and `render`, Claude authors `scenario.json`; after `review`, Claude edits it and re-renders. `mc.py` imports and reuses `monicard_gif.py` (`probe`, `detect_focus`, `crop_rect`, `build_vf`, `export_gif`, `download_youtube`) — it does **not** duplicate the rendering core. `scenario.json` scenes inherit a `defaults` block and override per-key.

The intended flow for a complex video is: run `mc.py contact`, **look at the sheets**, write `scenario.json`, `mc.py render`, `mc.py review`, **look at the montage**, adjust, repeat.

## What this is

A single-command tool that turns a YouTube video (or local file) into a GIF optimized for the **MoniCard** electronic badge display: **240 × 320 portrait**, ~256-color GIF, limited on-device memory. All hardware constraints come from `spec/spec.md` (screen 2.8" 240×320, display area 43×57.6 mm, battery 3.7V/450mAh). The target resolution is hardcoded as `TARGET_W=240`, `TARGET_H=320`, `TARGET_AR=0.75` in `monicard_gif.py` — treat these as fixed device specs, not tunables.

## Commands

```bash
pip install -r requirements.txt                          # deps: yt-dlp, opencv-python-headless, numpy

python monicard_gif.py "https://youtu.be/XXXX"           # full run -> output/monicard.gif (+ .cutscript.json)
python monicard_gif.py video.mp4 --start 00:31 --duration 4 -o out.gif
python monicard_gif.py "https://youtu.be/XXXX" --dry-run --keep   # cut script + thumbnails, no render, keep intermediates
```

**Requires `ffmpeg` and `ffprobe` on PATH.** `yt-dlp` is invoked as a module (`sys.executable -m yt_dlp`), not the CLI binary.

There is **no test suite, linter, or build step**. To verify a change, run the pipeline against a local file (avoids network). Synthesize a test clip when needed:

```bash
ffmpeg -f lavfi -i "testsrc2=size=1280x720:rate=30:duration=10" -f lavfi -i "sine=frequency=440:duration=10" \
  -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest test.mp4
python monicard_gif.py test.mp4 --keep
```

## Architecture

Everything lives in `monicard_gif.py` — one file, a linear 5-stage pipeline driven by `main()`. Stages pass plain values (paths, seconds, tuples); state is accumulated into a `CutScript` dataclass that is serialized to `<out>.cutscript.json` alongside the GIF.

1. **Download** (`download_youtube`) — yt-dlp fetches ≤`--res` video (default 1080p), FFmpeg merges to `source/<video_id>.mp4` and **keeps it**; a matching id is reused instead of re-downloading. `extract_video_id` parses the id from common URL forms. The returned path is `os.path.abspath`-ed in `main` because the detection stages run with `cwd=workdir` (a temp dir) and would not resolve a relative source path.
2. **Highlight detection** — the "spotlight" auto-cut. `_sample_motion` (FFmpeg `scdet` scene scores on a downscaled 5fps stream) + `_sample_audio` (FFmpeg `ebur128` momentary loudness) are fused per-second by `_grid` (0.6·motion + 0.4·audio, each normalized), then `pick_segments` runs a sliding window to rank candidate segments. `--start` bypasses this entirely.
3. **Crop-zoom** (`detect_focus` + `crop_rect`) — finds the subject and crops to the 240:320 aspect. See gotcha below.
4. **Spotlight + enhance** (`build_vf`) — assembles the FFmpeg filter chain: `fps,crop,scale=lanczos,eq,vignette`. Vignette strength maps `--spotlight-strength` to a vignette angle.
5. **Export** — `export_gif` (two-pass `palettegen` → `paletteuse`) or `export_mp4` (H.264, yuv420p, baseline, `-crf`, no audio) depending on format. MoniCard plays both; **MP4 is smaller (~3×) and smoother** since it has neither the 256-color nor the centisecond-timing limits of GIF. `export_thumbnails` writes one JPEG per candidate for preview.

Format is per-scene in `mc.py` (`"format": "gif"|"mp4"`) and `--format` in `monicard_gif.py`. MP4 uses `mp4_fps` (default 30) and bypasses the even-divisor fps rule; GIF uses `fps` (default 12.5) and gets the odd-fps warning. The output file extension follows the format automatically. `mc.py render --only name1,name2` re-renders just those scenes.

The target MoniCard device **does play High 4:4:4 Predictive (yuv444p)** — confirmed by loading a test clip — so `scenario.json` defaults `pix_fmt` to `yuv444p` for maximum sharpness. `monicard_gif.py`'s CLI still defaults to `yuv420p` for portability to other devices. A `sharpen` knob (unsharp on luma; scene/`--sharpen`, default 0) adds edge crispness — ~1.0 is the sweet spot, ≥1.6 starts to halo.

A `grain` knob (scene/`--grain`, default 0) adds temporal `noise` to mimic GIF dither shimmer — but temporal noise is nearly incompressible, so it bloats MP4 size dramatically (e.g. grain 4 pushed scene_7 from 3.8MB to 5.3MB at crf 9; grain 8 → ~10MB). Use small values and watch the 6MB device budget; it's applied per-scene, not globally.

`export_mp4` encodes with `-preset veryslow` and `-x264-params psy-rd=1.0:0.15:aq-mode=3` (psychovisual detail retention) — at 240×320 encode time is trivial, so quality is maxed. The current `scenario.json` uses **crf 9 + sharpen 1.5** (heaviest scene ≈3.8MB, device budget 6MB); lower crf / higher sharpen if more sharpness is wanted, watching for halos above sharpen ~1.6.

MP4 sharpness knobs (`crf`, `pix_fmt`, `profile`; CLI defaults 18 / yuv420p / high): a GIF can *look* sharper than an MP4 mainly because its dither grain reads as detail, and because MP4's default yuv420p halves chroma resolution plus CRF/compression softens edges. To close the gap: lower `crf` (16–18), keep `profile: high` (baseline disables CABAC/B-frames and looks worse), and optionally `pix_fmt: yuv444p` for full-resolution color edges — but 444 needs a player that supports High 4:4:4 Predictive, which the device may not, so it is not the default. If the device refuses a clip, fall back to `profile: baseline` + `pix_fmt: yuv420p`.

## Non-obvious constraints

- **No face-cascade model.** OpenCV 5.x dropped `cv2.CascadeClassifier` from the Python API. `detect_focus` deliberately uses a model-free heuristic — motion (frame differencing) + edge energy (Sobel), summed into column/row profiles, with `_window_center` picking the highest-energy window. Do **not** reintroduce Haar cascades; if you need better subject detection use `cv2.FaceDetectorYN` (requires shipping an ONNX model) or keep the energy heuristic.
- **FFmpeg detection runs use `cwd=workdir` with relative metadata filenames** (e.g. `metadata=print:file=motion.txt`). This is intentional: absolute Windows paths inside filtergraphs require escaping the drive-letter colon (`C\:/...`). Keep detection output filenames relative and rely on `cwd`.
- **The crop is static per clip** (one focus point for the whole segment), not per-frame tracking — chosen to avoid jitter and favor smoothness. Preserve this unless smooth tracking is explicitly requested.
- Output dir is auto-created (`os.makedirs(out_dir)`); default is `output/`. Each run overwrites `monicard.gif` unless `-o` differs.
- Defaults prioritize quality/smoothness (12.5fps, 256 colors, `sierra2_4a` dither). The script warns if the GIF exceeds ~4MB (device memory).
- **GIF frame delays are quantized to centiseconds (1/100s), so `fps` MUST divide 100 or the GIF judders.** At 18fps a frame is 100/18=5.56cs, which the encoder rounds unevenly (a mix of 5cs and 6cs frames) → visible stutter. Only use fps ∈ {25, 20, 12.5, 10, 5} (or other exact divisors of 100). `build_vf` (and `mc.py` render) emit a warning when `100/fps` isn't near-integer. This is the usual cause of "not smooth" complaints — the fix is an even-divisor fps, **not** raising the rate.

## Reference

`spec/` holds the device spec: `spec.md` (extracted table) and `image.png` / `image2.png` (manufacturer spec photos). `README.md` has the full user-facing flag reference.
