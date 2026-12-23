#include "audio_io.h"
#include <driver/i2s_std.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <math.h>
#include <string.h>

namespace audio_io {

static i2s_chan_handle_t s_rx_chan = nullptr;
static i2s_chan_handle_t s_tx_chan = nullptr;

static float              s_mic_gain  = MIC_DIGITAL_GAIN;
static uint8_t            s_vol_pct   = 70;
static NoiseReductionMode s_nr_mode   = NR_STANDARD;

// 1st-order DC blocker (used when NR_OFF)
static float   s_dc_x1     = 0.0f;
static float   s_dc_y1     = 0.0f;

// 2nd-order Butterworth 100 Hz High-Pass Filter state (Fs = 16 kHz)
static float   s_hpf_x1    = 0.0f;
static float   s_hpf_x2    = 0.0f;
static float   s_hpf_y1    = 0.0f;
static float   s_hpf_y2    = 0.0f;

// Adaptive noise-floor estimator (1s minimum-statistics) & smooth soft-gate envelope
static float    s_noise_floor = 180.0f;
static bool     s_noise_init  = false;
static float    s_win_min_rms = 32767.0f;
static uint16_t s_win_frames  = 0;
static float    s_gate_gain   = 1.0f;
static float    s_mic_work[AUDIO_FRAME_SAMPLES];

static int32_t s_rx_raw[AUDIO_FRAME_SAMPLES];
// 32-bit stereo slots = 64*Fs BCK (1.024 MHz @ 16 kHz), REQUIRED for PCM5102A internal PLL!
static int32_t s_tx_stereo[AUDIO_FRAME_SAMPLES * 2];
static int16_t s_tx_mono[AUDIO_FRAME_SAMPLES];

// Ring buffer for incoming BLE speaker audio: 16384 samples = 1.024 s @ 16 kHz (smooth TTS streaming)
static constexpr size_t SPK_RING_CAP = 16384;
static int16_t  s_ring[SPK_RING_CAP];
static volatile size_t s_ring_head = 0;
static volatile size_t s_ring_tail = 0;
static portMUX_TYPE    s_ring_mux  = portMUX_INITIALIZER_UNLOCKED;

static volatile uint8_t  s_pending_chime = CHIME_NONE;
static volatile uint32_t s_last_audio_ms = 0;

static size_t ringAvailableLocked() {
    return (s_ring_head - s_ring_tail) & (SPK_RING_CAP - 1);
}

static size_t ringFreeLocked() {
    return (SPK_RING_CAP - 1) - ringAvailableLocked();
}

bool begin() {
    // 1. INMP441 Mic on I2S_NUM_0 RX
    {
        i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
        chan_cfg.dma_desc_num  = 6;
        chan_cfg.dma_frame_num = AUDIO_FRAME_SAMPLES;
        if (i2s_new_channel(&chan_cfg, nullptr, &s_rx_chan) != ESP_OK) return false;

        i2s_std_config_t std_cfg = {
            .clk_cfg  = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_SAMPLE_RATE),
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

        if (i2s_channel_init_std_mode(s_rx_chan, &std_cfg) != ESP_OK) return false;
        if (i2s_channel_enable(s_rx_chan) != ESP_OK) return false;
    }

    // 2. GY-PCM5102 DAC on I2S_NUM_1 TX (32-bit stereo = 64*Fs BCK so internal PLL locks @ 16 kHz)
    {
        i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_1, I2S_ROLE_MASTER);
        chan_cfg.dma_desc_num  = 6;
        chan_cfg.dma_frame_num = AUDIO_FRAME_SAMPLES;
        chan_cfg.auto_clear    = true;
        if (i2s_new_channel(&chan_cfg, &s_tx_chan, nullptr) != ESP_OK) return false;

        i2s_std_config_t std_cfg = {
            .clk_cfg  = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_SAMPLE_RATE),
            .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_STEREO),
            .gpio_cfg = {
                .mclk = I2S_GPIO_UNUSED,
                .bclk = static_cast<gpio_num_t>(PIN_DAC_BCK),
                .ws   = static_cast<gpio_num_t>(PIN_DAC_LCK),
                .dout = static_cast<gpio_num_t>(PIN_DAC_DIN),
                .din  = I2S_GPIO_UNUSED,
                .invert_flags = { false, false, false },
            },
        };

        if (i2s_channel_init_std_mode(s_tx_chan, &std_cfg) != ESP_OK) return false;
        if (i2s_channel_enable(s_tx_chan) != ESP_OK) return false;
    }

    return true;
}

