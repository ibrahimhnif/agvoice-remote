#include "buttons.h"

namespace buttons {

struct ButtonState {
    int      pin;
    ButtonId id;
    bool     raw_last       = false;
    bool     stable_pressed = false;
    bool     hold_fired     = false;
    uint32_t raw_change_ms  = 0;
    uint32_t press_start_ms = 0;
};

static ButtonState s_btns[3] = {
    { PIN_BTN_PTT,    BTN_ID_PTT    },
    { PIN_BTN_PIN,    BTN_ID_PIN    },
    { PIN_BTN_CANCEL, BTN_ID_CANCEL },
};

static Callback s_cb = nullptr;
static uint16_t s_hold_threshold_ms = BTN_HOLD_THRESHOLD_MS;

void setHoldThresholdMs(uint16_t ms) {
    if (ms < 150) ms = 150;
    if (ms > 800) ms = 800;
    s_hold_threshold_ms = ms;
}

uint16_t getHoldThresholdMs() {
    return s_hold_threshold_ms;
}

void begin(Callback cb) {
    s_cb = cb;
    for (auto& b : s_btns) {
        pinMode(b.pin, INPUT_PULLUP);
        bool pressed = (digitalRead(b.pin) == LOW);
        b.raw_last = pressed;
        b.stable_pressed = pressed;
        b.raw_change_ms = millis();
    }
}

void poll() {
    uint32_t now = millis();
    for (auto& b : s_btns) {
        bool raw = (digitalRead(b.pin) == LOW);
        if (raw != b.raw_last) {
            b.raw_last = raw;
            b.raw_change_ms = now;
        }

        if ((now - b.raw_change_ms) >= BTN_DEBOUNCE_MS && raw != b.stable_pressed) {
            b.stable_pressed = raw;
            if (raw) {
                b.press_start_ms = now;
                b.hold_fired = false;
                if (s_cb) s_cb(EVT_BTN_DOWN, b.id, 0);
            } else {
                uint32_t dur = now - b.press_start_ms;
                uint16_t dur16 = (dur > 65535) ? 65535 : static_cast<uint16_t>(dur);
                if (s_cb) {
                    s_cb(b.hold_fired ? EVT_BTN_UP_HOLD : EVT_BTN_UP_TAP, b.id, dur16);
                }
            }
        }

        if (b.stable_pressed && !b.hold_fired && (now - b.press_start_ms) >= s_hold_threshold_ms) {
            b.hold_fired = true;
            if (s_cb) s_cb(EVT_BTN_HOLD_TICK, b.id, s_hold_threshold_ms);
        }
    }
}

bool isPressed(ButtonId btn) {
    for (const auto& b : s_btns) {
        if (b.id == btn) return b.stable_pressed;
    }
    return false;
}

} // namespace buttons
