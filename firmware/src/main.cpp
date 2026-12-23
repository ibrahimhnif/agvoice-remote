// =============================================================================
// AGVoice Remote — Full BLE Audio & Control Firmware (ESP32-S3 Super Mini)
// =============================================================================
// Hardware:
//   - ESP32-S3 Super Mini (4MB Flash, 2MB PSRAM, RGB LED on GPIO48)
//   - INMP441 I2S0 RX Mic  : SCK=4, WS=5, SD=6, L/R=GND, VDD=3V3
//   - GY-PCM5102 I2S1 TX   : BCK=7, LCK=8, DIN=9, SCK=GND, XSMT=3V3, VIN=5V
//   - Tactile Buttons      : PTT=10, PIN=11, CANCEL=12 (Active LOW, INPUT_PULLUP)
//   - Battery ADC (opt)    : GPIO1 (10K/10K voltage divider)
//
// BLE GATT Protocol: see docs/PROTOCOL.md
//   - Service : A6701CE0-0001-4B5E-9A1F-000000000001
//   - Mic TX  : A6701CE0-0002-4B5E-9A1F-000000000001 (Notify, 166B IMA-ADPCM 16kHz)
//   - Spk RX  : A6701CE0-0003-4B5E-9A1F-000000000001 (WriteNR, 166B IMA-ADPCM 16kHz)
//   - Events  : A6701CE0-0004-4B5E-9A1F-000000000001 (Notify, 4B ControlEventPacket)
//   - HostCmd : A6701CE0-0005-4B5E-9A1F-000000000001 (Write/WriteNR, HostCommand)
//   - Battery : 0x180F / 0x2A19 (Standard BLE Battery Service)
// =============================================================================

#include <Arduino.h>
#include <NimBLEDevice.h>
#include <Preferences.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include "adpcm.h"
#include "audio_io.h"
#include "buttons.h"
#include "config.h"
#include "status_led.h"

// BLE GATT handles
static NimBLEServer*         g_server      = nullptr;
static NimBLECharacteristic* g_char_mic    = nullptr;
static NimBLECharacteristic* g_char_spk    = nullptr;
static NimBLECharacteristic* g_char_events    = nullptr;
static NimBLECharacteristic* g_char_cmd       = nullptr;
static NimBLECharacteristic* g_char_telemetry = nullptr;
static NimBLECharacteristic* g_char_batt      = nullptr;

// Connection, config & streaming state
static Preferences       g_prefs;
static volatile bool     g_ble_connected   = false;
static volatile uint16_t g_ble_mtu         = 23;
static volatile bool     g_mic_streaming   = false;
static volatile bool     g_ptt_toggle_mode = false;
static volatile bool     g_host_forced_mic = false;
static volatile bool     g_stream_start_fl = false;
static volatile PttMode  g_ptt_mode        = PTT_MODE_HYBRID;
static volatile bool     g_cfg_dirty       = false;
static volatile uint32_t g_cfg_dirty_ms    = 0;
static volatile uint16_t g_last_mic_rms    = 0;
static volatile uint32_t g_tx_pkt_count    = 0;
static volatile uint32_t g_rx_pkt_count    = 0;

static void markConfigDirty() {
    g_cfg_dirty    = true;
    g_cfg_dirty_ms = millis();
}

static void loadConfigFromNVS() {
    g_prefs.begin("agvoice", false);
    uint8_t gain_x10 = g_prefs.getUChar("mic_gain", static_cast<uint8_t>(MIC_DIGITAL_GAIN * 10.0f));
    uint8_t spk_vol  = g_prefs.getUChar("spk_vol", 70);
    uint8_t ptt_mode = g_prefs.getUChar("ptt_mode", PTT_MODE_HYBRID);
    uint8_t hold_10  = g_prefs.getUChar("hold_10", static_cast<uint8_t>(BTN_HOLD_THRESHOLD_MS / 10));
    uint8_t nr_mode  = g_prefs.getUChar("nr_mode", NR_STANDARD);

    audio_io::setMicGain(static_cast<float>(gain_x10) / 10.0f);
    audio_io::setVolume(spk_vol);
    audio_io::setNoiseReduction((nr_mode <= NR_STRONG) ? static_cast<NoiseReductionMode>(nr_mode) : NR_STANDARD);
    g_ptt_mode = (ptt_mode <= PTT_MODE_TAP_TOGGLE) ? static_cast<PttMode>(ptt_mode) : PTT_MODE_HYBRID;
    buttons::setHoldThresholdMs(static_cast<uint16_t>(hold_10) * 10u);
}

