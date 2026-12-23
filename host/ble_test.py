#!/usr/bin/env python3
"""
AGVoice Remote — macOS/PC BLE Test & Round-Trip Audio Companion

Install dependency:
    pip3 install bleak

Usage:
    # Connect, log all button events, record each PTT utterance to WAV, and echo back to headset:
    python3 host/ble_test.py --echo

    # Record only (no echo back to remote DAC):
    python3 host/ble_test.py

    # Stream a 16 kHz mono WAV file to the remote's GY-PCM5102 over BLE:
    python3 host/ble_test.py --play path/to/audio_16k_mono.wav
"""

import argparse
import asyncio
import math
import struct
import sys
import time
import wave
from pathlib import Path

try:
    from bleak import BleakClient, BleakScanner
except ImportError:
    print("Missing dependency: bleak. Install with:\n  pip3 install bleak", file=sys.stderr)
    sys.exit(1)

DEVICE_NAME    = "AGVoice-Remote"
UUID_SERVICE   = "a6701ce0-0001-4b5e-9a1f-000000000001"
UUID_MIC_TX    = "a6701ce0-0002-4b5e-9a1f-000000000001"
UUID_SPK_RX    = "a6701ce0-0003-4b5e-9a1f-000000000001"
UUID_EVENTS    = "a6701ce0-0004-4b5e-9a1f-000000000001"
UUID_HOST_CMD  = "a6701ce0-0005-4b5e-9a1f-000000000001"
UUID_BATTERY   = "00002a19-0000-1000-8000-00805f9b34fb"

SAMPLE_RATE    = 16000
FRAME_SAMPLES  = 320  # 20 ms
HEADER_FMT     = "<HhBB"  # seq (u16), predictor (i16), step_index (u8), flags (u8)
HEADER_SIZE    = struct.calcsize(HEADER_FMT)

# Standard Intel/DVI IMA-ADPCM tables (bit-exact match with firmware/include/adpcm.h)
INDEX_TABLE = (-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8)
STEP_TABLE = (
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
    19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
    130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
    337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
    5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767,
)

BTN_NAMES = {0: "NONE", 1: "PTT", 2: "PIN", 3: "CANCEL"}
EVT_NAMES = {
    0x01: "BTN_DOWN",
    0x02: "BTN_UP_TAP",
    0x03: "BTN_UP_HOLD",
    0x04: "BTN_HOLD_TICK",
    0x10: "MIC_STREAM_STARTED",
    0x11: "MIC_STREAM_STOPPED",
}


