<img src="assets/icon.svg" width="64" height="64" alt="">

# AGVoice Remote

Wireless handheld BLE voice remote for **[AGVoice](https://github.com/ibrahimhnif/AGVoice)** built with **ESP32-S3 Super Mini**, **INMP441 I2S MEMS Mic**, **GY-PCM5102 Stereo DAC**, **PH 603048 1000mAh LiPo + TP4056**, and a custom **SolidCraft 3D-printed enclosure**.

## Project Structure

- **3D-Printed Enclosure (SolidCraft)**:
  - Generator script: [`cad/generate_case.py`](cad/generate_case.py)
  - Native SolidCraft files: [`cad/agvoice_remote.sc`](cad/agvoice_remote.sc) & [`cad/agvoice_remote_assembly.sc`](cad/agvoice_remote_assembly.sc)
  - Print-ready 3MF (all 7 parts laid flat, 0 supports): [`cad/exports/agvoice_remote_print_plate.3mf`](cad/exports/agvoice_remote_print_plate.3mf)
  - Individual STLs & STEP: [`cad/exports/stl/`](cad/exports/stl/) & [`cad/exports/agvoice_remote.step`](cad/exports/agvoice_remote.step)
- **Hardware & Protocol Docs**:
  - Wiring guide: [`docs/WIRING.md`](docs/WIRING.md) & visual diagram [`docs/wiring_diagram.html`](docs/wiring_diagram.html)
  - BLE GATT & IMA-ADPCM protocol: [`docs/PROTOCOL.md`](docs/PROTOCOL.md)
- **ESP32-S3 Firmware (PlatformIO / NimBLE-Arduino v2)**:
  - Full BLE firmware (`[env:esp32s3_supermini]`): [`firmware/src/main.cpp`](firmware/src/main.cpp)
  - Hardware bench test (`[env:hw_test]`): [`firmware/src/hw_test.cpp`](firmware/src/hw_test.cpp)
- **Host Integration (macOS / Python)**:
  - Python BLE test & round-trip echo CLI: [`host/ble_test.py`](host/ble_test.py)
  - Zero-dependency Swift CoreBluetooth drop-in for AGVoice: [`host/swift/AGVoiceBLERemote.swift`](host/swift/AGVoiceBLERemote.swift)

## Quick Start

### 1. Flash Full BLE Firmware
```bash
cd firmware
pio run -e esp32s3_supermini -t upload && pio device monitor -b 115200
```
*(To re-run the offline mic/DAC bench test anytime: `pio run -e hw_test -t upload`.)*

### 2. Test BLE Audio & Buttons on Mac
```bash
pip3 install bleak
python3 host/ble_test.py --echo
```
- **PTT (Orange, GPIO10)**: Hold ≥ 300 ms = Push-to-Talk · Tap < 300 ms = Toggle recording
- **Pin / Live Chat (Blue, GPIO11)**: Tap = Toggle Live Chat · Hold = Pin active textbox
- **Cancel / Mode (Gray, GPIO12)**: Tap = Cancel / Esc · Hold = Cycle Smart / Verbatim / Formal

### 3. Integrate Into AGVoice (macOS Swift)
Copy [`host/swift/AGVoiceBLERemote.swift`](host/swift/AGVoiceBLERemote.swift) into the AGVoice Xcode/SwiftPM target (add `NSBluetoothAlwaysUsageDescription` to `Info.plist`) and connect:
- `remote.onMicAudioData16kHzLE` → feed directly into AGVoice's `16 kHz` Gemini Live WebSocket / ACP audio pipeline
- `remote.onControlEvent` → trigger AGVoice's existing PTT/Toggle, Pin/Live Chat, Cancel, and Mode actions
- `remote.setLED(...)` & `remote.playChime(...)` → sync remote RGB status bar & earphone chimes with AGVoice state
