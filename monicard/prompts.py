#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
prompts.py — Prompt "AI tu phan tich" cho buoc 2 cua workflow.

`mc.py analyze` dung contact sheet (frame + timestamp) roi IN prompt nay ra (va
ghi review/<group>.analyze.md). Claude Code doc cac sheet bang thi giac, lam theo
rubric duoi day, roi tu ghi scenario.json. Day la NGUON DUY NHAT cua prompt phan
tich — sua rubric o day, moi noi deu doi theo.
"""
from .config import TARGET_H, TARGET_W

# Rubric epic (khop score.py / CLAUDE.md). Giu ngan gon, dung de nhac AI khi nhin.
EPIC_RUBRIC = """\
Tieu chi cham 1 khoanh khac "epic / hap dan" (uu tien cao xuong thap):
  1. Subject clarity  — chu the sac net, ro rang; TRANH frame chuyen canh bi nhoe.
  2. Action / motion   — nhip dong (rut vu khi, xoay nguoi, tung chieu, no phep);
                          nhung KHONG phai motion-blur hon loan.
  3. Dramatic lighting — sang/toi manh, dien anh.
  4. Color vividness   — mau ruc, an tuong (do kich tinh, hong neon, xanh ma thuat...).
  5. Composition fit    — diem nhan nam gon trong khung doc {tw}x{th}; chu the khong bi cat.
Loai bo (mat nguoi phan xet, may khong thay): frame dinh hard-cut / letterbox /
chu overlay to; uu tien nhip nhac cao trao (audio swell)."""


def build_analyze_prompt(group, source, sheets, scenario_path, target_count=10):
    """Prompt day du cho buoc 2: nhin sheet -> viet scenario.json.

    sheets: list (path, t_start, t_end) tu cac contact sheet da dung.
    """
    sheet_lines = "\n".join(
        f"  - {p}  ({cs:.0f}s -> {ce:.0f}s)" for p, cs, ce in sheets)
    return f"""\
============================ AI PHAN TICH VIDEO (buoc 2) ============================
Muc tieu: tu cac contact sheet ben duoi (moi o la 1 frame co dong dau TIMESTAMP thuc
theo giay), chon ra ~{target_count} PHAN CANH ung vien — moi phan canh chua it nhat 1
khoanh khac THAT epic hoac hap dan — de sau do buoc 4 cham diem va buoc 5 lay top 5.

Video nguon : {source}
Nhom (group): {group}
Contact sheet (DUNG tool Read tren tung file de NHIN):
{sheet_lines}

{EPIC_RUBRIC.format(tw=TARGET_W, th=TARGET_H)}

DO DAI LINH HOAT (quan trong — "khong thua khong thieu"):
  - Moi phan canh dai DUNG bang nhip epic tu nhien cua no, KHONG phai mot con so co dinh.
  - Thuong 2-9s. Nhip nhanh (rut kiem, 1 cu chem) -> ngan (~2-3s). Nhip trai (xoay may,
    combat lien tuc, ha canh) -> dai hon (~5-9s) de xem "da", chap nhan xuyen vai shot
    neu chung lien mach.
  - `start` lay theo timestamp doc tren sheet; `duration` chon theo do dai nhip do.

CHON DIEM: uu tien da dang (dung dua het tu cung 1 doan 10s), moi phan canh 1 chu the/
khoanh khac ro rang. Cho DU ung vien (~{target_count} > 5) de buoc 5 con cua de lay top 5.

GHI RA {scenario_path} theo dung schema nay:
{{
  "source": "{source}",
  "project": "{group}",
  "defaults": {{
    "format": "gif", "fps": 20, "colors": 160, "dither": "bayer:bayer_scale=2",
    "loop": 0, "sharpen": 1.4, "focus": "auto",
    "spotlight": true, "spotlight_strength": 0.6,
    "enhance": true, "contrast": 1.04, "saturation": 1.12, "brightness": 0.01,
    "max_kb": 6144
  }},
  "scenes": [
    {{ "name": "scene_1_<mo_ta>", "start": <giay>, "duration": <giay>,
       "focus": "auto|center", "note": "<vi sao epic>" }}
    // ... ~{target_count} scene
  ]
}}
Ghi chu: `focus:"center"` khi chu the o giua & khong muon crop tu dong lech; con lai "auto".
Co the chinh saturation/contrast per-scene neu 1 canh can mau ruc/tuong phan rieng.

SAU KHI GHI XONG, chay:
  python mc.py preview {scenario_path}     # buoc 4: cham diem epic + montage de review
  python mc.py render --top 5 {scenario_path}   # buoc 5: lay top 5 -> enhance -> GIF
====================================================================================="""
