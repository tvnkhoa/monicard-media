# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Layout & entry points

Core code lives in the **`monicard/` package** (layered by responsibility — see Architecture). The two root files are **thin shims** kept so the historical commands keep working:

- **`monicard_gif.py`** → `monicard.cli.main` — one-shot auto pipeline (download → auto-highlight → cut → GIF/MP4). Best for a single video where audio/motion detection is good enough. (The shim also re-exports core symbols for `import monicard_gif as core`.)
- **`mc.py`** → `monicard.workflow.main` — the **5-step human-in-the-loop workflow** for multi-shot videos (MVs, trailers) where picking scenes by eye beats auto-detection. Subcommands: `download` (→ `source/`), `contact` (timestamped contact sheets → `review/<group>/`), `analyze` (same sheets **+ prints/writes the epic-scene analysis prompt** → `review/<group>.analyze.md` — this is the *AI-driven step 2*: Claude Code **Reads the sheets with vision** and authors `scenario.json` itself), `preview` (pre-render 240×320 stills + epic score → `review/<group>.preview.png` + `.scores.json`; alias `review`), `render` (reads `scenario.json` → `output/<group>/<name>.<fmt>` + `output/<group>/render_manifest.json`; `--top N` renders only the N highest-scoring scenes from the `preview` scorecard). Between `analyze` and `render`, Claude authors `scenario.json` then **validates the decisions with `preview` before spending render time**.

**AI-driven flow (the intended path).** The five steps map to: (1) `download`; (2) `analyze` hands Claude Code the timestamped frames **plus an embedded rubric prompt** (`monicard/prompts.py::build_analyze_prompt`, the single source of that prompt) — Claude *looks* and picks candidate scenes, each with a **flexible per-scene `duration`** matching the natural length of its epic beat (not a fixed number); (3) Claude writes ~10 candidates into `scenarios/<group>.json`; (4) `preview` scores + montages them; (5) `render --top 5` keeps the highest-scoring five, applies per-scene color enhance, and fits each GIF to the device budget. `analyze` is deliberately thin — the actual "analysis" is Claude's vision on the sheets, not a model in the CLI. `contact` still exists for when you only want sheets without the prompt.

**Scenarios live in `scenarios/`.** All scenario JSON belongs in the `scenarios/` folder — `analyze` writes `scenarios/<group>.json`, `preview --tune` writes `scenarios/<group>.tuned.json` beside it, and `render`/`preview` default to `scenarios/example.json` when no path is given. Only `scenarios/example.json` is tracked (the format template); every other `scenarios/*` is gitignored working data (they reference specific, gitignored source videos). Don't scatter `scenario*.json` at the repo root.

**Output is grouped per source** to avoid mixing clips from different videos. `<group>` = the scenario's optional `"project"` key, else the source filename stem (e.g. `output/mvrW4aKwAXw/scene_1.gif`). `contact` derives the group from the video filename (override with `--group`). `render` and `review` must use the same `--outdir` (default `output/`) so `review` finds what `render` wrote. The one-shot `monicard_gif.py` is **not** grouped — it writes wherever `-o` points (single output, caller's choice).

Both entry points call the **same** `monicard.render.render_segment()` — the rendering core is **not** duplicated. `scenario.json` scenes inherit a `defaults` block and override per-key; both the CLI argparse defaults and the scenario merge draw from the single `RENDER_DEFAULTS` dict in `monicard/config.py`, so they cannot drift.

The intended flow for a complex video is: run `mc.py contact`, **look at the sheets**, draft `scenario.json` (using the epic-scene rubric below), run **`mc.py preview`** → **look at the 240×320 montage + epic scores**, drop/retime weak scenes, then `mc.py render` only the ones that survived. `preview` is the decision gate — it renders no GIF/MP4, just a still per scene, so iterating on scene choice is cheap.

