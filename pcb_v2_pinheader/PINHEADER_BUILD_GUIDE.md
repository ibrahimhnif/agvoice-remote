# AGVoice Remote v2.1 — Pin-Header Friendly 1-Layer PCB (`B.Cu`) & Case v2.1 Guide

Dirancang ulang dari pengalaman soldering langsung di **v2 (`F.Cu`)** supaya **10× lebih gampang dirakit pakai Pin Header standar `2.54 mm`** — tanpa teknik castellated, tanpa takut timah nggak tembus ke bawah modul, dan tanpa Kapton tape di bawah modul!

*(Versi v2 `F.Cu` di [`pcb/`](../pcb/) & [`cad_v2/`](../cad_v2/) tetap disimpan utuh dan tidak diubah.)*

---

## 1. Kenapa v2.1 (`B.Cu` Bottom-Copper) Jauh Lebih Enak?

| Aspek | v2 (`F.Cu` Top Copper) | **v2.1 (`B.Cu` Pin-Header Edition)** |
|---|---|---|
| **Proses Makera Z1** | 1 sisi (10 menit) | **1 sisi (10 menit) — 100% SAMA!** *(Pre-mirrored `MILL_UP`!)* |
| **Sisi Atas PCB** | Ada tembaga (butuh Kapton bawah modul) | **100% polos FR4 (0% risiko konslet!)** |
| **Pasang ESP32 / DAC / TP4056** | Harus castellated / flush tanpa plastik header | **Tinggal tancep Male Pin Header standar `2.54 mm` dari atas → solder dari bawah!** |
| **3× Tombol Tactile `6×6×5mm`** | Tekuk kaki SMD-style | **Through-hole asli (`1.0 mm`) — langsung tancep snap-in dari atas → solder bawah!** |
| **Jumper Kawat** | 5 jumper (wajib berisolasi) | **CUMA 1 JUMPER PENDEK (`J1`: 6.5 mm `3V3`)!!** |
| **Proteksi Baterai LiPo** | Punggung rata tanpa lubang | **Pelindung `BattShield_v21` PLA 0.8 mm** (drop-in tanpa support) + celah udara `1.4 mm`! |
| **Ukuran Case** | `43.2 × 119.2 × 18.0 mm` | **`43.2 × 119.2 × 23.2 mm`** *(tetap 18 mm lebih pendek dari v1!)* |

---

## 2. Import ke Makera Studio (Workflow Persis yang Sudah Terbukti Jalan!)

Semua file di [`pcb_v2_pinheader/gerbers/`](./gerbers/) **sudah di-mirror otomatis (`MILL_UP`)**, jadi lu import dengan cara **100% SAMA** kayak tadi (tidak perlu pakai wizard Bottom-side flip!):

1. Import 3 file sekaligus ke 1 project 3-Axis (`150 × 100 × 1.6 mm` PCB):
   - **`agvoice_v21_pinheader-Edge_Cuts.gbr`** → `Shared` | `Outline`
   - **`agvoice_v21_pinheader-B_Cu_MILL_UP.gbr`** → `Top` | `Copper`
   - **`agvoice_v21_pinheader-PTH_MILL_UP.drl`** → `Top` | `Drill`
2. Di **Top Machining Strategy**:
   - `Board Outline Setup`: `Single line`
   - `Solder Mask Opening`: **OFF**
   - `Outline Layer`: **ON** + `Enable Tab` **ON** + `3.175*1*7mm Corn`
3. Di **Operations** (penting — sama seperti fix sebelumnya!):
   - Hapus default `#1 STEP1_Copper` (Pocket) → klik **`Add Toolpath` → `2D Contour`**, select semua objek tembaga, set **`Outside`**, **`End Depth = 0.10 mm`**, **`3.175*0.2mm*30° Engraving`**, Feed `250 mm/min`, drag ke posisi **`#1` (paling atas)**!
   - Ubah `End Depth` Drill (`1.0 mm`), Hole Pocket (`2.2 mm`), dan Outline ke **`1.8 mm`** (kalau blank fisik `1.6 mm`).
   - Cek **`Preview`** dulu: jalur & pad harus **ORANGE/TEMBAGA utuh** dengan parit hijau tipis di luarnya!
4. Di **Makera Z1**:
   - Tempel blank single-sided rata pakai double-tape + giling pakai roller.
   - Aktifkan **Auto-Leveling grid `10 × 4` titik** (~1 cm spasi).

---

## 3. Urutan Soldering Super Cepat (~8 Menit!)

Buka peta dua sisi [`preview_pcb_v21_pinheader.png`](./preview_pcb_v21_pinheader.png) (Kiri = Sisi Atas Polos, Kanan = Sisi Bawah Tembaga `B.Cu`):