uint16_t readMicFrame(int16_t* pcm_out) {
    size_t bytes_read = 0;
    esp_err_t err = i2s_channel_read(s_rx_chan, s_rx_raw, sizeof(s_rx_raw), &bytes_read, pdMS_TO_TICKS(100));
    if (err != ESP_OK || bytes_read == 0) {
        memset(pcm_out, 0, AUDIO_FRAME_SAMPLES * sizeof(int16_t));
        return 0;
    }

    size_t count = bytes_read / sizeof(int32_t);
    if (count > AUDIO_FRAME_SAMPLES) count = AUDIO_FRAME_SAMPLES;

    const NoiseReductionMode nr = s_nr_mode;
    const float gain = s_mic_gain;

    // 1. Pre-filter (100Hz 2nd-order Butterworth HPF when NR active, else 12Hz DC blocker) + digital gain
    double pre_sum_sq = 0.0;
    for (size_t i = 0; i < count; ++i) {
        float x = static_cast<float>(s_rx_raw[i] >> 14);
        float y = 0.0f;
        if (nr == NR_OFF) {
            y = x - s_dc_x1 + 0.995f * s_dc_y1;
            s_dc_x1 = x;
            s_dc_y1 = y;
        } else {
            // 100 Hz 2nd-order Butterworth HPF @ 16 kHz (removes 50/60Hz hum, case handling thumps, breath rumble)
            static constexpr float b0 =  0.9726139f;
            static constexpr float b1 = -1.9452278f;
            static constexpr float b2 =  0.9726139f;
            static constexpr float a1 = -1.9444777f;
            static constexpr float a2 =  0.9459779f;
            y = b0 * x + b1 * s_hpf_x1 + b2 * s_hpf_x2 - a1 * s_hpf_y1 - a2 * s_hpf_y2;
            s_hpf_x2 = s_hpf_x1;
            s_hpf_x1 = x;
            s_hpf_y2 = s_hpf_y1;
            s_hpf_y1 = y;
        }
        float scaled = y * gain;
        s_mic_work[i] = scaled;
        pre_sum_sq += static_cast<double>(scaled) * static_cast<double>(scaled);
    }

    // 2. Adaptive noise-floor tracker (minimum-statistics over 1s windows so it tracks ANY room/gain level!)
    float target_gate = 1.0f;
    if (nr != NR_OFF && count > 0) {
        float frame_rms = static_cast<float>(sqrt(pre_sum_sq / static_cast<double>(count)));
        if (!s_noise_init) {
            s_noise_floor = min(max(frame_rms, 40.0f), 2500.0f);
            s_noise_init  = true;
        }
        if (frame_rms < s_noise_floor) {
            s_noise_floor = 0.85f * s_noise_floor + 0.15f * frame_rms;
        } else if (frame_rms < s_noise_floor * 2.2f) {
            s_noise_floor = 0.990f * s_noise_floor + 0.010f * frame_rms;
        }
        // Minimum-statistics update every 50 frames (1.0 s): guarantees floor adapts up if gain/fan increases
        if (frame_rms < s_win_min_rms) s_win_min_rms = frame_rms;
        if (++s_win_frames >= 50) {
            float clamped_min = min(max(s_win_min_rms, 40.0f), 2500.0f);
            s_noise_floor = 0.70f * s_noise_floor + 0.30f * clamped_min;
            s_win_min_rms = 32767.0f;
            s_win_frames  = 0;
        }
        if (s_noise_floor < 40.0f) s_noise_floor = 40.0f;
        if (s_noise_floor > 2500.0f) s_noise_floor = 2500.0f;

        const float min_thresh = (nr == NR_STRONG) ? 200.0f : 130.0f;
        const float mult       = (nr == NR_STRONG) ? 2.6f   : 2.0f;
        const float floor_gain = (nr == NR_STRONG) ? 0.04f  : 0.12f; // -28 dB or -18.4 dB
        const float thresh     = max(min_thresh, s_noise_floor * mult);

        if (frame_rms >= thresh * 1.4f) {
            target_gate = 1.0f;
        } else if (frame_rms <= thresh * 0.5f) {
            target_gate = floor_gain;
        } else {
            float t = (frame_rms - thresh * 0.5f) / (thresh * 0.9f);
            target_gate = floor_gain + t * (1.0f - floor_gain);
        }
    } else {
        s_gate_gain = 1.0f;
    }

    // 3. Apply smooth envelope + soft-knee peak limiter (prevents harsh clipping at high mic gain)
    double out_sum_sq = 0.0;
    for (size_t i = 0; i < count; ++i) {
        if (nr != NR_OFF) {
            float coeff = (target_gate > s_gate_gain) ? 0.025f : 0.0012f; // ~5ms attack, ~100ms release
            s_gate_gain += coeff * (target_gate - s_gate_gain);
        }
        float v = s_mic_work[i] * s_gate_gain;

        // Soft-knee limiter above 26000 (~ -2 dBFS)
        static constexpr float KNEE = 26000.0f;
        static constexpr float HEAD = 6767.0f;
        if (v > KNEE) {
            v = KNEE + HEAD * tanhf((v - KNEE) / HEAD);
        } else if (v < -KNEE) {
            v = -KNEE - HEAD * tanhf((-v - KNEE) / HEAD);
        }

        if (v > 32767.0f) v = 32767.0f;
        else if (v < -32768.0f) v = -32768.0f;

        int16_t s = static_cast<int16_t>(v);
        pcm_out[i] = s;
        out_sum_sq += static_cast<double>(s) * static_cast<double>(s);
    }
    return static_cast<uint16_t>(sqrt(out_sum_sq / static_cast<double>(count)));
}