`preview --tune` closes the retime loop automatically: for each scene it scans `±--tune-window` s (default 2.0, step `--tune-step` 0.5) around the chosen `start`, re-scores each candidate window with the *same* crop, and — only if the best beats the current by `≥--tune-min-gain` (default 2.0) — proposes that timestamp (re-detecting focus at the winner so the crop fits). It **also proposes an optimal `duration`** for each scene via `detect/boundary.optimize_cut` (shot-boundary snap + dead-tail trim, measured from the tuned start). Both the improved `start`s **and** `duration`s are written to `<scenario>.tuned.json` (a full copy) for the human to review and copy over `scenario.json`; the console prints a per-scene `moc …; do dai …` summary. The montage tile for a tuned scene uses the suggested frame and is marked with a `*` in its label. This is deliberately **improve-first, not drop**: the epic score is a *relative* heuristic (action MVs cluster in the 60s–70s, rarely hitting 80), so a low score usually means a poorly-chosen timestamp/crop, not a bad moment — do **not** wire an absolute cutoff (e.g. "drop below 80" would delete every scene). Dropping stays a human call on the montage or a relative rule (bottom-N), never a fixed threshold.

**Preview performance.** Scoring/tuning does hundreds of time-seeks, and `CAP_PROP_POS_MSEC` seeks on a 1080p source decode from the nearest keyframe — pathologically slow. `cmd_preview` therefore (a) runs scenes concurrently via a `ThreadPoolExecutor` (`--workers`, default `min(8, cpu)`; cv2 decode and ffmpeg both release the GIL), and (b) builds a small dense-keyframe **proxy** once (`--proxy-w`, default 360px, `-g 8`) and points **both** `detect_focus` and `score_scene` at it. This is sound because `detect_focus` returns *fractional* `(fx,fy)` and the proxy preserves aspect ratio, and `score_scene` takes a *fractional* crop and internally downscales to `EPIC_PROC_W=240` (proxy 360 ≥ 240/160 processing widths, so no upscaling). `crop_rect` still uses the true `sw/sh`, and the montage stills still render from the real source for sharpness. Net effect measured on the 2.5-min test MV: full `--tune` dropped from ~490s → ~22s (~22×), suggestions unchanged. Proxy compression shifts absolute scores down a few points but preserves ranking/decisions; `--proxy-w 0` disables it to score on the source. `score_scene`'s crop MUST stay fractional for this to hold — don't revert it to source-pixel coords.

### Epic spotlight scene criteria (rubric)

When picking scenes for `scenario.json`, favor moments that score well on these — the same five axes `monicard/score.py` grades automatically (weights in `config.EPIC_WEIGHTS`). Scores are heuristic **guidance for ranking**, not truth; the human/Claude eye on the montage is the final judge.

1. **Subject clarity** (`detail`, edge energy) — a crisp, well-defined subject; avoid blurry transition frames.
2. **Action / motion peak** (`motion`, frame-diff) — a dynamic beat (weapon draw, turn, cast), but not chaotic motion-blur.
3. **Dramatic lighting** (`contrast`, luma spread) — strong light/dark, cinematic.
4. **Color vividness** (`color`, Hasler-Süsstrunk) — saturated, striking palette (dramatic reds, neon pinks…).
5. **Composition fit** (`fit`) — the focal point sits inside the 240×320 portrait crop; the subject isn't cut off.

Practical extras the score can't see (human judgment): avoid timestamps on hard cuts/letterbox/text overlays; prefer beats where the music swells (audio peak). `preview` prints a ranked table and flags any scene below `config.EPIC_LOW` as "cân nhắc bỏ" (consider dropping).

## What this is