static void flushConfigToNVSIfNeeded() {
    if (!g_cfg_dirty) return;
    if ((millis() - g_cfg_dirty_ms) < 400) return;
    g_cfg_dirty = false;

    uint8_t gain_x10 = static_cast<uint8_t>(audio_io::getMicGain() * 10.0f + 0.5f);
    uint8_t spk_vol  = audio_io::getVolume();
    uint8_t ptt_mode = static_cast<uint8_t>(g_ptt_mode);
    uint8_t hold_10  = static_cast<uint8_t>(buttons::getHoldThresholdMs() / 10u);
    uint8_t nr_mode  = static_cast<uint8_t>(audio_io::getNoiseReduction());

    if (g_prefs.getUChar("mic_gain", 255) != gain_x10) g_prefs.putUChar("mic_gain", gain_x10);
    if (g_prefs.getUChar("spk_vol",  255) != spk_vol)  g_prefs.putUChar("spk_vol",  spk_vol);
    if (g_prefs.getUChar("ptt_mode", 255) != ptt_mode) g_prefs.putUChar("ptt_mode", ptt_mode);
    if (g_prefs.getUChar("hold_10",  255) != hold_10)  g_prefs.putUChar("hold_10",  hold_10);
    if (g_prefs.getUChar("nr_mode",  255) != nr_mode)  g_prefs.putUChar("nr_mode",  nr_mode);
    Serial.printf("[NVS] Saved cfg: gain=%.1fx vol=%u%% ptt=%u hold=%ums nr=%u\n",
                  audio_io::getMicGain(), spk_vol, ptt_mode, buttons::getHoldThresholdMs(), nr_mode);
}

static uint16_t      g_tx_seq = 0;
static adpcm::State  g_enc_state;
static adpcm::State  g_dec_state;

// =============================================================================
// BLE Helpers
// =============================================================================
static void sendControlEvent(EventType evt, ButtonId btn, uint16_t duration_ms = 0) {
    if (!g_ble_connected || !g_char_events) return;
    ControlEventPacket pkt {
        static_cast<uint8_t>(evt),
        static_cast<uint8_t>(btn),
        duration_ms,
    };
    g_char_events->setValue(reinterpret_cast<const uint8_t*>(&pkt), sizeof(pkt));
    g_char_events->notify();
}

static volatile bool     g_telem_dirty     = false;

static void publishTelemetry(bool notify_ble);

static void startMicStream(bool play_chime, ButtonId source_btn = BTN_ID_PTT) {
    if (g_mic_streaming) return;
    audio_io::flushSpeaker(); // Stop any ongoing TTS speech cleanly when user starts talking
    g_enc_state.reset(0, 0);
    g_stream_start_fl = true;
    g_mic_streaming   = true;
    status_led::setState(LED_LISTENING);
    if (play_chime) audio_io::playChime(CHIME_START);
    sendControlEvent(EVT_MIC_STREAM_STARTED, source_btn, 0);
    g_telem_dirty = true;
    Serial.printf("[MIC] Stream STARTED (src=%u)\n", source_btn);
}

static void stopMicStream(bool play_chime, LedState next_led = LED_CONNECTED, ButtonId source_btn = BTN_ID_PTT) {
    if (!g_mic_streaming) return;
    g_mic_streaming   = false;
    g_ptt_toggle_mode = false;
    g_host_forced_mic = false;
    status_led::setState(g_ble_connected ? next_led : LED_ADVERTISING);
    if (play_chime) audio_io::playChime(CHIME_STOP);
    sendControlEvent(EVT_MIC_STREAM_STOPPED, source_btn, 0);
    g_telem_dirty = true;
    Serial.printf("[MIC] Stream STOPPED (src=%u)\n", source_btn);
}

