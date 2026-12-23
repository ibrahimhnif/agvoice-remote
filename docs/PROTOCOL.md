# AGVoice Remote — BLE GATT Protocol Specification

Designed for native macOS **CoreBluetooth** (`AGVoice` Swift app, zero external dependencies) and cross-platform Python (`bleak`).

- **Advertised Device Name**: `AGVoice-Remote`
- **Preferred MTU**: `247`–`517` bytes (minimum required: `185` bytes for 1-packet 20 ms ADPCM frames)
- **Preferred Connection Interval**: `15 ms` (macOS minimum; 1–4 packets per interval)

---

## 1. GATT Services & Characteristics

### Custom Service: AGVoice Remote Service
- **Service UUID**: `A6701CE0-0001-4B5E-9A1F-000000000001`

| Characteristic | UUID | Properties | Direction | Payload |
|---|---|---|---|---|
| **Mic Audio TX** | `A6701CE0-0002-4B5E-9A1F-000000000001` | `Notify` | Remote → Host | `AudioPacket` (166 bytes = 20 ms @ 16 kHz IMA-ADPCM) |
| **Speaker Audio RX** | `A6701CE0-0003-4B5E-9A1F-000000000001` | `Write Without Response` | Host → Remote | `AudioPacket` (166 bytes = 20 ms @ 16 kHz IMA-ADPCM) |
| **Control Events** | `A6701CE0-0004-4B5E-9A1F-000000000001` | `Notify` | Remote → Host | `ControlEvent` (4 bytes, packed little-endian) |
| **Host Commands** | `A6701CE0-0005-4B5E-9A1F-000000000001` | `Write`, `Write Without Response` | Host → Remote | `HostCommand` (2–4 bytes) |
| **Device Telemetry** | `A6701CE0-0006-4B5E-9A1F-000000000001` | `Read`, `Notify` | Remote → Host | `DeviceTelemetryPacket` (12 bytes: config, battery mV/%, live mic RMS, DSP/LED flags) |

### Standard Battery Service (`0x180F`)
- **Battery Level (`0x2A19`)**: `Read`, `Notify` — 1 byte `uint8` (`0`–`100` %)

---

## 2. Audio Packet Format (`166 bytes` = `20 ms` @ `16 kHz` Mono)

```c
struct __attribute__((packed)) AudioPacketHeader {
    uint16_t seq;        // Monotonic frame counter (wraps at 65535)
    int16_t  predictor;  // IMA-ADPCM initial predictor (first PCM sample of frame)
    uint8_t  step_index; // IMA-ADPCM initial step index (0..88)
    uint8_t  flags;      // Bit 0: START_OF_STREAM, Bit 1: END_OF_STREAM, Bit 2..7: reserved (0)
};
// Followed by 160 bytes of packed 4-bit IMA-ADPCM nibbles (low nibble first, then high nibble)
// = 320 samples = 20.0 ms at 16,000 Hz mono (~8.3 KB/s over BLE)
```

- **Packet-loss resilient**: Every 20 ms packet carries its own `predictor` and `step_index`, so a dropped BLE packet never corrupts subsequent frames.
- **Exact AGVoice match**: Decodes directly to `16 kHz`, `16-bit signed LE mono PCM` — the exact format used by AGVoice's Gemini Live (`gemini-transcribe-live-1`) and ACP recording pipeline.

---

## 3. Control Events (`ControlEvent` — 4 bytes, Remote → Host)

```c
struct __attribute__((packed)) ControlEvent {
    uint8_t  event_type;   // See EventType enum
    uint8_t  button_id;    // 1 = PTT, 2 = PIN, 3 = CANCEL
    uint16_t duration_ms;  // Press duration on UP/HOLD events (0 on DOWN)
};
```

| `event_type` | Value | Meaning | Suggested AGVoice Mapping |
|---|---|---|---|
| `BTN_DOWN` | `0x01` | Button pressed | On `PTT`: immediately start listening / show HUD |
| `BTN_UP_TAP` | `0x02` | Released < `300 ms` | `PTT`: Toggle dictation · `PIN`: Toggle Pin/Live Chat · `CANCEL`: Cancel / Esc |
| `BTN_UP_HOLD` | `0x03` | Released ≥ `300 ms` | `PTT`: Stop Push-to-Talk & transcribe · `PIN`: Pin active textbox · `CANCEL`: Cycle mode (Smart/Verbatim/Formal) |
| `BTN_HOLD_TICK` | `0x04` | Fired once at `300 ms` while held | `PTT`: confirms Hold-PTT mode · `CANCEL`: immediate mode-cycle feedback |
| `MIC_STREAM_STARTED` | `0x10` | Mic I2S → BLE TX started | Sync HUD state |
| `MIC_STREAM_STOPPED` | `0x11` | Mic I2S → BLE TX stopped | Trigger `activityEnd` / finalize transcription |

