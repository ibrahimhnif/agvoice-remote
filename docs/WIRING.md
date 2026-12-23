# AGVoice Remote — Wiring & Assembly Guide

Semua koneksi menggunakan **outer edge header pins** (`GPIO1`–`GPIO13`) pada **ESP32-S3 Super Mini (33 GPIO)** sehingga tidak perlu menyolder pad kecil di bagian bawah PCB.

---

## 1. Master Pinout Table

| Modul | Pin Modul | ESP32-S3 Super Mini | Catatan Penting |
|---|---|---|---|
| **INMP441 Mic** *(I2S0 RX)* | `SCK` | **`GPIO4`** | Bit Clock (BCLK) |
| | `WS` | **`GPIO5`** | Word Select (LRCLK) |
| | `SD` | **`GPIO6`** | Serial Data Out → ESP32 |
| | `L/R` | **`GND`** | Set channel **Left** (mono) |
| | `VDD` | **`3V3`** | Tambah `100nF` (0805) dekat pin VDD-GND |
| | `GND` | **`GND`** | |
| **GY-PCM5102 DAC** *(I2S1 TX)* | `BCK` | **`GPIO7`** | Bit Clock (BCLK) |
| | `LCK` | **`GPIO8`** | Word Select (LRCLK) |
| | `DIN` | **`GPIO9`** | Serial Data In ← ESP32 |
| | `SCK` | **`GND`** | **Wajib ke GND** (aktifkan internal PLL) |
| | `VIN` | **`5V` ESP32-S3** *(setelah SS14)* | Tetap nyala baik saat pakai baterai maupun saat colok USB-C ke ESP32. Tambah `10uF` + `100nF` di `VIN`-`GND`. |
| | `GND` | **`GND`** | |
| **Tombol 1 — PTT / Dictate** | Pin A | **`GPIO10`** | `INPUT_PULLUP` (Active LOW) |
| *(Tactile 6×6×5mm)* | Pin B | **`GND`** | |
| **Tombol 2 — Pin / Live Chat** | Pin A | **`GPIO11`** | `INPUT_PULLUP` (Active LOW) |
| *(Tactile 6×6×5mm)* | Pin B | **`GND`** | |
| **Tombol 3 — Cancel / Mode** | Pin A | **`GPIO12`** | `INPUT_PULLUP` (Active LOW) |
| *(Tactile 6×6×5mm)* | Pin B | **`GND`** | |
| **Battery Monitor** *(opsional)* | Midpoint divider | **`GPIO1`** (`ADC1_CH0`) | `VBAT+` → `10K` → `GPIO1` → `10K` → `GND` (+ `100nF` paralel ke GND) |
| **RGB Status LED** | Onboard WS2812 | **`GPIO48`** | Sudah built-in di board, tidak perlu kabel |

> **Hindari `GPIO3`**: pin strapping JTAG (dan kadang VBUS sense di beberapa revisi Super Mini). Semua pin di atas (`GPIO1, 4–12`) 100% aman saat boot dan tidak konflik dengan USB-C (`GPIO19/20`).

---

## 2. Catatan GY-PCM5102 (Aliot Purple Board)

Berdasarkan skematik board **Aliot GY-PCM5102** (dual LDO `ME6211C33M5G`):
- Pin `FLT`, `DEMP`, `FMT` sudah terhubung ke `GND` dan `XSMT` sudah terhubung ke `D3.3V` (unmuted) langsung di PCB — **tidak perlu jumper ulang** kecuali pad belakangnya terlihat terbuka.
- Yang **wajib**: hubungkan pin **`SCK`** di header 6-pin ke **`GND`** (agar internal PLL aktif dari `BCK`).
- Jika board batch lain tidak keluar suara, cek 4 pad belakang (`H1L`→`L`, `H2L`→`L`, `H3L`→`H`, `H4L`→`L`).

---

## 3. Skema Jalur Daya (LiPo + TP4056 + Slide Switch)