// =============================================================================
// Battery Monitoring & Live Telemetry (Optional 10K/10K Divider on GPIO1)
// =============================================================================
struct BatteryReading {
    uint8_t  percent;
    uint16_t millivolts;
    bool     sensor_fitted;
};

static BatteryReading readBattery() {
    uint32_t sum_mv = 0;
    for (int i = 0; i < 8; ++i) {
        sum_mv += analogReadMilliVolts(PIN_BATT_ADC);
    }
    float vbat_mv = (static_cast<float>(sum_mv) / 8.0f) * 2.0f;
    // If no divider fitted (floating/USB rail > 4450mV or < 2500mV), report 100% and sensor_fitted=false
    if (vbat_mv < 2500.0f || vbat_mv > 4450.0f) {
        return { 100, 0, false };
    }
    float pct = (vbat_mv - 3300.0f) / (4180.0f - 3300.0f) * 100.0f;
    if (pct < 0.0f) pct = 0.0f;
    if (pct > 100.0f) pct = 100.0f;
    return { static_cast<uint8_t>(pct + 0.5f), static_cast<uint16_t>(vbat_mv + 0.5f), true };
}

static uint8_t readBatteryPercent() {
    return readBattery().percent;
}

static void publishTelemetry(bool notify_ble) {
    if (!g_char_telemetry) return;
    BatteryReading batt = readBattery();
    uint8_t flags = 0;
    if (g_mic_streaming) flags |= TELEM_FLAG_MIC_STREAMING;
    if (audio_io::isSpeakerPlaying()) flags |= TELEM_FLAG_SPK_PLAYING;
    if (batt.sensor_fitted) flags |= TELEM_FLAG_BATT_SENSOR;
    flags |= static_cast<uint8_t>((static_cast<uint8_t>(audio_io::getNoiseReduction()) & 0x03) << TELEM_FLAG_NR_SHIFT);

    DeviceTelemetryPacket pkt {
        1,
        static_cast<uint8_t>(g_ptt_mode),
        static_cast<uint8_t>(audio_io::getMicGain() * 10.0f + 0.5f),
        audio_io::getVolume(),
        static_cast<uint8_t>(buttons::getHoldThresholdMs() / 10u),
        batt.percent,
        batt.millivolts,
        g_last_mic_rms,
        flags,
        static_cast<uint8_t>(status_led::getState()),
    };
    g_char_telemetry->setValue(reinterpret_cast<const uint8_t*>(&pkt), sizeof(pkt));
    if (notify_ble && g_ble_connected) {
        g_char_telemetry->notify();
    }
}

static void updateBatteryCharacteristic() {
    if (!g_char_batt) return;
    uint8_t pct = readBatteryPercent();
    g_char_batt->setValue(&pct, 1);
    if (g_ble_connected) {
        g_char_batt->notify();
    }
}

// =============================================================================
// BLE Server & Characteristic Callbacks (NimBLE-Arduino v2.x)
// =============================================================================
class ServerCallbacks : public NimBLEServerCallbacks {
    void onConnect(NimBLEServer* pServer, NimBLEConnInfo& connInfo) override {
        g_ble_connected = true;
        g_ble_mtu       = pServer->getPeerMTU(connInfo.getConnHandle());
        // Request low-latency connection interval (15 ms = 12 * 1.25 ms, macOS minimum)
        pServer->updateConnParams(connInfo.getConnHandle(), 12, 24, 0, 400);
        status_led::setState(LED_CONNECTED);
        audio_io::playChime(CHIME_CONNECTED);
        g_telem_dirty = true;
        Serial.printf("[BLE] Connected: %s (MTU=%u)\n",
                      connInfo.getAddress().toString().c_str(), g_ble_mtu);
    }

    void onMTUChange(uint16_t MTU, NimBLEConnInfo& connInfo) override {
        g_ble_mtu = MTU;
        Serial.printf("[BLE] Negotiated MTU: %u\n", MTU);
    }

