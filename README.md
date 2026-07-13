# monicard-media

Tạo **GIF / MP4** tối ưu cho màn hình **MoniCard** (2.8", **240 × 320**, khung dọc) từ video YouTube — chỉ **một lệnh**.

Pipeline: **tải video → tự phát hiện khoảnh khắc hay → cắt → crop-zoom bám chủ thể → hiệu ứng đèn spotlight → xuất GIF tối ưu**.

## Yêu cầu

- **FFmpeg + FFprobe** trong PATH (đã có sẵn trên máy).
- **Python 3.9+** và các gói:

```bash
pip install -r requirements.txt
```

## Dùng nhanh

```bash
# Tự động: tải, chọn đoạn hay nhất, crop dọc, spotlight, xuất GIF
python monicard_gif.py "https://youtu.be/XXXXXXXX" -o idol.gif

# Chỉ định đoạn thủ công (bỏ auto-highlight)
python monicard_gif.py "https://youtu.be/XXXXXXXX" --start 00:31 --duration 4 -o clip.gif

# Dùng file video có sẵn
python monicard_gif.py video.mp4 -o out.gif

# Chỉ xuất "kịch bản cut" + ảnh xem trước, KHÔNG render GIF
python monicard_gif.py "https://youtu.be/XXXX" --dry-run --keep
```

## Các tham số chính

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `source` | — | URL YouTube hoặc file video local |
| `-o, --out` | `output/monicard.gif` | File đầu ra (thư mục `output/` tự tạo; đuôi tự đổi theo `--format`) |
| `--format` | `gif` | `gif` hoặc `mp4`. **MP4** mượt hơn, nhẹ hơn (~3×), full màu, không lỗi giật của GIF |
| `--crf` | `18` | Chất lượng MP4 (thấp = nét hơn; 16–18 tốt) |
| `--pix-fmt` | `yuv420p` | `yuv444p` bỏ chroma subsampling → cạnh màu nét nhất (cần thiết bị hỗ trợ high444) |
| `--profile` | `high` | H.264 profile: `high`/`main` nét hơn `baseline`; đổi `baseline` nếu thiết bị kén |
| `--sharpen` | `0.0` | Làm sắc cạnh (unsharp), 0.8–1.5 là hợp lý; 0 = tắt |
| `--grain` | `0.0` | Hạt nhiễu mô phỏng dither GIF (vd 4). **Làm file MP4 to hơn nhiều** (nhiễu khó nén) |
| `--start` | — | Mốc bắt đầu (vd `00:31`); đặt vào là bỏ auto-highlight |
| `--duration` | `4.0` | Độ dài đoạn cắt **tối đa** (giây); best-cut có thể chọn ngắn hơn |
| `--min-duration` | `2.0` | Độ dài tối thiểu khi best-cut tự chọn (giây) |
| `--auto-duration` / `--no-auto-duration` | on | Tự tối ưu độ dài: snap ranh giới cảnh + cắt đoạn chết ("không thừa không thiếu") |
| `--candidates` | `5` | Số đoạn ứng viên ghi trong kịch bản cut |
| `--focus` | `auto` | `auto` (bám chủ thể theo năng lượng chuyển động/biên), `center`, `face` |
| `--no-spotlight` | off | Tắt hiệu ứng vignette spotlight |
| `--spotlight-strength` | `0.6` | Độ mạnh vignette (0..1) |
| `--no-enhance` | off | Tắt tăng tương phản/độ bão hòa màu |
| `--fps` | `12.5` gif / `30` mp4 | FPS. Với GIF sẽ **tự snap về ước số của 100 (25/20/12.5/10/5)** — vd `18` → `20` để không giật. MP4 không bị ràng buộc này. |
| `--colors` | `256` | Số màu (≤256) |
| `--dither` | `sierra2_4a` | Kiểu dither |
| `--max-kb` | `6144` | Ngân sách GIF (KB): tự giảm màu/đổi bayer để xuống dưới ngưỡng; `0` = tắt |
| `--loop` | `0` | Số lần lặp (0 = vô hạn) |
| `--res` | `1080` | Độ phân giải tối đa khi tải (nguồn nét hơn → downscale sạch hơn) |
| `--source-dir` | `source` | Thư mục lưu video tải về (giữ lại, tự dùng lại lần sau) |
| `--keep` | off | Giữ file trung gian (video, thumbnail) |
| `--dry-run` | off | Chỉ tạo kịch bản cut, không render GIF |

## Đầu ra

Mặc định mọi thứ nằm trong thư mục **`output/`** (tự tạo nếu chưa có):

- `output/monicard.gif` — GIF **240×320** đã tối ưu, sẵn sàng nạp lên MoniCard.
- `output/monicard.cutscript.json` — "kịch bản cut": danh sách đoạn ứng viên (kèm điểm), đoạn được chọn, thông số focus/crop/GIF và chuỗi filter FFmpeg.
- `candidates/` (khi `--keep`) — ảnh đại diện mỗi đoạn ứng viên để xem trước.

Muốn nơi khác thì đặt `-o`, ví dụ `-o gifs/idol.gif` (thư mục con cũng tự tạo).

Video tải từ YouTube được **giữ lại** trong `source/<video_id>.mp4`. Lần sau chạy cùng URL sẽ **dùng lại file này**, không tải lại (đổi bằng `--source-dir`).

## Ghi chú tối ưu cho MoniCard

- Màn hình 240×320 nên GIF được crop **dọc**; crop-zoom giúp chủ thể to & rõ thay vì bóp méo toàn khung.
- Bộ nhớ thiết bị hạn chế: nếu file > ~4MB, script sẽ cảnh báo — giảm `--duration`, `--fps` hoặc `--colors`.
- **MoniCard chơi được cả GIF lẫn MP4** — đã xác nhận thiết bị play được cả High 4:4:4 Predictive (yuv444p). **MP4 nhẹ hơn (~3×) và mượt hơn** GIF (không giới hạn 256 màu, không lỗi timing centisecond). Nếu thiết bị kén 1 clip thì fallback `profile: baseline` + `pix_fmt: yuv420p`. Ngân sách bộ nhớ ~6MB/clip.
- **Độ mượt = fps cao** (nhưng phải chia hết 100: 25/20/12.5/10). Đánh đổi: fps cao = file to. 20fps/9s ≈ 4.4–6.5MB; nếu thiết bị không nạp nổi thì hạ `fps` xuống 12.5 (~4MB).
- **Dung lượng GIF do số khung × chi tiết chuyển động quyết định**, không phải số màu — giảm màu gần như vô ích; muốn nhẹ hãy giảm `fps` hoặc `duration`. `bayer` nén tốt hơn `sierra2_4a` và ít shimmer hơn.

## Workflow 5 bước (`mc.py`) — chọn cảnh thủ công, chất lượng cao hơn auto

Với video nhiều cảnh (MV, trailer), chọn đoạn bằng mắt cho kết quả tốt hơn hẳn auto-detect. Dùng `mc.py`:

```bash
# B1 — tải video
python mc.py download "https://youtu.be/XXXX"

# B2 — AI tự phân tích: xuất contact sheet + IN prompt rubric để Claude Code NHÌN & chọn cảnh
python mc.py analyze source/XXXX.mp4                       # -> review/XXXX/contact_*.png + review/XXXX.analyze.md
#   Claude Code Read các sheet bằng thị giác, làm theo prompt, tự ghi scenarios/XXXX.json
#   (chỉ muốn sheet, không kèm prompt: dùng `mc.py contact ...` như cũ)
python mc.py contact source/XXXX.mp4 --start 90 --end 110 --interval 0.5   # soi kỹ 1 vùng

# B3 — Claude ghi scenarios/XXXX.json (~10 ứng viên, độ dài LINH HOẠT theo nhịp mỗi cảnh)
#   (mọi scenario nằm trong scenarios/; chỉ scenarios/example.json được track làm mẫu)

# B4 — PREVIEW + chấm điểm epic TRƯỚC khi render (không tạo GIF/MP4)
python mc.py preview scenarios/XXXX.json                   # -> review/<group>.preview.png + .scores.json
#   nhìn montage 240x320 + bảng điểm epic, bỏ/đổi mốc các scene yếu rồi mới render
#   (alias: `mc.py review` chạy đúng lệnh preview này)
python mc.py preview scenarios/XXXX.json --tune            # + tự quét quanh mỗi scene, đề xuất mốc epic hơn
#   -> ghi scenarios/XXXX.tuned.json (mốc đã tinh chỉnh) để xem lại & copy đè lên bản gốc

# B5 — lấy top 5 theo điểm epic -> enhance màu -> GIF
python mc.py render --top 5 scenarios/XXXX.json            # chỉ render 5 scene điểm cao nhất (đọc scorecard preview)
python mc.py render scenarios/XXXX.json                    # hoặc render tất cả các đoạn đã chốt
python mc.py render scenarios/XXXX.json --dry-run          # chỉ in kế hoạch + focus, không render
python mc.py render scenarios/XXXX.json --only scene_7     # render lại chỉ 1 (hoặc vài) scene
```

**Enhance màu per-scene:** mỗi scene (hoặc `defaults`) có thể chỉnh `contrast`/`saturation`/`brightness` riêng khi `enhance: true` (mặc định 1.04 / 1.12 / 0.01) — ví dụ một cảnh cần màu rực đặt `"saturation": 1.25`.

**Tiêu chuẩn chọn "epic spotlight scene"** — `preview` chấm tự động 5 tiêu chí (điểm 0..100, chỉ để **xếp hạng** tham khảo; mắt người/Claude nhìn montage mới là quyết định cuối):

1. **Chủ thể sắc nét** (`detail`) — rõ ràng, tránh frame mờ lúc chuyển cảnh.
2. **Khoảnh khắc động** (`motion`) — rút kiếm, tung chiêu, quay mặt… nhưng đừng nhòe loạn.
3. **Ánh sáng kịch tính** (`contrast`) — tương phản sáng-tối mạnh, điện ảnh.
4. **Màu ấn tượng** (`color`) — rực, bảng màu nổi bật (đỏ kịch tính, hồng neon…).
5. **Khớp khung dọc** (`fit`) — điểm nhấn nằm gọn trong crop 240×320, không cắt cụt chủ thể.

Ngoài ra (mắt tự xét): tránh mốc trùng cắt cảnh/letterbox/chữ; ưu tiên đoạn nhạc lên cao trào. `preview` gắn cờ scene điểm thấp là "cân nhắc bỏ".

**Điểm dùng để xếp hạng, không phải chuẩn đậu/rớt tuyệt đối** — thang này heuristic tương đối (MV hành động thường rơi vào 60–75), nên đừng đặt mốc cứng kiểu "dưới 80 là bỏ". Khi một scene điểm thấp, phản xạ đúng là **cải thiện trước** (thường do chọn sai mốc/crop), không phải bỏ ngay: chạy `preview --tune` để quét ±`--tune-window` giây (mặc định 2s, bước `--tune-step` 0.5s) quanh mỗi scene, chấm điểm từng cửa sổ và đề xuất mốc điểm cao nhất (chỉ khi tăng ≥ `--tune-min-gain`, mặc định 2 điểm). Kết quả ghi ra `scenario.tuned.json` để xem lại rồi copy đè — mốc được đề xuất còn được **dò lại focus** nên crop khớp hơn. Việc bỏ hẳn scene nên là quyết định của mắt người trên montage, hoặc theo mức tương đối (nhóm yếu nhất), chứ không phải ngưỡng tuyệt đối.

**Tốc độ preview/tune** — chấm điểm phải seek video rất nhiều lần; hai cơ chế tăng tốc:
- `--workers N` (mặc định `min(8, số CPU)`): chấm nhiều scene **song song** (cv2 decode + ffmpeg đều nhả GIL).
- Proxy thu nhỏ: trước khi chấm, tự tạo một bản `--proxy-w` px (mặc định 360) nhiều keyframe → seek gần như miễn phí; `score_scene` vốn đã hạ về 240px nên điểm gần như y hệt. Đặt `--proxy-w 0` để tắt (chấm thẳng trên source). Riêng dò focus và ảnh montage vẫn dùng source gốc để giữ độ nét.

> **Output gom theo source** để tránh lẫn lộn giữa các video: `<group>` = field `"project"` trong scenario (nếu có), nếu không thì lấy theo tên file source. VD `output/mvrW4aKwAXw/scene_1.gif`. `contact` lấy group theo tên video (đổi bằng `--group`). One-shot `monicard_gif.py` không gom — ghi thẳng vào `-o`.

**`scenario.json`** — mỗi scene kế thừa `defaults`, có thể override từng khoá (`start`, `duration`, `focus`, `fps`, `colors`, `spotlight_strength`, `note`...):

```json
{
  "source": "source/XXXX.mp4",
  "project": "genshin-mv",
  "defaults": { "format": "gif", "duration": 9.0, "fps": 20,
                "colors": 160, "dither": "bayer:bayer_scale=2", "sharpen": 1.4,
                "focus": "auto", "spotlight_strength": 0.6 },
  "scenes": [
    { "name": "scene_1", "start": 4.0, "note": "..." },
    { "name": "scene_2", "start": 99.0, "focus": "center", "note": "rút kiếm" }
  ]
}
```

`monicard_gif.py` (lệnh 1-shot auto) vẫn dùng được cho video đơn giản; `mc.py` là quy trình có kiểm soát cho video phức tạp.

## Cách hoạt động (tóm tắt)

1. **Download** — `yt-dlp` tải video (≤1080p mặc định), merge bằng FFmpeg, lưu vào `source/<id>.mp4` (dùng lại nếu đã có).
2. **Highlight** — lấy điểm chuyển động (`scdet`) + độ lớn âm thanh (`ebur128`), gộp theo giây, cửa sổ trượt chọn đoạn năng lượng cao nhất.
3. **Crop-zoom** — OpenCV lấy mẫu khung, tính năng lượng chuyển động + biên (Sobel) để tìm tâm chủ thể, crop đúng tỉ lệ 240:320.
4. **Spotlight** — FFmpeg `vignette` làm tối viền, làm nổi trung tâm; `eq` tăng nhẹ tương phản/màu.
5. **Export** — `palettegen`/`paletteuse` hai lượt cho GIF chất lượng cao.

## Cấu trúc & phát triển

Code chính nằm trong package **`monicard/`** (chia theo tầng: `config`, `ffmpeg`, `probe`, `download`, `detect/`, `filters`, `export`, `render`, `score`, `cli`, `workflow`). Hai file gốc `monicard_gif.py` và `mc.py` chỉ là **shim** để giữ lệnh cũ chạy y như trước — mọi lệnh trong README này không đổi.

Mở rộng dễ: thêm định dạng xuất = thêm 1 class `@register("...")` trong `export.py`; thêm chiến lược focus = thêm class vào `FOCUS_STRATEGIES` (`detect/focus.py`); thêm tín hiệu chọn đoạn = thêm `Scorer` vào `SCORERS` (`detect/highlight.py`).

**Test khói** (không cần pytest) — tạo clip synth rồi chạy cả 2 pipeline, kiểm tra ra file:

```bash
python smoke_test.py        # -> [PASS]
```

> Ghi chú: contact sheet giờ in **timestamp thật** (`%{pts}`) trên mỗi ô — trước đây một lỗi sanitize làm nó hiện chuỗi tĩnh; đã sửa.
