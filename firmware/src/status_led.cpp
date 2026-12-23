#include "status_led.h"
#include <Arduino.h>
#include <math.h>

namespace status_led {

static LedState s_state = LED_ADVERTISING;

static void writeRgb(uint8_t r, uint8_t g, uint8_t b) {
    rgbLedWrite(PIN_STATUS_LED, r, g, b);
}

void begin() {
    writeRgb(0, 0, 0);
}

void setState(LedState state) {
    s_state = state;
}

LedState getState() {
    return s_state;
}

void update(uint16_t mic_rms) {
    uint32_t t = millis();
    // Smooth sine breathing envelope (0.0 .. 1.0)
    auto breath = [&](float period_ms) -> float {
        return 0.5f - 0.5f * cosf(2.0f * PI * fmodf(static_cast<float>(t), period_ms) / period_ms);
    };

    switch (s_state) {
        case LED_OFF:
            writeRgb(0, 0, 0);
            break;
        case LED_ADVERTISING: {
            float b = 0.08f + 0.92f * breath(2200.0f);
            writeRgb(0, static_cast<uint8_t>(12 * b), static_cast<uint8_t>(42 * b));
            break;
        }
        case LED_CONNECTED:
            writeRgb(0, 8, 16); // Subtle calm cyan
            break;
        case LED_LISTENING: {
            // Coral-red reactive to voice amplitude!
            float voice = min(1.0f, static_cast<float>(mic_rms) / 8000.0f);
            float pulse = 0.35f + 0.35f * breath(900.0f) + 0.30f * voice;
            writeRgb(static_cast<uint8_t>(85 * pulse), static_cast<uint8_t>(18 * pulse), 0);
            break;
        }
        case LED_TRANSCRIBING: {
            float b = 0.25f + 0.75f * breath(700.0f);
            writeRgb(static_cast<uint8_t>(65 * b), static_cast<uint8_t>(38 * b), 0);
            break;
        }
        case LED_LIVE_CHAT: {
            float b = 0.4f + 0.6f * breath(1800.0f);
            writeRgb(0, static_cast<uint8_t>(36 * b), static_cast<uint8_t>(48 * b));
            break;
        }
        case LED_SPEAKING: {
            float b = 0.3f + 0.7f * breath(600.0f);
            writeRgb(0, static_cast<uint8_t>(60 * b), static_cast<uint8_t>(18 * b));
            break;
        }
        case LED_ERROR: {
            bool on = ((t / 150) % 2) == 0;
            writeRgb(on ? 85 : 0, 0, 0);
            break;
        }
    }
}

} // namespace status_led
