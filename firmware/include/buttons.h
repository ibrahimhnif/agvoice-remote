#pragma once

#include <Arduino.h>
#include <stdint.h>
#include "config.h"

namespace buttons {

using Callback = void (*)(EventType evt, ButtonId btn, uint16_t duration_ms);

void begin(Callback cb);
void poll();
bool isPressed(ButtonId btn);
void setHoldThresholdMs(uint16_t ms);
uint16_t getHoldThresholdMs();

} // namespace buttons
