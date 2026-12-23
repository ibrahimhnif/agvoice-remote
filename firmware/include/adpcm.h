#pragma once

#include <stddef.h>
#include <stdint.h>

// Standard Intel/DVI IMA-ADPCM 4-bit codec (zero heap, bit-exact across C++/Python/Swift)
namespace adpcm {

static constexpr int8_t kIndexTable[16] = {
    -1, -1, -1, -1, 2, 4, 6, 8,
    -1, -1, -1, -1, 2, 4, 6, 8
};

static constexpr uint16_t kStepTable[89] = {
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
    19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
    130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
    337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
    5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767
};

struct State {
    int32_t predictor  = 0;
    int8_t  step_index = 0;

    void reset(int16_t pred = 0, uint8_t idx = 0) {
        predictor  = pred;
        step_index = (idx > 88) ? 88 : static_cast<int8_t>(idx);
    }
};

inline uint8_t encodeSample(int16_t sample, State& st) {
    int32_t diff = static_cast<int32_t>(sample) - st.predictor;
    uint8_t nibble = 0;
    if (diff < 0) {
        nibble = 8;
        diff = -diff;
    }

    int32_t step = kStepTable[st.step_index];
    int32_t vpdiff = step >> 3;

    if (diff >= step) {
        nibble |= 4;
        diff -= step;
        vpdiff += step;
    }
    step >>= 1;
    if (diff >= step) {
        nibble |= 2;
        diff -= step;
        vpdiff += step;
    }
    step >>= 1;
    if (diff >= step) {
        nibble |= 1;
        vpdiff += step;
    }

    if (nibble & 8) {
        st.predictor -= vpdiff;
    } else {
        st.predictor += vpdiff;
    }

    if (st.predictor > 32767) st.predictor = 32767;
    else if (st.predictor < -32768) st.predictor = -32768;

    int32_t idx = st.step_index + kIndexTable[nibble];
    if (idx < 0) idx = 0;
    else if (idx > 88) idx = 88;
    st.step_index = static_cast<int8_t>(idx);

    return nibble;
}

inline int16_t decodeSample(uint8_t nibble, State& st) {
    int32_t step = kStepTable[st.step_index];
    int32_t vpdiff = step >> 3;
    if (nibble & 4) vpdiff += step;
    if (nibble & 2) vpdiff += step >> 1;
    if (nibble & 1) vpdiff += step >> 2;

    if (nibble & 8) {
        st.predictor -= vpdiff;
    } else {
        st.predictor += vpdiff;
    }

    if (st.predictor > 32767) st.predictor = 32767;
    else if (st.predictor < -32768) st.predictor = -32768;

    int32_t idx = st.step_index + kIndexTable[nibble & 0x0F];
    if (idx < 0) idx = 0;
    else if (idx > 88) idx = 88;
    st.step_index = static_cast<int8_t>(idx);

    return static_cast<int16_t>(st.predictor);
}

// Encodes `sample_count` (must be even) PCM samples into `sample_count / 2` bytes.
// Low nibble = even sample, high nibble = odd sample.
inline void encodeBlock(const int16_t* pcm, size_t sample_count, uint8_t* out, State& st) {
    for (size_t i = 0; i < sample_count; i += 2) {
        uint8_t lo = encodeSample(pcm[i], st);
        uint8_t hi = encodeSample(pcm[i + 1], st);
        out[i >> 1] = static_cast<uint8_t>((hi << 4) | (lo & 0x0F));
    }
}

// Decodes `byte_count` ADPCM bytes into `byte_count * 2` PCM samples.
inline void decodeBlock(const uint8_t* adpcm_in, size_t byte_count, int16_t* pcm_out, State& st) {
    for (size_t i = 0; i < byte_count; ++i) {
        uint8_t b = adpcm_in[i];
        pcm_out[i << 1]       = decodeSample(b & 0x0F, st);
        pcm_out[(i << 1) + 1] = decodeSample((b >> 4) & 0x0F, st);
    }
}

} // namespace adpcm