size_t pushSpeakerPcm(const int16_t* pcm, size_t sample_count) {
    portENTER_CRITICAL(&s_ring_mux);
    size_t can_write = ringFreeLocked();
    if (sample_count > can_write) sample_count = can_write;
    for (size_t i = 0; i < sample_count; ++i) {
        s_ring[s_ring_head] = pcm[i];
        s_ring_head = (s_ring_head + 1) & (SPK_RING_CAP - 1);
    }
    portEXIT_CRITICAL(&s_ring_mux);
    if (sample_count > 0) {
        s_last_audio_ms = millis();
    }
    return sample_count;
}

void flushSpeaker() {
    portENTER_CRITICAL(&s_ring_mux);
    s_ring_tail = s_ring_head;
    portEXIT_CRITICAL(&s_ring_mux);
}

void playChime(ChimeId id) {
    s_pending_chime = static_cast<uint8_t>(id);
}

void setVolume(uint8_t percent) {
    s_vol_pct = (percent > 100) ? 100 : percent;
}

uint8_t getVolume() {
    return s_vol_pct;
}

void setMicGain(float gain) {
    if (gain < 1.0f) gain = 1.0f;
    if (gain > 16.0f) gain = 16.0f;
    if (fabsf(gain - s_mic_gain) > 0.05f) {
        s_mic_gain = gain;
        // Re-seed noise floor quickly after gain adjustment
        s_noise_init = false;
        s_win_min_rms = 32767.0f;
        s_win_frames = 0;
    }
}

float getMicGain() {
    return s_mic_gain;
}

void setNoiseReduction(NoiseReductionMode mode) {
    s_nr_mode = (mode <= NR_STRONG) ? mode : NR_STANDARD;
    s_gate_gain = 1.0f;
}

NoiseReductionMode getNoiseReduction() {
    return s_nr_mode;
}

bool isSpeakerPlaying() {
    return (millis() - s_last_audio_ms) < 250;
}

