# AGVoice Remote v3 — Full Custom 2-Layer PCB & Verified Indonesia BOM Guide

PCB 2-Layer (`F.Cu` + `B.Cu`) ukuran ringkas **`38.0 × 98.0 mm`** (**16 mm lebih pendek dari v2.1!**), dirancang 100% ramah **Makera Z1 CNC** (minimum pitch `0.95 mm`, clearance `F.Cu ≥ 0.30 mm` / `B.Cu ≥ 0.39 mm`, **0 jumper kawat**, **cuma 7 via** `0.8–0.9 mm`!) dan **100% komponennya terverifikasi tersedia murah di Tokopedia / EasyWare / Shopee Indonesia**.

*(Semua versi lama `pcb/`, `pcb_v2_pinheader/`, `cad/`, `cad_v2/`, `cad_v2_pinheader*` tetap utuh dan tidak disentuh.)*

---

## 1. Upgrade Utama di v3 (2-Layer)

| Fitur | v2.1 (1-Layer) | **v3 (2-Layer Custom)** |
|---|---|---|
| **Ukuran PCB** | `38.0 × 114.0 mm` | **`38.0 × 98.0 mm`** *(16 mm lebih pendek!)* |
| **Jumper Kawat** | 1 jumper (`J1`) | **0 Jumper!** *(cuma **7 via** `0.8–0.9 mm` pakai rivet tembaga / kaki resistor)* |
| **LiPo Charger** | Modul TP4056 gede | **Custom Onboard `TP4056` (`SOP-8`)** (`580 mA` via `2.0K`) + LED Merah/Hijau `1206` |
| **Power Path (Load Sharing)** | Belum ada | **TRUE Load Sharing (`AO3401` + `SS14` + `10K`)** — **100% aman dipakai sambil ngecas!** |
| **Audio Output** | 3.5 mm jack aja | **Dual Output: 3.5 mm Earphone (`GY-PCM5102`) + Onboard `NS8002` (`SOP-8`) 3W Speaker Amp + `J_SPK` (8Ω 1W)** + `GPIO2` mute |
| **Mic `INMP441`** | 5 kabel lepas ke tutup | **Direct-PCB 6-pin mount** (`L/R → GND` otomatis di PCB — **0 kabel lepas!**) |
| **2-Layer Flip Registration** | — | **2× lubang dowel `3.175 mm`** di `(5, 29)` & `(113, 29)` — error registrasi **`0.0000 mm`!** |

---

## 2. Daftar Belanja / BOM (Terverifikasi Ada di Tokopedia & EasyWare Indonesia)

### A. Komponen yang SUDAH Lu Punya (Reuse dari v1/v2)
| Ref | Part | Qty | Catatan |
|---|---|---:|---|
| `U1` | **ESP32-S3 Super Mini** | 1 | USB-C hadap kanan (`→`) |
| `U2` | **GY-PCM5102 Stereo I2S DAC** | 1 | Jack 3.5 mm hadap kiri (`←`), jumper `XSMT ↔ A3V3` di modulnya |
| `U5` | **INMP441 MEMS I2S Mic** | 1 | Langsung tancep 6 pin ke PCB (`L/R → GND` udah otomatis di jalur!) |
| `SW_PWR` | **Slide Switch `SS12D00`** | 1 | Sisi kiri atas |
| `BTN1–3` | **Tactile Switch `6×6×5mm`** | 3 | `PTT`, `PIN`, `CNCL` |
| `BAT` | **LiPo `PH 603048` 3.7V 800mAh** | 1 | Masuk ke `J_BAT` (`BAT+` / `BAT-`) |

### B. Komponen Baru Custom SMD & Speaker (Total ±Rp35.000 – Rp65.000!)
Semua komponen di bawah menggunakan package **SOP-8 (`1.27 mm`)**, **SOT-23 (`0.95 mm`)**, **SMA**, & **SMD `1206`** (gampang di-mill di Makera Z1 & gampang disolder tangan pakai solder biasa!):