```text
  [LiPo 3.7V] (+ / -)
       │
       ▼
  [TP4056 USB-C w/ Protection]
   B+ / B-  ◄── LiPo + / -
   OUT-     ──────────────────────────► Common GND (ESP32 GND, DAC GND, Mic GND, Buttons GND)
   OUT+     ──► [Slide Switch SS-12D00] (Pin 2 tengah -> Pin 1 ON)
                      │ (VBAT_SW)
                      ├──► [SS14 Schottky Diode (garis ke 5V)] ──► ESP32-S3 pin 5V ──► GY-PCM5102 pin VIN (+ 10uF + 100nF ke GND)
                      └──► (Opsional) Battery Divider: 10K ──┬── 10K ──► GND
                                                             ├── 100nF ─► GND
                                                             └──► ESP32-S3 GPIO1 (ADC)
```

> **Catatan Daya & Safety:**
> - **Jangan gunakan `AMS1117-3.3`** di jalur baterai LiPo 3.7V (dropout-nya ~1.1V, butuh minimal ~4.4V). Gunakan regulator 3.3V bawaan ESP32-S3 Super Mini.
> - **Dioda Schottky `1N5819` / `SS14`** (opsional tapi sangat disarankan): mencegah arus 5V dari port USB-C ESP32 (saat flashing) mengalir balik ke output TP4056. Jika belum ada dioda, cukup **matikan slide switch ke OFF** sebelum colok USB-C ke ESP32-S3 untuk flashing!
> - Gunakan **TP4056 versi proteksi (6-pin, ada pad `OUT+` & `OUT-`)**, bukan versi 4-pin polos, supaya baterai otomatis terproteksi dari over-discharge (< 2.5V).

---

## 4. Urutan Perakitan di Case 3D ([agvoice_remote.sc](../cad/agvoice_remote.sc))

1. **Test bench dulu sebelum masuk case**: solder jumper belakang GY-PCM5102, sambungkan semua kabel silikon **28–30 AWG** (panjang secukupnya: ~5–8 cm), flash firmware via USB-C, dan verifikasi tombol + mic + DAC via `host/ble_test.py`.
2. **Pasang ke `BottomShell`**:
   - Masukkan **GY-PCM5102** (kiri bawah) & **TP4056** (kanan bawah) hingga jack 3.5mm & USB-C sejajar dengan lubang dinding bawah, dan ujung belakang menempel ke backstop.
   - Masukkan **Slide Switch `SS-12D00G3`** ke pocket dinding kiri atas (teteskan sedikit lem/hotglue tipis di belakang body switch jika perlu).
   - Masukkan **ESP32-S3 Super Mini** ke cradle kanan atas (USB-C menghadap keluar dinding kanan, komponen menghadap ATAS agar RGB LED `GPIO48` mengarah ke diffuser bar).
   - Tempel **LiPo** di battery bay tengah pakai double-tape tipis. Rapikan kabel dari bawah ke atas lewat **wire channel** di sisi kiri & kanan bay baterai.
3. **Pasang `SwitchPlate` & 3 Tombol**:
   - Selipkan 3× **Tactile Switch `6×6×5mm`** ke pocket di `SwitchPlate`, tekuk kakinya ke samping lewat slot kaki, solder kabel ground (daisy-chain ke 3 tombol) + 3 kabel sinyal (`GPIO10/11/12`), lalu arahkan lewat notch sudut `SwitchPlate` menuju ESP32-S3.
   - Dudukkan `SwitchPlate` di atas 2 ledge samping `BottomShell` (baterai terlindungi 100% di bawahnya).
4. **Siapkan `TopShell`**:
   - Pasang **INMP441** ke collar bulat di bagian dalam `TopShell` dengan **sisi lubang akustik (cincin emas kecil di tengah PCB)** menghadap langsung ke 7 lubang grille luar. Kabel keluar ke bawah lewat notch collar.
   - Selipkan **`LedDiffuser`** ke slot LED dari dalam.
   - Letakkan 3 button caps (`BtnPTT`, `BtnPin`, `BtnCancel`) ke lubangnya dari dalam `TopShell` (flange menahan cap agar tidak jatuh keluar).
5. **Tutup & Baut**:
   - Balik `BottomShell` di atas `TopShell` (agar button caps tidak meleset), rapatkan alignment lip 360°, lalu kencangkan **5× baut M2 × 10 mm** dari sisi belakang.