static void writeToneBlocking(float freq_hz, uint32_t duration_ms, float amp = 0.22f) {
    const size_t total = (AUDIO_SAMPLE_RATE * duration_ms) / 1000;
    const size_t fade  = AUDIO_SAMPLE_RATE / 125; // 8 ms anti-pop ramp
    const float  inc   = 2.0f * PI * freq_hz / static_cast<float>(AUDIO_SAMPLE_RATE);
    const float  vol   = static_cast<float>(s_vol_pct) / 100.0f;

    size_t sent = 0;
    while (sent < total) {
        size_t chunk = min(static_cast<size_t>(AUDIO_FRAME_SAMPLES), total - sent);
        for (size_t i = 0; i < chunk; ++i) {
            size_t idx = sent + i;
            float env = 1.0f;
            if (idx < fade) env = static_cast<float>(idx) / static_cast<float>(fade);
            else if (idx > total - fade) env = static_cast<float>(total - idx) / static_cast<float>(fade);

            int16_t s = static_cast<int16_t>(sinf(inc * idx) * env * amp * vol * 32767.0f);
            int32_t s32 = static_cast<int32_t>(s) << 16;
            s_tx_stereo[i * 2]     = s32;
            s_tx_stereo[i * 2 + 1] = s32;
        }
        size_t written = 0;
        i2s_channel_write(s_tx_chan, s_tx_stereo, chunk * 2 * sizeof(int32_t), &written, portMAX_DELAY);
        sent += chunk;
    }
}

static void renderChime(ChimeId id) {
    switch (id) {
        case CHIME_START:
            writeToneBlocking(659.25f, 55, 0.20f); // E5
            writeToneBlocking(880.00f, 75, 0.22f); // A5 (rising start)
            break;
        case CHIME_STOP:
            writeToneBlocking(659.25f, 55, 0.18f); // E5
            writeToneBlocking(493.88f, 75, 0.18f); // B4 (soft falling stop)
            break;
        case CHIME_SENT:
            writeToneBlocking(523.25f, 55, 0.20f); // C5
            writeToneBlocking(659.25f, 55, 0.20f); // E5
            writeToneBlocking(1046.5f, 95, 0.22f); // C6
            break;
        case CHIME_CANCEL:
            writeToneBlocking(440.00f, 65, 0.20f);
            writeToneBlocking(311.13f, 95, 0.20f);
            break;
        case CHIME_ERROR:
            writeToneBlocking(260.00f, 90, 0.24f);
            writeToneBlocking(220.00f, 130, 0.24f);
            break;
        case CHIME_CONNECTED:
            writeToneBlocking(523.25f, 60, 0.18f);
            writeToneBlocking(783.99f, 90, 0.20f);
            break;
        default:
            break;
    }
}

void pumpSpeakerTaskStep() {
    // 1. Play any queued tactile chime immediately
    uint8_t chime = s_pending_chime;
    if (chime != CHIME_NONE) {
        s_pending_chime = CHIME_NONE;
        renderChime(static_cast<ChimeId>(chime));
        return;
    }

    // 2. Pull up to 20ms frame from speaker ring buffer
    size_t got = 0;
    portENTER_CRITICAL(&s_ring_mux);
    size_t avail = ringAvailableLocked();
    got = (avail >= AUDIO_FRAME_SAMPLES) ? AUDIO_FRAME_SAMPLES : avail;
    for (size_t i = 0; i < got; ++i) {
        s_tx_mono[i] = s_ring[s_ring_tail];
        s_ring_tail = (s_ring_tail + 1) & (SPK_RING_CAP - 1);
    }
    portEXIT_CRITICAL(&s_ring_mux);

    if (got == 0) {
        // Output silent frame so PCM5102A internal PLL stays locked continuously (zero wake-up pop!)
        memset(s_tx_stereo, 0, sizeof(s_tx_stereo));
        size_t written = 0;
        i2s_channel_write(s_tx_chan, s_tx_stereo, sizeof(s_tx_stereo), &written, portMAX_DELAY);
        return;
    }

    const float vol = static_cast<float>(s_vol_pct) / 100.0f;
    for (size_t i = 0; i < got; ++i) {
        int32_t s32 = static_cast<int32_t>(static_cast<int16_t>(s_tx_mono[i] * vol)) << 16;
        s_tx_stereo[i * 2]     = s32;
        s_tx_stereo[i * 2 + 1] = s32;
    }
    size_t written = 0;
    i2s_channel_write(s_tx_chan, s_tx_stereo, got * 2 * sizeof(int32_t), &written, portMAX_DELAY);
}

} // namespace audio_io