    void onDisconnect(NimBLEServer* pServer, NimBLEConnInfo& connInfo, int reason) override {
        g_ble_connected   = false;
        g_mic_streaming   = false;
        g_ptt_toggle_mode = false;
        g_host_forced_mic = false;
        audio_io::flushSpeaker();
        status_led::setState(LED_ADVERTISING);
        Serial.printf("[BLE] Disconnected (reason=%d). Restarting advertising...\n", reason);
        NimBLEDevice::startAdvertising();
    }
};

class SpeakerRxCallbacks : public NimBLECharacteristicCallbacks {
    void onWrite(NimBLECharacteristic* pChar, NimBLEConnInfo& connInfo) override {
        std::string val = pChar->getValue();
        if (val.size() <= AUDIO_PACKET_HEADER_SZ) return;

        const auto* hdr = reinterpret_cast<const AudioPacketHeader*>(val.data());
        const uint8_t* payload = reinterpret_cast<const uint8_t*>(val.data() + AUDIO_PACKET_HEADER_SZ);
        size_t payload_bytes = val.size() - AUDIO_PACKET_HEADER_SZ;
        size_t sample_count  = payload_bytes * 2;
        if (sample_count > AUDIO_FRAME_SAMPLES * 2) {
            sample_count  = AUDIO_FRAME_SAMPLES * 2;
            payload_bytes = sample_count / 2;
        }

        // Resync decoder state from packet header (loss-resilient per frame!)
        g_dec_state.reset(hdr->predictor, hdr->step_index);

        static int16_t dec_pcm[AUDIO_FRAME_SAMPLES * 2];
        adpcm::decodeBlock(payload, payload_bytes, dec_pcm, g_dec_state);
        audio_io::pushSpeakerPcm(dec_pcm, sample_count);
        g_rx_pkt_count++;
    }
};

class HostCmdCallbacks : public NimBLECharacteristicCallbacks {
    void onWrite(NimBLECharacteristic* pChar, NimBLEConnInfo& connInfo) override {
        std::string val = pChar->getValue();
        if (val.empty()) return;

        uint8_t cmd = static_cast<uint8_t>(val[0]);
        uint8_t arg = (val.size() >= 2) ? static_cast<uint8_t>(val[1]) : 0;

        switch (cmd) {
            case CMD_SET_LED:
                if (arg <= LED_ADVERTISING) {
                    status_led::setState(static_cast<LedState>(arg));
                    g_telem_dirty = true;
                }
                break;
            case CMD_SET_MIC:
                if (arg == 1) {
                    g_host_forced_mic = true;
                    startMicStream(false, BTN_ID_NONE);
                } else {
                    g_host_forced_mic = false;
                    stopMicStream(false, LED_CONNECTED, BTN_ID_NONE);
                }
                break;
            case CMD_PLAY_CHIME:
                audio_io::playChime(static_cast<ChimeId>(arg));
                break;
            case CMD_SET_VOLUME:
                audio_io::setVolume(arg);
                markConfigDirty();
                g_telem_dirty = true;
                Serial.printf("[CMD] Volume -> %u%%\n", audio_io::getVolume());
                break;
            case CMD_SPEAKER_FLUSH:
                audio_io::flushSpeaker();
                g_telem_dirty = true;
                break;
            case CMD_SET_MIC_GAIN:
                audio_io::setMicGain(static_cast<float>(arg) / 10.0f);
                markConfigDirty();
                g_telem_dirty = true;
                Serial.printf("[CMD] Mic Gain -> %.1fx\n", audio_io::getMicGain());
                break;
            case CMD_SET_PTT_MODE:
                if (arg <= PTT_MODE_TAP_TOGGLE) {
                    g_ptt_mode = static_cast<PttMode>(arg);
                    markConfigDirty();
                    g_telem_dirty = true;
                    Serial.printf("[CMD] PTT Mode -> %u\n", arg);
                }
                break;
            case CMD_SET_HOLD_MS:
                buttons::setHoldThresholdMs(static_cast<uint16_t>(arg) * 10u);
                markConfigDirty();
                g_telem_dirty = true;
                Serial.printf("[CMD] Hold Threshold -> %ums\n", buttons::getHoldThresholdMs());
                break;
            case CMD_SET_NOISE_REDUCTION:
                if (arg <= NR_STRONG) {
                    audio_io::setNoiseReduction(static_cast<NoiseReductionMode>(arg));
                    markConfigDirty();
                    g_telem_dirty = true;
                    Serial.printf("[CMD] Noise Reduction -> %u\n", arg);
                }
                break;
            default:
                break;
        }
    }
};

