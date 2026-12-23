#pragma once

#include <stdint.h>
#include "config.h"

namespace status_led {

void begin();
void setState(LedState state);
LedState getState();
void update(uint16_t mic_rms = 0);

} // namespace status_led
