"""Lossless PCM16 interchange for bundled speech de-reverb engines."""

from __future__ import annotations

import array
import sys
import wave
from pathlib import Path


def read_pcm16(path: Path) -> tuple[list[list[float]], int]:
    """Read interleaved PCM16 as independent channels without downmixing."""
    with wave.open(str(path), "rb") as stream:
        if stream.getsampwidth() != 2 or stream.getcomptype() != "NONE":
            raise ValueError("De-reverb interchange requires PCM16 WAV")
        channels = stream.getnchannels()
        rate = stream.getframerate()
        values = array.array("h", stream.readframes(stream.getnframes()))
    if sys.byteorder != "little":
        values.byteswap()
    return [[value / 32768 for value in values[channel::channels]] for channel in range(channels)], rate


def write_pcm16(path: Path, channels: list[list[float]], rate: int) -> None:
    """Write aligned channels, retaining the sample rate and exact frame count."""
    values = array.array("h", (
        min(32767, max(-32768, round(value * 32768)))
        for frame in zip(*channels, strict=True) for value in frame
    ))
    if sys.byteorder != "little":
        values.byteswap()
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(len(channels))
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(values.tobytes())