// =============================================================================
// Button Handler (Mirrors AGVoice macOS Hybrid 300ms Hotkey Semantics)
// =============================================================================
static void onButtonEvent(EventType evt, ButtonId btn, uint16_t duration_ms) {
    Serial.printf("[BTN] btn=%u evt=0x%02X dur=%ums\n", btn, evt, duration_ms);
    sendControlEvent(evt, btn, duration_ms);

    if (btn == BTN_ID_PTT) {
        const PttMode mode = g_ptt_mode;
        if (mode == PTT_MODE_HOLD_ONLY) {
            if (evt == EVT_BTN_DOWN) {
                g_ptt_toggle_mode = false;
                startMicStream(true);
            } else if ((evt == EVT_BTN_UP_TAP || evt == EVT_BTN_UP_HOLD) && g_mic_streaming && !g_host_forced_mic) {
                stopMicStream(true, LED_TRANSCRIBING);
            }
        } else if (mode == PTT_MODE_TAP_TOGGLE) {
            if (evt == EVT_BTN_DOWN) {
                if (g_mic_streaming) {
                    stopMicStream(true, LED_TRANSCRIBING);
                } else {
                    g_ptt_toggle_mode = true;
                    startMicStream(true);
                }
            }
        } else {
            // PTT_MODE_HYBRID: Hold >= threshold = PTT, Tap < threshold = Toggle
            if (evt == EVT_BTN_DOWN) {
                if (g_ptt_toggle_mode && g_mic_streaming) {
                    stopMicStream(true, LED_TRANSCRIBING);
                } else {
                    g_ptt_toggle_mode = false;
                    startMicStream(true);
                }
            } else if (evt == EVT_BTN_UP_TAP) {
                if (g_mic_streaming && !g_host_forced_mic) {
                    g_ptt_toggle_mode = true;
                    Serial.println("[PTT] Latched in TOGGLE mode (tap PTT or Cancel to stop)");
                }
            } else if (evt == EVT_BTN_UP_HOLD) {
                if (g_mic_streaming) {
                    stopMicStream(true, LED_TRANSCRIBING);
                }
            }
        }
    } else if (btn == BTN_ID_PIN) {
        if (evt == EVT_BTN_UP_TAP) {
            audio_io::playChime(CHIME_SENT);
        } else if (evt == EVT_BTN_HOLD_TICK) {
            audio_io::playChime(CHIME_START);
        }
    } else if (btn == BTN_ID_CANCEL) {
        if (evt == EVT_BTN_UP_TAP) {
            audio_io::flushSpeaker();
            if (g_mic_streaming) {
                stopMicStream(false, LED_CONNECTED);
            }
            audio_io::playChime(CHIME_CANCEL);
        } else if (evt == EVT_BTN_HOLD_TICK) {
            // Cycle mode feedback chime (Smart / Verbatim / Formal on host)
            audio_io::playChime(CHIME_CONNECTED);
        }
    }
}

// =============================================================================
// Dedicated Audio FreeRTOS Tasks
// =============================================================================
static void micTask(void* /*arg*/) {
    static int16_t pcm_buf[AUDIO_FRAME_SAMPLES];
    static uint8_t pkt_buf[AUDIO_PACKET_BYTES];

    for (;;) {
        uint16_t rms = audio_io::readMicFrame(pcm_buf);
        g_last_mic_rms = rms;

        if (g_mic_streaming && g_ble_connected && g_char_mic) {
            auto* hdr = reinterpret_cast<AudioPacketHeader*>(pkt_buf);
            hdr->seq        = g_tx_seq++;
            hdr->predictor  = static_cast<int16_t>(g_enc_state.predictor);
            hdr->step_index = static_cast<uint8_t>(g_enc_state.step_index);
            hdr->flags      = g_stream_start_fl ? AUDIO_FLAG_START : 0;
            g_stream_start_fl = false;

            adpcm::encodeBlock(pcm_buf, AUDIO_FRAME_SAMPLES, pkt_buf + AUDIO_PACKET_HEADER_SZ, g_enc_state);

            g_char_mic->setValue(pkt_buf, sizeof(pkt_buf));
            g_char_mic->notify();
            g_tx_pkt_count++;
        }
    }
}

