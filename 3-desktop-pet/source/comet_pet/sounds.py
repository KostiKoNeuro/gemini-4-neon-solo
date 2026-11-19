"""Cozy, subtle offline procedural sound effects synthesized in memory (no external audio files).
Uses Windows native winsound asynchronously so it never blocks the UI thread.
"""

from __future__ import annotations

import io
import math
import struct
import wave
import winsound


def _build_wav(samples: list[float], sample_rate: int = 22050) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        packed = bytearray()
        for s in samples:
            clamped = max(-1.0, min(1.0, s))
            packed += struct.pack("<h", int(clamped * 32767))
        wf.writeframes(bytes(packed))
    return buf.getvalue()


def _tone_sweep(
    f_start: float,
    f_end: float,
    duration_s: float,
    volume: float = 0.14,
    sr: int = 22050,
    harmonic: float = 0.2,
) -> list[float]:
    n = int(sr * duration_s)
    out: list[float] = []
    phase = 0.0
    for i in range(n):
        t = i / max(1, n - 1)
        freq = f_start + (f_end - f_start) * t
        phase += 2.0 * math.pi * freq / sr
        env = math.sin(math.pi * t) ** 0.75
        val = math.sin(phase) + harmonic * math.sin(2.0 * phase)
        out.append(val * env * volume)
    return out


class SoundEffects:
    """Gentle, low-volume procedural sound cues for Comet the Fox."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._bank: dict[str, bytes] = {}
        self._synthesize_all()

    def _synthesize_all(self) -> None:
        sr = 22050
        gap = [0.0] * int(sr * 0.03)

        # Happy fox chirp (two warm rising notes)
        self._bank["chirp"] = _build_wav(
            _tone_sweep(620, 860, 0.075, 0.11, sr) + gap + _tone_sweep(880, 1140, 0.09, 0.10, sr),
            sr,
        )
        # Grabbed tiny squeak
        self._bank["grab"] = _build_wav(
            _tone_sweep(520, 790, 0.085, 0.10, sr),
            sr,
        )
        # Soft bounce / landing boing
        self._bank["bounce"] = _build_wav(
            _tone_sweep(260, 440, 0.10, 0.11, sr, harmonic=0.15),
            sr,
        )
        # Crunchy happy munch (two short playful pops)
        self._bank["munch"] = _build_wav(
            _tone_sweep(420, 310, 0.055, 0.10, sr, harmonic=0.35)
            + [0.0] * int(sr * 0.05)
            + _tone_sweep(460, 340, 0.06, 0.10, sr, harmonic=0.35),
            sr,
        )
        # Sleepy soft sigh (gentle descending tone)
        self._bank["sleep"] = _build_wav(
            _tone_sweep(480, 310, 0.22, 0.08, sr, harmonic=0.05),
            sr,
        )
        # Clipboard discovery sparkle pop
        self._bank["react"] = _build_wav(
            _tone_sweep(700, 1040, 0.07, 0.09, sr) + [0.0] * int(sr * 0.02) + _tone_sweep(1040, 1320, 0.08, 0.08, sr),
            sr,
        )

    def play(self, name: str) -> None:
        if not self.enabled:
            return
        data = self._bank.get(name)
        if not data:
            return
        try:
            winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_ASYNC | winsound.SND_NOSTOP)
        except RuntimeError:
            pass
