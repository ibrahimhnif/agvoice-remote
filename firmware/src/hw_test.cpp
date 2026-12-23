// =============================================================================
// AGVoice Remote — Bench Test Firmware (INMP441 Mic + GY-PCM5102 DAC + RGB LED)
// =============================================================================
// Pinout (matches docs/WIRING.md & include/config.h):
//   INMP441 (I2S0 RX): SCK=GPIO4, WS=GPIO5, SD=GPIO6, L/R=GND, VDD=3V3
//   GY-PCM5102 (I2S1 TX): BCK=GPIO7, LCK=GPIO8, DIN=GPIO9, SCK=GND, VIN=5V
//   Onboard RGB LED: GPIO48
//   Optional Battery ADC: GPIO1 (10K/10K voltage divider)
//
// Serial commands (115200 baud):
//   t : Play stereo test tones (Left 440Hz -> Right 660Hz -> Chord)
//   f : Test DAC at 44.1 kHz (bypasses any 16 kHz PLL quirk)
//   x : Swap DAC LCK (GPIO8) <-> DIN (GPIO9) live (no resoldering!)
//   m : Toggle DAC I2S format (Philips <-> MSB/Left-Justified)
//   l : Toggle live Mic -> Headset loopback (default: ON)
//   r : Record 3 seconds from INMP441 -> Play back on GY-PCM5102
//   + / - : Increase / decrease mic digital gain (1x .. 16x)
//   v : Toggle live Serial VU meter
//   s : Print hardware & battery status
// =============================================================================

#include <Arduino.h>
#include <driver/i2s_std.h>
#include <math.h>
#include "config.h"

static i2s_chan_handle_t rx_chan = nullptr;
static i2s_chan_handle_t tx_chan = nullptr;

static bool  g_loopback_on  = true;
static bool  g_vu_meter_on  = true;
static bool  g_dac_swap_ld  = false; // Swap GPIO8 (LCK) <-> GPIO9 (DIN)
static bool  g_dac_msb_fmt  = false; // false = Philips I2S (FMT=L), true = MSB/Left-Justified (FMT=H)
static uint32_t g_dac_rate  = AUDIO_SAMPLE_RATE;
static float g_mic_gain     = 6.0f;
static float g_dac_volume   = 0.55f; // Comfortable earphone level

// Simple 1st-order DC-blocking high-pass filter state for INMP441
static float g_dc_x1 = 0.0f;
static float g_dc_y1 = 0.0f;

// 3-second recording buffer @ 16 kHz mono (48,000 samples = 96 KB)
static constexpr size_t REC_SECONDS = 3;
static constexpr size_t REC_SAMPLES = AUDIO_SAMPLE_RATE * REC_SECONDS;
static int16_t* g_rec_buf = nullptr;

// Frame buffers (20 ms = 320 samples)
static int32_t g_i2s_rx_raw[AUDIO_FRAME_SAMPLES];
static int16_t g_mic_pcm[AUDIO_FRAME_SAMPLES];
// 32-bit stereo slots -> 64*Fs BCK (1.024 MHz @ 16 kHz), REQUIRED by PCM5102A internal PLL!
static int32_t g_dac_stereo[AUDIO_FRAME_SAMPLES * 2];

static void setLed(uint8_t r, uint8_t g, uint8_t b) {
    rgbLedWrite(PIN_STATUS_LED, r, g, b);
}

static bool initMicI2S() {
    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    chan_cfg.dma_desc_num  = 6;
    chan_cfg.dma_frame_num = AUDIO_FRAME_SAMPLES;
    if (i2s_new_channel(&chan_cfg, nullptr, &rx_chan) != ESP_OK) {
        return false;
    }

    i2s_std_config_t std_cfg = {
        .clk_cfg  = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_SAMPLE_RATE),
        // INMP441 outputs 24-bit signed left-aligned inside a 32-bit I2S slot (L/R tied to GND = LEFT)
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO),
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = static_cast<gpio_num_t>(PIN_MIC_SCK),
            .ws   = static_cast<gpio_num_t>(PIN_MIC_WS),
            .dout = I2S_GPIO_UNUSED,
            .din  = static_cast<gpio_num_t>(PIN_MIC_SD),
            .invert_flags = { false, false, false },
        },
    };
    std_cfg.slot_cfg.slot_mask = I2S_STD_SLOT_LEFT;

    if (i2s_channel_init_std_mode(rx_chan, &std_cfg) != ESP_OK) {
        return false;
    }
    return i2s_channel_enable(rx_chan) == ESP_OK;
}