static void speakerTask(void* /*arg*/) {
    for (;;) {
        audio_io::pumpSpeakerTaskStep();
    }
}

// =============================================================================
// BLE Init
// =============================================================================
static void initBLE() {
    NimBLEDevice::init(BLE_DEVICE_NAME);
    NimBLEDevice::setMTU(256);
    NimBLEDevice::setPower(ESP_PWR_LVL_P9); // Strong reliable BLE range

    g_server = NimBLEDevice::createServer();
    g_server->setCallbacks(new ServerCallbacks());

    // 1. Custom AGVoice Remote Service
    NimBLEService* pSvc = g_server->createService(UUID_SERVICE);

    g_char_mic = pSvc->createCharacteristic(
        UUID_CHAR_MIC_TX,
        NIMBLE_PROPERTY::NOTIFY
    );

    g_char_spk = pSvc->createCharacteristic(
        UUID_CHAR_SPK_RX,
        NIMBLE_PROPERTY::WRITE_NR
    );
    g_char_spk->setCallbacks(new SpeakerRxCallbacks());

    g_char_events = pSvc->createCharacteristic(
        UUID_CHAR_EVENTS,
        NIMBLE_PROPERTY::NOTIFY
    );

    g_char_cmd = pSvc->createCharacteristic(
        UUID_CHAR_CMD,
        NIMBLE_PROPERTY::WRITE | NIMBLE_PROPERTY::WRITE_NR
    );
    g_char_cmd->setCallbacks(new HostCmdCallbacks());

    g_char_telemetry = pSvc->createCharacteristic(
        UUID_CHAR_TELEMETRY,
        NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::NOTIFY
    );
    publishTelemetry(false);

    pSvc->start();

    // 2. Standard BLE Battery Service (0x180F / 0x2A19)
    NimBLEService* pBattSvc = g_server->createService(UUID_SVC_BATTERY);
    g_char_batt = pBattSvc->createCharacteristic(
        UUID_CHAR_BATT_LEVEL,
        NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::NOTIFY
    );
    uint8_t init_batt = readBatteryPercent();
    g_char_batt->setValue(&init_batt, 1);
    pBattSvc->start();

    // 3. Advertising
    NimBLEAdvertising* pAdv = NimBLEDevice::getAdvertising();
    pAdv->setName(BLE_DEVICE_NAME);
    pAdv->addServiceUUID(UUID_SERVICE);
    pAdv->addServiceUUID(NimBLEUUID(UUID_SVC_BATTERY));
    pAdv->enableScanResponse(true);
    pAdv->start();

    Serial.printf("[BLE] Advertising as '%s' (Service %s)\n", BLE_DEVICE_NAME, UUID_SERVICE);
}