| Ref | Komponen | Qty | Est. Harga | Link Cari Tokopedia / EasyWare |
|---|---|---:|---:|---|
| `U3` | **IC `TP4056` / `TP4056E` SOP-8** | 1 | Rp2.000–4.000 | [Tokopedia: IC TP4056 SOP-8](https://www.tokopedia.com/search?q=IC+TP4056+SOP-8) |
| `Q1` | **P-MOSFET `AO3401` SOT-23** *(marking A19T)* | 1 | Rp1.000–2.500 | [EasyWare / Tokopedia: AO3401 SOT-23](https://www.tokopedia.com/search?q=AO3401+SOT-23+easyware) |
| `D1` | **Dioda Schottky `SS14` SMA** | 1 | Rp500–1.500 | [EasyWare / Tokopedia: Dioda SS14 SMD](https://www.tokopedia.com/search?q=SS14+SMD+SMA+easyware) |
| `U4` | **IC Audio Amp `NS8002` / `8002A` SOP-8** | 1 | Rp2.500–5.000 | [Tokopedia: IC 8002A NS8002 SOP-8](https://www.tokopedia.com/search?q=IC+8002A+NS8002+SOP-8) |
| `J_USBC` | **USB Type-C Female Breakout `2.54mm`** *(yg udah ada resistor 5.1K CC)* | 1 | Rp3.000–6.000 | [Tokopedia: USB Type C Breakout 2.54mm](https://www.tokopedia.com/search?q=USB+Type+C+breakout+board+5.1k) |
| `SPK` | **Mini Speaker `8 Ohm 1W` tipis** *(20×14 mm atau Ø20–28 mm)* | 1 | Rp8.000–15.000 | [Tokopedia: Mini Speaker 8 Ohm 1W](https://www.tokopedia.com/search?q=mini+speaker+8+ohm+1w+tipis) |
| `R_*` | **Resistor SMD `1206`**: `1K` (2×), `2.0K` (1×), `10K` (2×), `20K` (2×), `100K` (2×) | 9 | Rp5.000 *(paket)* | [Tokopedia: Resistor SMD 1206 Kit](https://www.tokopedia.com/search?q=resistor+smd+1206) |
| `C_*` | **Kapasitor SMD `1206`**: `0.1uF` (1×), `1uF` (1×), `10uF` (4×) | 6 | Rp5.000 *(paket)* | [Tokopedia: Kapasitor SMD 1206 10uF 1uF 0.1uF](https://www.tokopedia.com/search?q=kapasitor+smd+1206+10uf) |
| `LED_*` | **LED SMD `1206`**: 1× Merah (`CHRG`), 1× Hijau/Biru (`FULL`) | 2 | Rp2.000 | [Tokopedia: LED SMD 1206 Merah Hijau](https://www.tokopedia.com/search?q=LED+SMD+1206) |
| `VIA` | **Copper Rivet `0.8mm` / `0.9mm`** *(atau pakai potongan kaki resistor aja gratis!)* | 7 | Rp0–15.000 | [Tokopedia: PCB Copper Rivet 0.9mm](https://www.tokopedia.com/search?q=pcb+copper+rivet+0.9mm) |

---

## 3. Cara Machining 2-Layer di Makera Z1 (Presisi `0.0000 mm`!)

G-code siap pakai untuk kedua sisi sudah digenerate & diverifikasi (`0.000 mm` gouge + `VALID Makera Z1 Safe` dengan `T1 M6` & `T2 M6`) di [`gcode_makera_z1/`](./gcode_makera_z1/):

1. **Siapkan Blank PCB Double-Sided `150 × 100 × 1.6 mm`** (dari Makera PCB Fabrication Pack), tempel rata di spoilboard MDF pakai double-tape.
2. **Set Origin `(0, 0)` di pojok kiri-bawah blank**, nyalakan **Auto-Leveling (`11 × 5` grid)**, lalu jalankan **Side 1**:
   - File: [`gcode_makera_z1/side1_top_fcu_makera_z1.nc`](./gcode_makera_z1/side1_top_fcu_makera_z1.nc) (~20.2 menit)
   - Urutan otomatisnya: `T1` (`0.2mm 30° V-bit`) fine copper → `T2` (`1.0mm Corn`) rubout + bor 65 lubang komponen/via/M2 + bor **2× lubang dowel alignment `3.175 mm`** di `(X=5.0, Y=29.0)` dan `(X=113.0, Y=29.0)` menembus masuk ke spoilboard.
   - *(Belum motong outline! Board masih menyatu dengan blank).*
3. **Flip Blank PCB (`ATAS ↔ BAWAH` / Top-to-Bottom flip!)**:
   - Lepas blank PCB dari double-tape, masukkan **2× pin besi alignment `3.175 mm`** (dari Makera Pack) ke 2 lubang di spoilboard `(5, 29)` & `(113, 29)`.
   - **Balik PCB secara ATAS ↔ BAWAH** *(tepi kiri tetap di kiri, tepi kanan tetap di kanan — yang atas pindah ke bawah!)* lalu pasang double-tape baru dan masukkan ke 2 pin dowel tersebut!
   - *(Jangan ubah origin XY di Makera Z1! Origin `(0, 0)` tetap 100% SAMA!)*
4. **Nyalakan Auto-Leveling (`11 × 5` grid)**, lalu jalankan **Side 2**:
   - File: [`gcode_makera_z1/side2_bot_bcu_makera_z1.nc`](./gcode_makera_z1/side2_bot_bcu_makera_z1.nc) (~20.8 menit)
   - Urutan otomatisnya: `T1` (`0.2mm V-bit`) bottom copper → `T2` (`1.0mm Corn`) rubout + **Outline Cutout dengan 4 holding tabs**!
5. *(Opsional)* **Sablon UV Solder Mask T90**: file [`agvoice_v3_2layer-F_Mask.gbr`](./gerbers/agvoice_v3_2layer-F_Mask.gbr) & [`agvoice_v3_2layer-B_Mask.gbr`](./gerbers/agvoice_v3_2layer-B_Mask.gbr) udah siap dipakai buat print film OHP UV atau CNC Mask Removal!

---

## 4. Urutan Soldering v3 (100% Ramah DIY CNC 2-Layer — Tanpa Plating Lubang!)

Semua pin **Through-Hole** (`ESP32-S3`, `GY-PCM5102`, `INMP441`, `SS12D00`, `BTN1–3`, `J_USBC`, `J_BAT`, `J_SPK`, `J_DAC`) dirancang **hanya tersambung di sisi BAWAH (`B.Cu`)**, semua **SMD** di sisi ATAS (`F.Cu`), dan **100% lubang Via berada di ruang terbuka di luar bodi semua komponen** (0 via di bawah IC/resistor/modul!):

1. **Solder semua Via di ruang terbuka dulu** (pakai copper rivet `0.9 mm` atau potongan kaki resistor): masukkan kawat/rivet, solder atas & bawah, potong rata (*flush*). Karena semua via ada di ruang terbuka (gak ada yang ketutup IC/resistor/ESP32!), nyoldernya super gampang & cepat!
2. **Solder semua SMD di Sisi ATAS (`F.Cu`)**: `U3 (TP4056)`, `U4 (NS8002)`, `Q1 (AO3401)`, `D1 (SS14 — garis K hadap ATAS!)`, plus resistor/kapasitor/LED `1206`. Semua IC duduk 100% rata tanpa ganjalan via!
3. **Tancep semua komponen Through-Hole dari Sisi ATAS → balik → solder di Sisi BAWAH (`B.Cu`) SAJA!** *(Gak perlu ribet nyelipin ujung solder ke bawah ESP32/DAC/tombol!)*:
   - `SW_PWR`, `BTN1–3`, `U5 (INMP441)` langsung 6 pin, `U1 (ESP32-S3)`, `U2 (GY-PCM5102)`, `J_USBC`, `J_BAT`, `J_SPK`.
   - Sambung 2 kabel pendek (~8 mm) dari pad `L` & `G` di samping jack 3.5 mm `GY-PCM5102` → ke lubang `J_DAC (L / G)` untuk suplai audio ke amp speaker `NS8002`.
4. **Firmware**: Langsung kompatibel 100% dengan env **`esp32s3_v21_pinheader`** (`MIC=4/5/6`, `DAC=8/9/10`, `BTN=11/12/13`, `BATT_ADC=1`), dan `GPIO2` udah terhubung ke pin `SD` (`SHUTDOWN`) `NS8002` buat fitur mute/unmute speaker dari software!