static bool initDacI2S(uint32_t sample_rate = AUDIO_SAMPLE_RATE) {
    if (tx_chan != nullptr) {
        i2s_channel_disable(tx_chan);
        i2s_del_channel(tx_chan);
        tx_chan = nullptr;
    }
    g_dac_rate = sample_rate;

    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_1, I2S_ROLE_MASTER);
    chan_cfg.dma_desc_num  = 6;
    chan_cfg.dma_frame_num = AUDIO_FRAME_SAMPLES;
    chan_cfg.auto_clear    = true; // Output silence automatically on underrun (no buzzing!)
    if (i2s_new_channel(&chan_cfg, &tx_chan, nullptr) != ESP_OK) {
        return false;
    }

    int pin_lck = g_dac_swap_ld ? PIN_DAC_DIN : PIN_DAC_LCK;
    int pin_din = g_dac_swap_ld ? PIN_DAC_LCK : PIN_DAC_DIN;

    i2s_std_slot_config_t slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_STEREO);
    if (g_dac_msb_fmt) {
        slot_cfg = I2S_STD_MSB_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_STEREO);
    }

    i2s_std_config_t std_cfg = {
        .clk_cfg  = I2S_STD_CLK_DEFAULT_CONFIG(sample_rate),
        // CRITICAL (TI PCM5102A datasheet Table 5): At 16 kHz with internal PLL (SCK=GND),
        // 32*Fs BCK (16-bit stereo = 512 kHz) is UNSUPPORTED and triggers automatic mute!
        // Using 32-bit stereo slots produces 64*Fs BCK (1.024 MHz), which locks the PLL cleanly.
        .slot_cfg = slot_cfg,
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED, // GY-PCM5102 SCK tied to GND (internal PLL from BCK)
            .bclk = static_cast<gpio_num_t>(PIN_DAC_BCK),
            .ws   = static_cast<gpio_num_t>(pin_lck),
            .dout = static_cast<gpio_num_t>(pin_din),
            .din  = I2S_GPIO_UNUSED,
            .invert_flags = { false, false, false },
        },
    };

    if (i2s_channel_init_std_mode(tx_chan, &std_cfg) != ESP_OK) {
        return false;
    }
    return i2s_channel_enable(tx_chan) == ESP_OK;
}

// Plays a clean sine tone with smooth fade-in/out (channel: 0=Both, 1=Left, 2=Right)
static void playTone(float freq_hz, uint32_t duration_ms, uint8_t channel = 0, float amp = 0.28f) {
    const size_t total_samples = (g_dac_rate * duration_ms) / 1000;
    const size_t fade_samples  = g_dac_rate / 100; // 10 ms anti-pop ramp
    const float  phase_inc     = 2.0f * PI * freq_hz / static_cast<float>(g_dac_rate);

    size_t sent = 0;
    while (sent < total_samples) {
        size_t chunk = min(static_cast<size_t>(AUDIO_FRAME_SAMPLES), total_samples - sent);
        for (size_t i = 0; i < chunk; ++i) {
            size_t idx = sent + i;
            float env = 1.0f;
            if (idx < fade_samples) {
                env = static_cast<float>(idx) / static_cast<float>(fade_samples);
            } else if (idx > total_samples - fade_samples) {
                env = static_cast<float>(total_samples - idx) / static_cast<float>(fade_samples);
            }
            int16_t s = static_cast<int16_t>(sinf(phase_inc * idx) * env * amp * g_dac_volume * 32767.0f);
            int32_t s32 = static_cast<int32_t>(s) << 16;
            g_dac_stereo[i * 2]     = (channel == 2) ? 0 : s32; // Left
            g_dac_stereo[i * 2 + 1] = (channel == 1) ? 0 : s32; // Right
        }
        size_t bytes_written = 0;
        i2s_channel_write(tx_chan, g_dac_stereo, chunk * 2 * sizeof(int32_t), &bytes_written, portMAX_DELAY);
        sent += chunk;
    }
}