---

## 4. Host Commands (`HostCommand` — 2–4 bytes, Host → Remote)

| `cmd_id` | Value | Args | Effect on Remote |
|---|---|---|---|
| `CMD_SET_LED` | `0x01` | `[state]` | `0=Off/Idle`, `1=Connected (Dim Blue)`, `2=Listening (Red/Coral Pulse)`, `3=Transcribing (Amber)`, `4=LiveChat Armed (Cyan)`, `5=Speaking (Green)`, `6=Error (Red Flash)` |
| `CMD_SET_MIC` | `0x02` | `[enable]` | `1=Force start mic BLE stream` (for Live Chat / VAD), `0=Stop mic stream` |
| `CMD_PLAY_CHIME` | `0x03` | `[chime_id]` | Play built-in tactile chime via GY-PCM5102: `1=Start`, `2=Stop`, `3=Sent/OK`, `4=Cancel`, `5=Error`, `6=Connected` |
| `CMD_SET_VOLUME` | `0x04` | `[percent]` | Set DAC output volume (`0`–`100`, default `70`, saved to NVS) |
| `CMD_SPEAKER_FLUSH` | `0x05` | `[]` | Immediately clear speaker jitter buffer (for barge-in / cancel) |
| `CMD_SET_MIC_GAIN` | `0x06` | `[gain_x10]` | Set INMP441 digital mic gain (`10`–`160` = `1.0x`–`16.0x`, default `60` = `6.0x`, saved to NVS) |
| `CMD_SET_PTT_MODE` | `0x07` | `[mode]` | Top Orange button mode: `0=Hybrid (Hold=PTT, Tap=Toggle)`, `1=Hold-Only PTT`, `2=Tap-to-Speak Toggle` (saved to NVS) |
| `CMD_SET_HOLD_MS` | `0x08` | `[ms_div10]` | Hold threshold (`15`–`80` = `150`–`800 ms`, default `30` = `300 ms`, saved to NVS) |
| `CMD_SET_NOISE_REDUCTION` | `0x09` | `[nr_mode]` | On-device DSP: `0=Off`, `1=Standard (100Hz HPF + soft gate + limiter)`, `2=Strong` (saved to NVS) |

---

## 5. Device Telemetry (`DeviceTelemetryPacket` — 12 bytes, Remote → Host)

Notified on connect, immediately on any config/state change, every `250 ms` while mic/speaker is active, and every `3 s` while idle.

```c
struct __attribute__((packed)) DeviceTelemetryPacket {
    uint8_t  version;        // 1
    uint8_t  ptt_mode;       // 0=Hybrid, 1=HoldOnly, 2=TapToggle
    uint8_t  mic_gain_x10;   // 10..160 (1.0x..16.0x)
    uint8_t  spk_vol_pct;    // 0..100 (%)
    uint8_t  hold_ms_div10;  // 15..80 (150..800 ms)
    uint8_t  battery_pct;    // 0..100 (%)
    uint16_t battery_mv;     // Estimated VBAT in mV, or 0 if voltage divider not fitted
    uint16_t mic_rms;        // Live mic RMS (0..32767)
    uint8_t  flags;          // bit0: mic_streaming, bit1: spk_playing, bit2: batt_sensor_ok, bits3..4: nr_mode
    uint8_t  led_state;      // LedState enum
};
```

---

## 6. Local AI Agent Speaker Hook API (`http://127.0.0.1:17420`)

Hosted by `AGVoice.app` on loopback (`127.0.0.1`) only so AI coding agents (Antigravity, Claude Code, Codex) and shell scripts can speak summaries directly to the AGVoice Remote earphone:

- `GET /status` — Returns JSON with `remote_connected`, `device`, `battery`, `mic_gain`, `speaker_volume`, `ptt_mode`, `port`.
- `POST /speak` — Accepts JSON `{"text": "...", "voice": "Damayanti", "rate": 195, "chime": true, "interrupt": true, "fallback_mac": true, "wait": false}` (aliases `message` and `summary` also accepted) or `text/plain`.
- `POST /chime` — Accepts `{"chime": "sent"|"start"|"stop"|"cancel"|"error"|"connected"}`.
- `POST /stop` — Immediately flushes active remote speech playback.
- `POST /config` — Patch device config remotely (`mic_gain`, `speaker_volume`, `ptt_mode`, `hold_threshold_ms`).

CLI helper: `host/agvoice-speak` (installed to `~/.local/bin/agvoice-speak`).