1. **Solder `D1` (`SS14` SMD) di sisi BAWAH (`B.Cu`)** — posisi kanan-atas (di luar area baterai, aman!).  
   - **⚠️ Garis putih/Katoda (`K`) WAJIB menghadap BAWAH!**
   - *(Opsional di sisi `B.Cu`: `R1/R2` `10K` untuk sensor baterai & `C1` `10uF`.)*
2. **Tancep CUMA 1 Jumper Kawat (`J1`: `3V3`, panjang 6.5 mm!)** dari sisi ATAS (polos) tepat di bawah-kanan ESP32 → balik papan → solder di sisi BAWAH → potong rata!
   - Karena sisi atas 100% bebas tembaga, boleh pakai 1 potong kaki resistor / kawat biasa.
   - *(4 jumper lainnya sudah **100% DIHAPUS** karena jalur `DAC = GPIO8/9/10`, `BTN = GPIO11/12/13`, dan `OUT+` lewat bawah!)*
3. **Tancep 3× Tactile Switch (`6×6×5mm`) & Slide Switch `SS12D00` dari sisi ATAS** → balik papan → solder dari sisi BAWAH → potong kaki rata pakai tang potong (*flush cutter*).
4. **Pasang Pin Header standar `2.54 mm`** dari sisi ATAS untuk:
   - **`U1` (ESP32-S3 Super Mini)** — USB-C hadap KANAN (`→`)
   - **`U2` (GY-PCM5102)** — Jack 3.5 mm hadap KIRI (`←`), 6 pin I2S utama (`SCK → GND` udah otomatis di PCB!). *(Jumper `XSMT (pin 3) ↔ A3V3 (pin 5)` langsung pakai 1 kawat kecil `5 mm` di atas board ungu `GY-PCM5102`-nya sendiri supaya aman dari beda posisi antar clone!)*
   - **`U3` (TP4056 HW-373)** — USB-C hadap BAWAH (`↓`), jarak lubang fisik **`3.5 / 7.0 / 3.5 mm` (`14.0 mm` total span `OUT+..OUT-`)**!
   - **`J_MIC` (`INMP441 5P`)** — kiri → kanan: `GND, SD, WS, SCK, 3V3`
   - Solder semua pin header di sisi BAWAH → potong ujung pin rata → taruh modul di atas pin header → solder pin di atas modul!
5. **Baterai, Mic & Flash Firmware v2.1:**
   - Masukkan kabel Merah (`+`) & Hitam/Kuning (`-`) baterai `PH 603048` ke lubang **`BAT+` / `BAT-`** → solder di sisi BAWAH.
   - Sambung 5 kabel pendek (~2.5 cm) dari `J_MIC` ke modul `INMP441` di tutup `TopShell_v21` *(pastikan `L/R → GND` di board mic)*.
   - **Flash firmware ESP32-S3 pakai env v2.1** (supaya mapping `DAC = GPIO8/9/10`, `BTN = GPIO11/12/13` aktif):
     ```bash
     cd firmware && pio run -e esp32s3_v21_pinheader -t upload
     ```
     *(Env lama `esp32s3_supermini` tetap tidak berubah untuk board v1 & v2.)*

---

## 4. Rakit Case v2.1 Pin-Header Edition ([`cad_v2_pinheader/`](../cad_v2_pinheader/))

Print [`agvoice_remote_v21_print_plate.3mf`](../cad_v2_pinheader/exports/agvoice_remote_v21_print_plate.3mf) (**8 part, 0 support**):
1. Taruh baterai `PH 603048` di pocket bawah `BottomShell_v21`, keluarkan kabel lewat celah kanan bawah.
2. **Drop pelindung `BattShield_v21` (`0.8 mm` PLA)** rata di atas baterai (slot kabel di kanan-bawah).
3. Taruh **PCB v2.1** di atas 5× tiang M2 (sisi tembaga `B.Cu` menghadap BAWAH, ada jarak aman `1.4 mm` dari `BattShield_v21`).
4. **Snap-in langsung semua tombol di atas PCB** *(anti jatuh / geser pas nutup!)*:
   - Tancepin **`PowerSlider_v21` (merah)** langsung ke atas tuas vertikal `SS12D00` (kantong dalam `2.4 × 2.4 mm`).
   - Tancepin **`BtnPTT_v21`**, **`BtnPin_v21`**, dan **`BtnCancel_v21`** langsung ke atas 3 plunger tactile switch (kantong `Ø 4.0 × 0.9 mm`, setengah kedalaman plunger!).
5. Pasang `INMP441` dan `LedDiffuser_v21` ke `TopShell_v21`, lalu **turunkan `TopShell_v21` lurus dari atas** — semua tombol + slider otomatis masuk ke lubangnya masing-masing!
6. Kencangkan **5× baut M2 × 12 mm** dari bawah!