static void writeSilence(uint32_t duration_ms) {
    memset(g_dac_stereo, 0, sizeof(g_dac_stereo));
    size_t frames = (duration_ms + 19) / 20;
    for (size_t f = 0; f < frames; ++f) {
        size_t written = 0;
        i2s_channel_write(tx_chan, g_dac_stereo, sizeof(g_dac_stereo), &written, portMAX_DELAY);
    }
}

static void playStereoTestSequence() {
    Serial.println("\n[DAC TEST] Playing Left (440Hz) -> Right (660Hz) -> Stereo Chime (C5-E5-G5)...");
    setLed(0, 0, 40);
    playTone(440.0f, 300, 1); // Left ear
    writeSilence(100);
    setLed(40, 0, 40);
    playTone(660.0f, 300, 2); // Right ear
    writeSilence(120);
    setLed(0, 40, 20);
    playTone(523.25f, 140, 0); // C5
    playTone(659.25f, 140, 0); // E5
    playTone(783.99f, 240, 0); // G5
    writeSilence(60);
    Serial.println("[DAC TEST] Done!");
}

// Reads one 20ms frame from INMP441 into g_mic_pcm and returns RMS level
static uint16_t readMicFrame() {
    size_t bytes_read = 0;
    esp_err_t err = i2s_channel_read(rx_chan, g_i2s_rx_raw, sizeof(g_i2s_rx_raw), &bytes_read, pdMS_TO_TICKS(100));
    if (err != ESP_OK || bytes_read == 0) {
        memset(g_mic_pcm, 0, sizeof(g_mic_pcm));
        return 0;
    }

    size_t count = bytes_read / sizeof(int32_t);
    double sum_sq = 0.0;
    for (size_t i = 0; i < count; ++i) {
        // INMP441 24-bit signed sample sits in upper 24 bits of 32-bit slot; shift >> 14 gives clean 16-bit range
        float x = static_cast<float>(g_i2s_rx_raw[i] >> 14);
        // High-pass DC blocker (R = 0.995 -> ~12 Hz cutoff @ 16 kHz)
        float y = x - g_dc_x1 + 0.995f * g_dc_y1;
        g_dc_x1 = x;
        g_dc_y1 = y;

        float scaled = y * g_mic_gain;
        if (scaled > 32767.0f) scaled = 32767.0f;
        else if (scaled < -32768.0f) scaled = -32768.0f;

        int16_t s = static_cast<int16_t>(scaled);
        g_mic_pcm[i] = s;
        sum_sq += static_cast<double>(s) * static_cast<double>(s);
    }
    return static_cast<uint16_t>(sqrt(sum_sq / static_cast<double>(count)));
}

static void recordAndPlayback3s() {
    if (!g_rec_buf) {
        Serial.println("[REC] Buffer allocation failed!");
        return;
    }

    Serial.println("\n[REC] Recording 3 seconds... SPEAK INTO INMP441 NOW!");
    playTone(880.0f, 100, 0, 0.22f); // Start beep
    writeSilence(40);
    setLed(60, 8, 0); // Red = Recording

    size_t recorded = 0;
    while (recorded < REC_SAMPLES) {
        readMicFrame();
        size_t chunk = min(static_cast<size_t>(AUDIO_FRAME_SAMPLES), REC_SAMPLES - recorded);
        memcpy(g_rec_buf + recorded, g_mic_pcm, chunk * sizeof(int16_t));
        recorded += chunk;
    }

    Serial.println("[REC] Recording done! Playing back through GY-PCM5102...");
    playTone(587.33f, 100, 0, 0.22f); // Stop beep
    writeSilence(150);
    setLed(0, 50, 20); // Green = Playback

    size_t played = 0;
    while (played < REC_SAMPLES) {
        size_t chunk = min(static_cast<size_t>(AUDIO_FRAME_SAMPLES), REC_SAMPLES - played);
        for (size_t i = 0; i < chunk; ++i) {
            int32_t s32 = static_cast<int32_t>(static_cast<int16_t>(g_rec_buf[played + i] * g_dac_volume)) << 16;
            g_dac_stereo[i * 2]     = s32;
            g_dac_stereo[i * 2 + 1] = s32;
        }
        size_t written = 0;
        i2s_channel_write(tx_chan, g_dac_stereo, chunk * 2 * sizeof(int32_t), &written, portMAX_DELAY);
        played += chunk;
    }
    writeSilence(60);
    Serial.println("[REC] Playback finished!\n");
}