class AdpcmState:
    __slots__ = ("predictor", "step_index")

    def __init__(self, predictor: int = 0, step_index: int = 0):
        self.predictor = predictor
        self.step_index = max(0, min(88, step_index))

    def decode_block(self, data: bytes) -> list[int]:
        out = []
        pred = self.predictor
        idx = self.step_index
        for b in data:
            for nibble in (b & 0x0F, (b >> 4) & 0x0F):
                step = STEP_TABLE[idx]
                vpdiff = step >> 3
                if nibble & 4:
                    vpdiff += step
                if nibble & 2:
                    vpdiff += step >> 1
                if nibble & 1:
                    vpdiff += step >> 2
                pred = pred - vpdiff if (nibble & 8) else pred + vpdiff
                if pred > 32767:
                    pred = 32767
                elif pred < -32768:
                    pred = -32768
                idx += INDEX_TABLE[nibble]
                if idx < 0:
                    idx = 0
                elif idx > 88:
                    idx = 88
                out.append(pred)
        self.predictor = pred
        self.step_index = idx
        return out

    def encode_block(self, samples: list[int]) -> bytes:
        out = bytearray(len(samples) // 2)
        pred = self.predictor
        idx = self.step_index
        for i in range(0, len(samples), 2):
            nibbles = []
            for s in (samples[i], samples[i + 1]):
                diff = s - pred
                nibble = 0
                if diff < 0:
                    nibble = 8
                    diff = -diff
                step = STEP_TABLE[idx]
                vpdiff = step >> 3
                if diff >= step:
                    nibble |= 4
                    diff -= step
                    vpdiff += step
                step >>= 1
                if diff >= step:
                    nibble |= 2
                    diff -= step
                    vpdiff += step
                step >>= 1
                if diff >= step:
                    nibble |= 1
                    vpdiff += step
                pred = pred - vpdiff if (nibble & 8) else pred + vpdiff
                if pred > 32767:
                    pred = 32767
                elif pred < -32768:
                    pred = -32768
                idx += INDEX_TABLE[nibble]
                if idx < 0:
                    idx = 0
                elif idx > 88:
                    idx = 88
                nibbles.append(nibble)
            out[i >> 1] = (nibbles[1] << 4) | (nibbles[0] & 0x0F)
        self.predictor = pred
        self.step_index = idx
        return bytes(out)


async def stream_pcm_to_remote(client: BleakClient, samples: list[int]):
    """Encode 16 kHz mono PCM to IMA-ADPCM 20 ms packets and stream to remote DAC."""
    # Pad to multiple of FRAME_SAMPLES
    rem = len(samples) % FRAME_SAMPLES
    if rem:
        samples = samples + [0] * (FRAME_SAMPLES - rem)

    enc = AdpcmState(0, 0)
    t0 = time.monotonic()
    for seq, off in enumerate(range(0, len(samples), FRAME_SAMPLES)):
        frame = samples[off : off + FRAME_SAMPLES]
        hdr = struct.pack(HEADER_FMT, seq & 0xFFFF, enc.predictor, enc.step_index, 1 if seq == 0 else 0)
        payload = enc.encode_block(frame)
        await client.write_gatt_char(UUID_SPK_RX, hdr + payload, response=False)
        # Pace to ~19.5 ms per 20 ms frame so remote jitter buffer stays smoothly fed
        target = t0 + (seq + 1) * 0.0195
        sleep_s = target - time.monotonic()
        if sleep_s > 0:
            await asyncio.sleep(sleep_s)


async def run(args):
    rec_dir = Path("recordings")
    rec_dir.mkdir(exist_ok=True)

    print(f"[SCAN] Looking for '{DEVICE_NAME}'...")
    device = await BleakScanner.find_device_by_name(DEVICE_NAME, timeout=12.0)
    if not device:
        print(f"[ERR] '{DEVICE_NAME}' not found. Make sure ESP32-S3 is powered on and advertising.")
        return

    print(f"[BLE] Connecting to {device.name} ({device.address})...")
    async with BleakClient(device) as client:
        print(f"[BLE] Connected! MTU={client.mtu_size}")
        try:
            batt = await client.read_gatt_char(UUID_BATTERY)
            print(f"[BATT] {batt[0]}%")
        except Exception:
            pass

        if args.play:
            wav_path = Path(args.play)
            with wave.open(str(wav_path), "rb") as wf:
                assert wf.getnchannels() == 1 and wf.getframerate() == SAMPLE_RATE and wf.getsampwidth() == 2, (
                    "WAV must be 16 kHz, 16-bit, mono PCM"
                )
                raw = wf.readframes(wf.getnframes())
            pcm = list(struct.unpack(f"<{len(raw)//2}h", raw))
            print(f"[PLAY] Streaming {len(pcm)/SAMPLE_RATE:.2f}s to GY-PCM5102...")
            await stream_pcm_to_remote(client, pcm)
            print("[PLAY] Done!")
            return

        utterance_pcm: list[int] = []
        utterance_idx = 0
        last_seq = None
        dropped = 0
        loop = asyncio.get_running_loop()

        async def finalize_utterance():
            nonlocal utterance_pcm, utterance_idx, dropped
            if not utterance_pcm:
                return
            samples = utterance_pcm
            utterance_pcm = []
            utterance_idx += 1
            dur = len(samples) / SAMPLE_RATE
            out_wav = rec_dir / f"utterance_{utterance_idx:03d}.wav"
            with wave.open(str(out_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(SAMPLE_RATE)
                wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
            print(f"\n[SAVED] {out_wav} ({dur:.2f}s, {len(samples)} samples, dropped={dropped})")
            dropped = 0

            # Tell remote LED we're done / play confirmation chime
            if args.echo and dur >= 0.2:
                print("[ECHO] Playing recording back to remote GY-PCM5102 over BLE...")
                await client.write_gatt_char(UUID_HOST_CMD, bytes([0x01, 5]), response=False)  # LED_SPEAKING
                await stream_pcm_to_remote(client, samples)
                await client.write_gatt_char(UUID_HOST_CMD, bytes([0x01, 1]), response=False)  # LED_CONNECTED
            else:
                await client.write_gatt_char(UUID_HOST_CMD, bytes([0x03, 3]), response=False)  # CHIME_SENT
                await client.write_gatt_char(UUID_HOST_CMD, bytes([0x01, 1]), response=False)  # LED_CONNECTED

        def on_mic_data(_sender, data: bytearray):
            nonlocal last_seq, dropped
            if len(data) <= HEADER_SIZE:
                return
            seq, pred, step_idx, flags = struct.unpack_from(HEADER_FMT, data, 0)
            if flags & 0x01:
                last_seq = seq
            elif last_seq is not None:
                expected = (last_seq + 1) & 0xFFFF
                if seq != expected:
                    dropped += (seq - expected) & 0xFFFF
                last_seq = seq
            st = AdpcmState(pred, step_idx)
            pcm = st.decode_block(bytes(data[HEADER_SIZE:]))
            utterance_pcm.extend(pcm)
            rms = int(math.sqrt(sum(s * s for s in pcm) / len(pcm)))
            bars = min(20, rms // 300)
            sys.stdout.write(f"\r[MIC] seq={seq:5d} rms={rms:5d} [{'#'*bars}{'.'*(20-bars)}] {len(utterance_pcm)/SAMPLE_RATE:4.1f}s ")
            sys.stdout.flush()

        def on_control_event(_sender, data: bytearray):
            if len(data) < 4:
                return
            evt, btn, dur_ms = struct.unpack("<BBH", data[:4])
            print(f"\n[EVT] {EVT_NAMES.get(evt, hex(evt))} | btn={BTN_NAMES.get(btn, btn)} | dur={dur_ms}ms")
            if evt == 0x11:  # MIC_STREAM_STOPPED
                loop.create_task(finalize_utterance())

        await client.start_notify(UUID_MIC_TX, on_mic_data)
        await client.start_notify(UUID_EVENTS, on_control_event)
        print("[READY] Press PTT (hold or tap), PIN, or CANCEL on AGVoice-Remote! Ctrl+C to quit.")

        try:
            while client.is_connected:
                await asyncio.sleep(0.2)
        except KeyboardInterrupt:
            pass


def main():
    p = argparse.ArgumentParser(description="AGVoice Remote BLE Test Client")
    p.add_argument("--echo", action="store_true", help="Stream each recorded utterance back to remote DAC")
    p.add_argument("--play", type=str, help="Stream a 16 kHz mono 16-bit WAV file to remote DAC and exit")
    asyncio.run(run(p.parse_args()))


if __name__ == "__main__":
    main()
