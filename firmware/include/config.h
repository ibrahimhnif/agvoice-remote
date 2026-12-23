#pragma once

#include <Arduino.h>
#include <stdint.h>

// =============================================================================
// AGVoice Remote — Hardware Pinout (ESP32-S3 Super Mini, Outer Edge GPIOs Only)
// =============================================================================

// INMP441 MEMS I2S Microphone (I2S_NUM_0 RX)
constexpr int PIN_MIC_SCK = 4;  // BCLK
constexpr int PIN_MIC_WS  = 5;  // LRCLK
constexpr int PIN_MIC_SD  = 6;  // DOUT -> ESP32

// GY-PCM5102 Stereo I2S DAC (I2S_NUM_1 TX) — tie SCK -> GND on module!
// 3x 6x6mm Tactile Push Buttons (Active LOW with internal INPUT_PULLUP)
#ifdef AGVOICE_BOARD_V21
// v2.1 1-Layer B.Cu Pin-Header PCB (reduces jumpers from 5 -> ONLY 1!)
constexpr int PIN_DAC_LCK    = 8;  // LRCLK
constexpr int PIN_DAC_DIN    = 9;  // DATA <- ESP32
constexpr int PIN_DAC_BCK    = 10; // BCLK
constexpr int PIN_BTN_PIN    = 11; // Tap = Pin / Live Chat toggle
constexpr int PIN_BTN_PTT    = 12; // Hold >=300ms = PTT, Tap <300ms = Toggle
constexpr int PIN_BTN_CANCEL = 13; // Tap = Cancel/Esc, Hold = Cycle mode
#else
// v1 hand-wired & v2 F.Cu Carrier PCB
constexpr int PIN_DAC_BCK    = 7;  // BCLK
constexpr int PIN_DAC_LCK    = 8;  // LRCLK
constexpr int PIN_DAC_DIN    = 9;  // DATA <- ESP32
constexpr int PIN_BTN_PTT    = 10; // Hold >=300ms = PTT, Tap <300ms = Toggle
constexpr int PIN_BTN_PIN    = 11; // Tap = Pin / Live Chat toggle
constexpr int PIN_BTN_CANCEL = 12; // Tap = Cancel/Esc, Hold = Cycle mode
#endif

// Optional Battery Voltage Divider (VBAT -> 10K -> GPIO1 -> 10K -> GND + 100nF)
constexpr int PIN_BATT_ADC   = 1;  // ADC1_CH0

// Onboard WS2812 RGB LED on ESP32-S3 Super Mini
constexpr int PIN_STATUS_LED = 48;

// =============================================================================
// Audio & Codec Constants (16 kHz Mono IMA-ADPCM — Exact Match for AGVoice)
// =============================================================================
constexpr uint32_t AUDIO_SAMPLE_RATE      = 16000;
constexpr size_t   AUDIO_FRAME_SAMPLES    = 320;   // 20.0 ms @ 16 kHz
constexpr size_t   AUDIO_ADPCM_BYTES      = AUDIO_FRAME_SAMPLES / 2; // 160 bytes
constexpr size_t   AUDIO_PACKET_HEADER_SZ = 6;
constexpr size_t   AUDIO_PACKET_BYTES     = AUDIO_PACKET_HEADER_SZ + AUDIO_ADPCM_BYTES; // 166 bytes

// Digital mic gain multiplier (INMP441 raw 24-bit shifted to 16-bit is quiet; 4x–8x is ideal)
constexpr float    MIC_DIGITAL_GAIN       = 6.0f;

// Button timing (mirrors AGVoice macOS hybrid hotkey behavior)
constexpr uint32_t BTN_DEBOUNCE_MS        = 25;
constexpr uint32_t BTN_HOLD_THRESHOLD_MS  = 300;

// =============================================================================
// BLE GATT Identifiers (see docs/PROTOCOL.md)
// =============================================================================
constexpr const char* BLE_DEVICE_NAME   = "AGVoice-Remote";
constexpr const char* UUID_SERVICE      = "A6701CE0-0001-4B5E-9A1F-000000000001";
constexpr const char* UUID_CHAR_MIC_TX  = "A6701CE0-0002-4B5E-9A1F-000000000001";
constexpr const char* UUID_CHAR_SPK_RX  = "A6701CE0-0003-4B5E-9A1F-000000000001";
constexpr const char* UUID_CHAR_EVENTS    = "A6701CE0-0004-4B5E-9A1F-000000000001";
constexpr const char* UUID_CHAR_CMD       = "A6701CE0-0005-4B5E-9A1F-000000000001";
constexpr const char* UUID_CHAR_TELEMETRY = "A6701CE0-0006-4B5E-9A1F-000000000001";