static void printStatus() {
    uint32_t mv_adc = analogReadMilliVolts(PIN_BATT_ADC);
    float vbat_est = (mv_adc * 2.0f) / 1000.0f; // 10K/10K divider = 2x
    Serial.println("\n=== AGVoice Remote Hardware Status ===");
    Serial.printf("  Free Heap  : %u bytes | PSRAM: %u bytes\n", ESP.getFreeHeap(), ESP.getFreePsram());
    Serial.printf("  Loopback   : %s | VU Meter: %s\n", g_loopback_on ? "ON" : "OFF", g_vu_meter_on ? "ON" : "OFF");
    Serial.printf("  Mic Gain   : %.1fx | DAC Vol: %.0f%%\n", g_mic_gain, g_dac_volume * 100.0f);
    Serial.printf("  DAC Config : %u Hz | BCK=GPIO%d LCK=GPIO%d DIN=GPIO%d | Fmt=%s\n",
                  g_dac_rate, PIN_DAC_BCK,
                  g_dac_swap_ld ? PIN_DAC_DIN : PIN_DAC_LCK,
                  g_dac_swap_ld ? PIN_DAC_LCK : PIN_DAC_DIN,
                  g_dac_msb_fmt ? "MSB" : "Philips");
    Serial.printf("  GPIO1 ADC  : %u mV (est VBAT: %.2f V if 10K/10K divider fitted)\n", mv_adc, vbat_est);
    Serial.println("  Commands   : [t]=Tone [f]=44.1kHzTest [x]=SwapLCK/DIN [m]=Fmt [l]=Loopback [r]=Rec3s [+/-]=Gain [v]=VU [s]=Status");
    Serial.println("======================================\n");
}

void setup() {
    Serial.begin(115200);
    delay(800); // Give USB-CDC a moment to enumerate

    analogReadResolution(12);
    setLed(30, 20, 0); // Amber = booting

    Serial.println("\n================================================");
    Serial.println("  AGVoice Remote — Mic & DAC Hardware Bench Test");
    Serial.println("================================================");

    bool mic_ok = initMicI2S();
    bool dac_ok = initDacI2S();
    Serial.printf("  INMP441 Mic (I2S0 RX, GPIO 4/5/6)  : %s\n", mic_ok ? "OK" : "FAILED!");
    Serial.printf("  GY-PCM5102  (I2S1 TX, GPIO 7/8/9)  : %s\n", dac_ok ? "OK" : "FAILED!");

    // Allocate 3-second record buffer (uses PSRAM if present, else internal heap)
    g_rec_buf = static_cast<int16_t*>(ps_malloc(REC_SAMPLES * sizeof(int16_t)));
    if (!g_rec_buf) {
        g_rec_buf = static_cast<int16_t*>(malloc(REC_SAMPLES * sizeof(int16_t)));
    }

    if (!mic_ok || !dac_ok) {
        setLed(80, 0, 0);
        Serial.println("ERROR: I2S init failed! Check pin definitions.");
        while (true) delay(1000);
    }

    playStereoTestSequence();
    printStatus();
}