// =============================================================================
// Setup & Main Loop
// =============================================================================
static void printStatus() {
    Serial.println("\n=== AGVoice Remote Status ===");
    Serial.printf("  BLE      : %s | MTU: %u\n", g_ble_connected ? "CONNECTED" : "ADVERTISING", g_ble_mtu);
    Serial.printf("  Mic      : %s | RMS: %u | Gain: %.1fx | TX pkts: %lu\n",
                  g_mic_streaming ? "STREAMING" : "IDLE", g_last_mic_rms, audio_io::getMicGain(),
                  static_cast<unsigned long>(g_tx_pkt_count));
    Serial.printf("  Speaker  : Vol: %u%% | RX pkts: %lu\n",
                  audio_io::getVolume(), static_cast<unsigned long>(g_rx_pkt_count));
    Serial.printf("  Buttons  : PTT=%d PIN=%d CANCEL=%d | PTT Mode=%u | Hold=%ums\n",
                  buttons::isPressed(BTN_ID_PTT), buttons::isPressed(BTN_ID_PIN), buttons::isPressed(BTN_ID_CANCEL),
                  static_cast<unsigned>(g_ptt_mode), buttons::getHoldThresholdMs());
    Serial.printf("  Battery  : %u%% | Heap: %u B | PSRAM: %u B\n",
                  readBatteryPercent(), ESP.getFreeHeap(), ESP.getFreePsram());
    Serial.println("  Debug    : [s]=Status [t]=Chime [+/-]=MicGain [m]=ToggleMic");
    Serial.println("=============================\n");
}

void setup() {
    Serial.begin(115200);
    delay(400);

    analogReadResolution(12);
    status_led::begin();
    status_led::setState(LED_ADVERTISING);

    Serial.println("\n==========================================");
    Serial.println("  AGVoice Remote — BLE Voice Firmware v1.1");
    Serial.println("==========================================");

    loadConfigFromNVS();

    if (!audio_io::begin()) {
        Serial.println("[ERR] Audio I2S init failed!");
        status_led::setState(LED_ERROR);
        while (true) {
            status_led::update();
            delay(20);
        }
    }
    Serial.println("[AUDIO] INMP441 (I2S0) + GY-PCM5102 64xFs (I2S1) ready");

    buttons::begin(onButtonEvent);
    initBLE();

    // Launch real-time audio tasks on Core 1 (BLE controller runs on Core 0)
    xTaskCreatePinnedToCore(micTask,     "micTask",     4096, nullptr, 5, nullptr, 1);
    xTaskCreatePinnedToCore(speakerTask, "speakerTask", 4096, nullptr, 4, nullptr, 1);

    audio_io::playChime(CHIME_CONNECTED);
    printStatus();
}

void loop() {
    buttons::poll();
    flushConfigToNVSIfNeeded();

    // Show speaking animation automatically when BLE audio is actively arriving
    if (audio_io::isSpeakerPlaying() && !g_mic_streaming) {
        status_led::setState(LED_SPEAKING);
    } else if (status_led::getState() == LED_SPEAKING && !audio_io::isSpeakerPlaying()) {
        status_led::setState(g_ble_connected ? LED_CONNECTED : LED_ADVERTISING);
    }
    status_led::update(g_last_mic_rms);

    // Update BLE Battery Level every 15s & Live Telemetry (250ms while active, 3s idle, or immediate on change)
    static uint32_t last_batt_ms  = 0;
    static uint32_t last_telem_ms = 0;
    uint32_t now_ms = millis();
    if (now_ms - last_batt_ms >= 15000) {
        last_batt_ms = now_ms;
        updateBatteryCharacteristic();
    }
    uint32_t telem_interval = (g_mic_streaming || audio_io::isSpeakerPlaying()) ? 250 : 3000;
    if (g_telem_dirty || (now_ms - last_telem_ms >= telem_interval)) {
        g_telem_dirty = false;
        last_telem_ms = now_ms;
        publishTelemetry(true);
    }

    // Optional USB Serial debug shortcuts
    while (Serial.available() > 0) {
        char c = static_cast<char>(Serial.read());
        if (c == 's' || c == 'S') printStatus();
        else if (c == 't' || c == 'T') audio_io::playChime(CHIME_SENT);
        else if (c == '+' || c == '=') {
            audio_io::setMicGain(audio_io::getMicGain() + 1.0f);
            Serial.printf("[GAIN] %.1fx\n", audio_io::getMicGain());
        } else if (c == '-' || c == '_') {
            audio_io::setMicGain(audio_io::getMicGain() - 1.0f);
            Serial.printf("[GAIN] %.1fx\n", audio_io::getMicGain());
        } else if (c == 'm' || c == 'M') {
            if (g_mic_streaming) stopMicStream(true, LED_CONNECTED);
            else startMicStream(true);
        }
    }

    delay(5);
}
