"""Known voiced landmarks independent of the add-on's graph and analyzers."""

from __future__ import annotations

import math
import wave
from array import array
from pathlib import Path

RATE = 48000
# End time in ms, fundamental in Hz. Each step contains whole cycles.
PLATEAUS = ((500, 160), (1200, 280), (1750, 160), (2550, 280), (3200, 160))
EDGES = tuple(end for end, _ in PLATEAUS[:-1])


def write_pitch_signal(path: Path, *, gap: bool = False) -> None:
    """Write a harmonic signal with known transitions and optional unvoiced interval."""
    samples = array("h")
    for end, hz in PLATEAUS:
        for frame in range(len(samples), end * RATE // 1000):
            phase = 2 * math.pi * hz * frame / RATE
            value = math.sin(phase) + 0.25 * math.sin(2 * phase)
            if gap and 1.35 * RATE <= frame < 1.60 * RATE:
                value = 0
            samples.append(round(12000 * value))
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        output.writeframes(samples.tobytes())