void loop() {
    // 1. Handle Serial commands
    while (Serial.available() > 0) {
        char c = static_cast<char>(Serial.read());
        switch (c) {
            case 't':
            case 'T':
                playStereoTestSequence();
                break;
            case 'f':
            case 'F':
                Serial.println("\n[DAC 44.1kHz] Switching DAC to 44100 Hz (32-bit stereo) for tone test...");
                initDacI2S(44100);
                playStereoTestSequence();
                initDacI2S(AUDIO_SAMPLE_RATE);
                Serial.println("[DAC 44.1kHz] Restored to 16000 Hz.");
                break;
            case 'x':
            case 'X':
                g_dac_swap_ld = !g_dac_swap_ld;
                initDacI2S(AUDIO_SAMPLE_RATE);
                Serial.printf("\n[DAC PINS] BCK=GPIO%d, LCK=GPIO%d, DIN=GPIO%d\n",
                              PIN_DAC_BCK,
                              g_dac_swap_ld ? PIN_DAC_DIN : PIN_DAC_LCK,
                              g_dac_swap_ld ? PIN_DAC_LCK : PIN_DAC_DIN);
                playStereoTestSequence();
                break;
            case 'm':
            case 'M':
                g_dac_msb_fmt = !g_dac_msb_fmt;
                initDacI2S(AUDIO_SAMPLE_RATE);
                Serial.printf("\n[DAC FMT] Switched to %s\n", g_dac_msb_fmt ? "MSB / Left-Justified" : "Philips I2S");
                playStereoTestSequence();
                break;
            case 'l':
            case 'L':
                g_loopback_on = !g_loopback_on;
                Serial.printf("\n[MODE] Live Mic -> Headset Loopback: %s\n", g_loopback_on ? "ON" : "OFF");
                if (!g_loopback_on) writeSilence(40);
                break;
            case 'r':
            case 'R':
                recordAndPlayback3s();
                break;
            case '+':
            case '=':
                g_mic_gain = min(16.0f, g_mic_gain + 1.0f);
                Serial.printf("\n[GAIN] Mic Gain: %.1fx\n", g_mic_gain);
                break;
            case '-':
            case '_':
                g_mic_gain = max(1.0f, g_mic_gain - 1.0f);
                Serial.printf("\n[GAIN] Mic Gain: %.1fx\n", g_mic_gain);
                break;
            case 'v':
            case 'V':
                g_vu_meter_on = !g_vu_meter_on;
                Serial.printf("\n[VU] Serial VU meter: %s\n", g_vu_meter_on ? "ON" : "OFF");
                break;
            case 's':
            case 'S':
            case '?':
                printStatus();
                break;
            default:
                break;
        }
    }

    // 2. Read 20ms audio frame from INMP441
    uint16_t rms = readMicFrame();

    // 3. If loopback is enabled, push straight to GY-PCM5102 stereo DAC (32-bit slots = 64*Fs)
    if (g_loopback_on) {
        for (size_t i = 0; i < AUDIO_FRAME_SAMPLES; ++i) {
            int32_t s32 = static_cast<int32_t>(static_cast<int16_t>(g_mic_pcm[i] * g_dac_volume)) << 16;
            g_dac_stereo[i * 2]     = s32;
            g_dac_stereo[i * 2 + 1] = s32;
        }
        size_t written = 0;
        i2s_channel_write(tx_chan, g_dac_stereo, sizeof(g_dac_stereo), &written, pdMS_TO_TICKS(50));
    }

    // 4. Visual RGB LED meter (cyan idle -> bright green/orange with voice!)
    static uint32_t last_ui_ms = 0;
    uint32_t now = millis();
    if (now - last_ui_ms >= 80) {
        last_ui_ms = now;
        uint8_t level = static_cast<uint8_t>(min(255UL, static_cast<unsigned long>(rms) / 28UL));
        if (level < 8) {
            setLed(0, 6, 14); // Soft cyan idle
        } else if (level < 160) {
            setLed(0, max<uint8_t>(10, level / 2), 6); // Green voice activity
        } else {
            setLed(min<uint8_t>(90, level / 2), 18, 0); // Loud / near clip orange-red
        }

        if (g_vu_meter_on) {
            int bars = min(24, static_cast<int>(rms / 250));
            Serial.printf("\rMIC RMS: %5u [", rms);
            for (int b = 0; b < 24; ++b) {
                Serial.print(b < bars ? '#' : '.');
            }
            Serial.printf("] %s  ", g_loopback_on ? "LOOPBACK:ON " : "LOOPBACK:OFF");
        }
    }
}