A single-command tool that turns a YouTube video (or local file) into a GIF optimized for the **MoniCard** electronic badge display: **240 × 320 portrait**, ~256-color GIF, limited on-device memory. All hardware constraints come from `spec/spec.md` (screen 2.8" 240×320, display area 43×57.6 mm, battery 3.7V/450mAh). The target resolution is hardcoded as `TARGET_W=240`, `TARGET_H=320`, `TARGET_AR=0.75` in `monicard/config.py` — treat these as fixed device specs, not tunables.

## Commands

```bash
pip install -r requirements.txt                          # deps: yt-dlp, opencv-python-headless, numpy

python monicard_gif.py "https://youtu.be/XXXX"           # full run -> output/monicard.gif (+ .cutscript.json)
python monicard_gif.py video.mp4 --start 00:31 --duration 4 -o out.gif
python monicard_gif.py "https://youtu.be/XXXX" --dry-run --keep   # cut script + thumbnails, no render, keep intermediates
```

**Requires `ffmpeg` and `ffprobe` on PATH.** `yt-dlp` is invoked as a module (`sys.executable -m yt_dlp`), not the CLI binary.

**Smoke test** (`smoke_test.py`) is the safety net — no pytest needed. It synthesizes a clip with ffmpeg lavfi and drives **both** entry points via subprocess (GIF+MP4 one-shot, plus `contact`/`render`), asserting the outputs exist and are non-empty:

```bash
python smoke_test.py        # -> [PASS] if both pipelines produce files
```

Run it before and after any change to `monicard/`. There is still no linter/build step. To eyeball a specific change, run the pipeline against a local file (avoids network); synthesize a clip when needed:

```bash
ffmpeg -f lavfi -i "testsrc2=size=1280x720:rate=30:duration=10" -f lavfi -i "sine=frequency=440:duration=10" \
  -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest test.mp4
python monicard_gif.py test.mp4 --keep
```

## Architecture

The code is a **package `monicard/` layered by responsibility**. A run is still the same linear 5-stage pipeline; the stages now live in dedicated modules and are orchestrated by `cli.py` (one-shot) / `workflow.py` (5-step), both delegating to `render.render_segment()`.

```
monicard/
  config.py       # device spec (TARGET_*), all constants, RENDER_DEFAULTS, RenderConfig
  ffmpeg.py       # run(), require_tools(), ff() cmd builder, seek_input()
  probe.py        # probe() (defensive), hhmmss_to_sec()
  download.py     # download_youtube(), extract_video_id()
  detect/highlight.py  # Scorer registry (MotionScorer/AudioScorer), compute_activity, pick_segments
  detect/focus.py      # FocusStrategy registry (CenterFocus/EnergyFocus), detect_focus, crop_rect
  detect/boundary.py   # detect_shot_boundaries + optimize_cut (best-cut duration/shot-snap)
  filters.py      # VF_STAGES list -> build_vf(crop, cfg)
  export.py       # Exporter registry (@register "gif"/"mp4"), export_thumbnails, export_still
  render.py       # render_segment() (shared) + snap_gif_fps + fit_gif_to_budget()
  score.py        # score_scene() epic-scene heuristic (detail/motion/contrast/color/fit)
  cli.py          # one-shot argparse + CutScript
  workflow.py     # 5-step subcommands (incl. pre-render preview)
```

Stages pass plain values (paths, seconds, tuples); per-segment knobs travel in a **`RenderConfig`** (`config.py`). The one-shot run accumulates a `CutScript` dataclass serialized to `<out>.cutscript.json`; the workflow writes `render_manifest.json`.

1. **Download** (`download.download_youtube`) — yt-dlp fetches ≤`--res` video (default 1080p), FFmpeg merges to `source/<video_id>.mp4` and **keeps it**; a matching id is reused. It snapshots the dir before downloading and only picks a *newly appeared* file as fallback (won't grab an unrelated old file). The path is `os.path.abspath`-ed before detection, which runs with `cwd=workdir`.
2. **Highlight detection** (`detect/highlight.py`) — pluggable `Scorer`s: `MotionScorer` (FFmpeg `scdet` on a downscaled 5fps stream) + `AudioScorer` (FFmpeg `ebur128` momentary loudness). `compute_activity` grids, normalizes, and fuses each scorer by its weight (0.6·motion + 0.4·audio); `pick_segments` slides a window to rank candidates. Add a signal = add a `Scorer` to `SCORERS`. `--start` bypasses this.
3. **Crop-zoom** (`detect/focus.py`) — `FocusStrategy` registry keyed by mode: `CenterFocus` (`center`) and `EnergyFocus` (`auto`/`face`/`subject`, model-free motion+Sobel). `crop_rect` crops to 240:320. Add a strategy = add a class to `FOCUS_STRATEGIES`. See gotcha below.
4. **Spotlight + enhance** (`filters.py`) — `build_vf` runs `crop`/`cfg` through the ordered `VF_STAGES` list (`fps → crop → scale=lanczos → eq? → unsharp? → vignette? → noise?`), skipping disabled stages. Add an effect = add a stage fn. Vignette angle maps `spotlight_strength`. The `eq` stage is built **per-scene** from `cfg.contrast`/`cfg.saturation`/`cfg.brightness` (defaults `EQ_CONTRAST`/`EQ_SATURATION`/`EQ_BRIGHTNESS` in `config.py`; scene/CLI can override, e.g. a scene needing punchier color sets `"saturation": 1.25`). This is step 5's "enhance color appropriately" — tune color per scene, not globally.
5. **Export** (`export.py`) — an `Exporter` registry: `GifExporter` (palettegen → paletteuse in **one `-lavfi` graph** via `split`, so the clip is decoded + filtered once — no `palette.png`, no double lanczos/eq/vignette) and `Mp4Exporter` (H.264, `-crf`, no audio). Add a format = `@register("...")` a new class. MoniCard plays both; **MP4 is smaller (~3×) and smoother** since it has neither the 256-color nor centisecond-timing limits of GIF. `export_thumbnails` writes one JPEG per candidate.

**Best cut ("không thừa không thiếu").** `detect/boundary.py::optimize_cut` refines a `(start, duration)` so a clip neither straddles a hard cut (không thừa) nor is too short (không thiếu). It runs a **region-limited** `scdet` (never scans the whole video), snaps `start` to a nearby shot boundary, ends at the next hard cut capped by the requested max duration, floors to `CUT_MIN_DUR`, then trims a dead tail. The one-shot `monicard_gif.py` **auto-applies** it (default on; `--min-duration`, `--no-auto-duration`, `--duration` acts as the max). The `mc.py preview --tune` path **proposes** a `duration` (alongside the start suggestion) into `scenario.tuned.json` for review — it calls `optimize_cut(..., snap_start=False)` so the length is measured from the epic-tuned start (the pair stays self-consistent). `optimize_cut` reuses the same `scdet`+relative-metadata pattern as `MotionScorer`; because `preview` scores scenes concurrently, its metadata filename is **uniquified per call** (`boundary_<uuid>.txt`) to avoid the shared-workdir race.

**GIF size fitting.** `render.fit_gif_to_budget` fits a GIF under a KB budget by walking `config.SIZE_LADDER` (reduce `colors`, then switch to ordered **bayer** dither — compresses far better than `sierra2_4a`), stopping at the first step under budget. Driven by `cfg.max_kb`: one-shot `--max-kb` (default `DEVICE_BUDGET_KB` ≈ 6 MB, `0` = off); workflow reads optional `max_kb` from scene/`defaults` (default off). If the ladder is exhausted it advises dropping `--duration`/`--fps` or using MP4. Keep `stats_mode=diff`, `diff_mode=rectangle`, single global palette — already size-optimal.

Format is per-scene in the workflow (`"format": "gif"|"mp4"`) and `--format` in the one-shot CLI. MP4 uses `mp4_fps` (default 30) and bypasses the even-divisor fps rule; GIF uses `fps` (default 12.5) and is **auto-snapped** to a clean divisor of 100 (see the fps constraint below). The output file extension follows the format automatically. `mc.py render --only name1,name2` re-renders just those scenes.

The target MoniCard device **does play High 4:4:4 Predictive (yuv444p)** — confirmed by loading a test clip — so `scenario.json` defaults `pix_fmt` to `yuv444p` for maximum sharpness. `monicard_gif.py`'s CLI still defaults to `yuv420p` for portability to other devices. A `sharpen` knob (unsharp on luma; scene/`--sharpen`, default 0) adds edge crispness — ~1.0 is the sweet spot, ≥1.6 starts to halo.

A `grain` knob (scene/`--grain`, default 0) adds temporal `noise` to mimic GIF dither shimmer — but temporal noise is nearly incompressible, so it bloats MP4 size dramatically (e.g. grain 4 pushed scene_7 from 3.8MB to 5.3MB at crf 9; grain 8 → ~10MB). Use small values and watch the 6MB device budget; it's applied per-scene, not globally.

`export_mp4` encodes with `-preset veryslow` and `-x264-params psy-rd=1.0:0.15:aq-mode=3` (psychovisual detail retention) — at 240×320 encode time is trivial, so quality is maxed. The current `scenario.json` uses **crf 9 + sharpen 1.5** (heaviest scene ≈3.8MB, device budget 6MB); lower crf / higher sharpen if more sharpness is wanted, watching for halos above sharpen ~1.6.

MP4 sharpness knobs (`crf`, `pix_fmt`, `profile`; CLI defaults 18 / yuv420p / high): a GIF can *look* sharper than an MP4 mainly because its dither grain reads as detail, and because MP4's default yuv420p halves chroma resolution plus CRF/compression softens edges. To close the gap: lower `crf` (16–18), keep `profile: high` (baseline disables CABAC/B-frames and looks worse), and optionally `pix_fmt: yuv444p` for full-resolution color edges — but 444 needs a player that supports High 4:4:4 Predictive, which the device may not, so it is not the default. If the device refuses a clip, fall back to `profile: baseline` + `pix_fmt: yuv420p`.

## Non-obvious constraints

- **No face-cascade model.** OpenCV 5.x dropped `cv2.CascadeClassifier` from the Python API. `EnergyFocus` (`monicard/detect/focus.py`) deliberately uses a model-free heuristic — motion (frame differencing) + edge energy (Sobel), summed into column/row profiles, with `_window_center` picking the highest-energy window. Do **not** reintroduce Haar cascades; if you need better subject detection add a new `FocusStrategy` using `cv2.FaceDetectorYN` (requires shipping an ONNX model) — register it in `FOCUS_STRATEGIES`, don't touch `detect_focus`'s callers.
- **FFmpeg detection runs use `cwd=workdir` with relative metadata filenames** (`monicard/detect/highlight.py`, e.g. `metadata=print:file=motion.txt`). This is intentional: absolute Windows paths inside filtergraphs require escaping the drive-letter colon (`C\:/...`). Keep detection output filenames relative and rely on `cwd` — do **not** route these through the `ff()` helper (which is for the export/contact/review calls). This is why the source path is `abspath`-ed before detection.
- **The crop is static per clip** (one focus point for the whole segment), not per-frame tracking — chosen to avoid jitter and favor smoothness. Preserve this unless smooth tracking is explicitly requested.
- Output dir is auto-created (`os.makedirs(out_dir)`); default is `output/`. Each run overwrites `monicard.gif` unless `-o` differs.
- Defaults prioritize quality/smoothness (12.5fps, 256 colors, `sierra2_4a` dither). The script warns if the GIF exceeds ~4MB (device memory).
- **GIF frame delays are quantized to centiseconds (1/100s), so `fps` MUST divide 100 or the GIF judders.** At 18fps a frame is 100/18=5.56cs, which the encoder rounds unevenly (a mix of 5cs and 6cs frames) → visible stutter. Valid values are `config.CLEAN_GIF_FPS` = {25, 20, 12.5, 10, 5}. `render_segment` now **auto-snaps** a GIF's fps to the nearest of these via `config.snap_gif_fps` (ties → higher) and prints the snap; the snapped value is what lands in the filter *and* the manifest/cutscript. So an odd `--fps 18` silently becomes 20 rather than juddering. (`warn_odd_fps` remains as a defensive guard but should never fire post-snap.) This was the usual cause of "not smooth" complaints — the fix is an even-divisor fps, **not** raising the rate.

## Reference

`spec/` holds the device spec: `spec.md` (extracted table) and `image.png` / `image2.png` (manufacturer spec photos). `README.md` has the full user-facing flag reference.
