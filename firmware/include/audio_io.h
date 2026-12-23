#pragma once

#include <Arduino.h>
#include <stdint.h>
#include "config.h"

namespace audio_io {

bool begin();

// Reads 1 frame (AUDIO_FRAME_SAMPLES = 320 samples = 20 ms @ 16 kHz) from INMP441.
// Returns RMS amplitude (0..32767).
uint16_t readMicFrame(int16_t* pcm_out);

// Enqueues decoded 16 kHz mono PCM samples for GY-PCM5102 playback (thread-safe).
size_t pushSpeakerPcm(const int16_t* pcm, size_t sample_count);

// Immediately clears pending speaker jitter buffer (e.g., on Cancel / barge-in).
void flushSpeaker();

// Triggers a non-blocking built-in chime on GY-PCM5102.
void playChime(ChimeId id);

// Adjusts DAC output volume (0..100%).
void setVolume(uint8_t percent);
uint8_t getVolume();

// Adjusts INMP441 digital gain (1.0 .. 16.0).
void setMicGain(float gain);
float getMicGain();

// Adjusts real-time speech noise reduction DSP (Off / Standard / Strong).
void setNoiseReduction(NoiseReductionMode mode);
NoiseReductionMode getNoiseReduction();

// Call continuously from dedicated speakerTask to feed I2S1 TX DMA.
void pumpSpeakerTaskStep();

// True if speaker is currently playing BLE audio (used for LED state).
bool isSpeakerPlaying();

} // namespace audio_io
