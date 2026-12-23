# AGVoice Remote v2 — Makera Z1 PCB Milling & Assembly Guide

Dirancang khusus untuk **Makera Z1 + Makera PCB Fabrication Pack** (`100 × 150 mm` single-sided copper-clad blank, 1.6 mm).

---

## 1. Spesifikasi PCB v2

| Parameter | Nilai | Catatan |
|---|---|---|
| **Ukuran Board** | **`38.0 × 114.0 mm`** (R3.2) | **Muat 2 PCB** dalam 1 lembar blank `100 × 150 mm`! |
| **Layer** | **1-Layer Top Copper (`F.Cu`)** | Nol balik papan, nol rivet via, **0 lubang bor di atas baterai LiPo `PH 603048`!** |
| **Trace Width** | `0.60–0.70 mm` (signal) · `0.80–1.25 mm` (power/GND) | Tebal & kuat, anti ngelupas saat milling/solder |
| **Clearance** | `≥ 0.38 mm` *(DRC verified: 0 error)* | Bersih untuk V-bit `30° 0.2 mm` |
| **Lubang Bor** | `1.0 mm` (pin header modul) · `2.2 mm` (5× M2) | Pakai mata bor `1.0 mm` & `0.8 mm` corn mill dari kit Makera |
| **Kompatibilitas Firmware** | **100% sama dengan Firmware v1.1** | Pinout identik (`MIC: 4,5,6`, `DAC: 7,8,9`, `BTN: 10,11,12`, `BATT: 1`) |

---

## 2. File Siap Import ke Makera CAM

Semua file ada di [`pcb/gerbers/`](./gerbers/):

1. **`agvoice_carrier-F_Cu.gbr`** — Jalur tembaga atas (isolation routing)
2. **`agvoice_carrier-Edge_Cuts.gbr`** — Outline pemotongan board (`38 × 114 mm`, sudut bulat `R3.2`)
3. **`agvoice_carrier-PTH.drl`** — File bor Excellon (`1.0 mm` & `2.2 mm`)
4. **`agvoice_carrier-F_Mask.gbr`** *(opsional)* — Bukaan pad untuk **UV Solder Mask** dari kit Makera!
5. **Visual Check**: [`preview_carrier_pcb.png`](./preview_carrier_pcb.png) · **Source KiCad**: [`agvoice_carrier.kicad_pcb`](./agvoice_carrier.kicad_pcb)

---

## 3. Setting Rekomendasi di Makera CAM (Makera Z1)

1. **Clamping & Auto-Leveling**:
   - Tempel papan single-sided `100 × 150 mm` dengan sisi tembaga **menghadap ATAS (`F.Cu`)** pakai double-tape tipis rata + clamp sudut.
   - **Wajib aktifkan Auto-Leveling Z-Probe** (grid ~`5×7` titik di area `40 × 116 mm`) supaya kedalaman isolasi rata di seluruh board.
2. **Toolpath 1 — Isolation Routing (`agvoice_carrier-F_Cu.gbr`)**:
   - **Tool**: `1/8" 30° 0.2 mm V-bit` *(dari Makera PCB Pack)*
   - **Cut Depth**: `0.08 – 0.10 mm` (cukup tembus lapisan tembaga `35 µm` tanpa terlalu dalam)
   - **Passes**: `2` passes (`0.15 mm` overlap) untuk isolasi lega bebas bridge timah
   - **Spindle**: `12,000 – 13,000 RPM` · **Feedrate**: `200 – 250 mm/min`
3. **Toolpath 2 — Drilling (`agvoice_carrier-PTH.drl`)**:
   - **Tool**: `1.0 mm` PCB drill bit (untuk lubang pin modul) + helical bore dengan `0.8 mm` corn endmill untuk 5 lubang M2 `2.2 mm`
   - **Cut Depth**: `1.9 mm` (tembus PCB `1.6 mm` + `0.3 mm` spoilboard)
4. **Toolpath 3 — Board Cutout (`agvoice_carrier-Edge_Cuts.gbr`)**:
   - **Tool**: `0.8 mm` atau `1.0 mm` PCB corn endmill
   - **Cut Depth**: `1.9 mm` (2–3 stepdown @ `0.7 mm`), aktifkan **tabs** (2–4 tab kecil) biar board nggak geser saat putus
5. *(Opsional)* **UV Solder Mask (`agvoice_carrier-F_Mask.gbr`)**:
   - Oles tipis UV solder mask pakai roller Makera → cure dengan UV lamp → kikis pad tembaga pakai **Spring-Loaded Solder Mask Removal Tool** di Makera CAM!

---

## 4. Urutan Solder (Rakit ~10 Menit!)

1. **Solder jumper `J1` (`5V`) & `J2` (`BATT_ADC`) duluan** pakai kabel tipis pipih / resistor `0Ω 1206` *(karena ujung kanannya berada di bawah ESP32-S3 Super Mini)*.
2. **Solder komponen SMD**:
   - `D1`: Dioda Schottky **`SS14` (`SMA`)** — garis katoda (`K`) menghadap **BAWAH**!
   - `C1`: Kapasitor `10uF` (1206 / radial tidur)
   - `R1`, `R2` *(opsional untuk sensor baterai akurat)*: 2× resistor `10K` (1206 atau axial ditekuk SMD-style)
3. **Solder 3 jumper pendek sisanya**: `J3` (`3V3`), `J4` (`OUT+`), `J5` (`DAC_BCK`).
4. **Solder 3× Tactile Push Button (`6×6×5mm`)**: tekuk sedikit ke-4 kakinya keluar lalu solder **rata di sisi atas (SMD-style)** — zero pin di belakang baterai!
5. **Solder Modul**:
   - `SW_PWR` (`SS12D00`), `U1` (`ESP32-S3 Super Mini` — USB-C menghadap KANAN `+X`), `U2` (`GY-PCM5102` — jack 3.5mm menghadap KIRI `-X`; **jalur `SCK → GND` & `XSMT ↔ A3V3` udah nyatu di PCB!**), `U3` (`TP4056` — USB-C menghadap BAWAH `-Y`).
6. **Baterai & Mic**:
   - Solder kabel merah/hitam `PH 603048` langsung ke pad besar `BAT+` & `BAT-` (baterai ditempel di **punggung PCB** yang 100% polos/rata!).
   - Solder 5 kabel pendek (~2 cm) dari `J_MIC` (`GND, SD, WS, SCK, 3V3`) ke `INMP441` di tutup `TopShell_v2` *(jangan lupa jumper `L/R → GND` di board INMP441)*.
7. **Pasang ke Slim Case v2** ([`cad_v2/`](../cad_v2/)) dan kencangkan **5× baut M2 × 10 mm**!