constexpr uint16_t UUID_SVC_BATTERY     = 0x180F;
constexpr uint16_t UUID_CHAR_BATT_LEVEL = 0x2A19;

// =============================================================================
// Wire Packet Structures (Packed Little-Endian)
// =============================================================================
struct __attribute__((packed)) AudioPacketHeader {
    uint16_t seq;
    int16_t  predictor;
    uint8_t  step_index;
    uint8_t  flags; // bit0: START, bit1: END
};

constexpr uint8_t AUDIO_FLAG_START = 0x01;
constexpr uint8_t AUDIO_FLAG_END   = 0x02;

struct __attribute__((packed)) ControlEventPacket {
    uint8_t  event_type;
    uint8_t  button_id;
    uint16_t duration_ms;
};

struct __attribute__((packed)) DeviceTelemetryPacket {
    uint8_t  version;        // 1
    uint8_t  ptt_mode;       // PttMode
    uint8_t  mic_gain_x10;   // 10..160 (1.0x..16.0x)
    uint8_t  spk_vol_pct;    // 0..100 (%)
    uint8_t  hold_ms_div10;  // 15..80 (150..800 ms)
    uint8_t  battery_pct;    // 0..100 (%)
    uint16_t battery_mv;     // estimated VBAT mV, or 0 if divider not fitted
    uint16_t mic_rms;        // live mic RMS (0..32767)
    uint8_t  flags;          // bit0: mic_streaming, bit1: speaker_playing, bit2: batt_divider_ok
    uint8_t  led_state;      // LedState
};

constexpr uint8_t TELEM_FLAG_MIC_STREAMING = 0x01;
constexpr uint8_t TELEM_FLAG_SPK_PLAYING   = 0x02;
constexpr uint8_t TELEM_FLAG_BATT_SENSOR   = 0x04;
constexpr uint8_t TELEM_FLAG_NR_SHIFT      = 3; // bits 3..4 encode NoiseReductionMode (0..2)

enum ButtonId : uint8_t {
    BTN_ID_NONE   = 0,
    BTN_ID_PTT    = 1,
    BTN_ID_PIN    = 2,
    BTN_ID_CANCEL = 3,
};

enum EventType : uint8_t {
    EVT_BTN_DOWN           = 0x01,
    EVT_BTN_UP_TAP         = 0x02,
    EVT_BTN_UP_HOLD        = 0x03,
    EVT_BTN_HOLD_TICK      = 0x04,
    EVT_MIC_STREAM_STARTED = 0x10,
    EVT_MIC_STREAM_STOPPED = 0x11,
};

enum HostCommandId : uint8_t {
    CMD_SET_LED       = 0x01,
    CMD_SET_MIC       = 0x02,
    CMD_PLAY_CHIME    = 0x03,
    CMD_SET_VOLUME    = 0x04, // arg: 0..100 (%)
    CMD_SPEAKER_FLUSH = 0x05,
    CMD_SET_MIC_GAIN  = 0x06, // arg: 10..160 (1.0x .. 16.0x, tenths)
    CMD_SET_PTT_MODE        = 0x07, // arg: PttMode (0=Hybrid, 1=HoldOnly, 2=TapToggle)
    CMD_SET_HOLD_MS         = 0x08, // arg: 15..80 (150ms .. 800ms, tens of ms)
    CMD_SET_NOISE_REDUCTION = 0x09, // arg: NoiseReductionMode (0=Off, 1=Standard, 2=Strong)
};

enum NoiseReductionMode : uint8_t {
    NR_OFF      = 0,
    NR_STANDARD = 1, // 100Hz HPF + adaptive soft noise gate (-16.5 dB) + soft limiter
    NR_STRONG   = 2, // 100Hz HPF + strong adaptive noise gate (-26 dB) + soft limiter
};

enum PttMode : uint8_t {
    PTT_MODE_HYBRID     = 0, // Hold >= threshold = PTT, Tap < threshold = Toggle
    PTT_MODE_HOLD_ONLY  = 1, // Push-to-Talk only (release always stops)
    PTT_MODE_TAP_TOGGLE = 2, // Tap-to-Speak only (press toggles start/stop)
};

enum LedState : uint8_t {
    LED_OFF          = 0,
    LED_CONNECTED    = 1,
    LED_LISTENING    = 2,
    LED_TRANSCRIBING = 3,
    LED_LIVE_CHAT    = 4,
    LED_SPEAKING     = 5,
    LED_ERROR        = 6,
    LED_ADVERTISING  = 7,
};

enum ChimeId : uint8_t {
    CHIME_NONE      = 0,
    CHIME_START     = 1,
    CHIME_STOP      = 2,
    CHIME_SENT      = 3,
    CHIME_CANCEL    = 4,
    CHIME_ERROR     = 5,
    CHIME_CONNECTED = 6,
};
