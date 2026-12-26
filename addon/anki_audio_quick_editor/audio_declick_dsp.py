"""Offline port of Anti-Chavk Open's SpeechDeclick and guarded effect mixer.

See declick-LICENSE.txt. Silence around the input replaces the live 12 ms
delay line. All effects return exactly one output sample per input sample.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import NamedTuple

from .audio_declick_filters import declicker, decrackle
from .audio_declick_settings import DeclickSettings
from .audio_declick_spectral import suppress_resonances

# Quarter-millisecond bins, as in SpeechDeclick.hpp.
_BEFORE = 48
_BURST = 20
_AFTER = 22


class _Burst(NamedTuple):
    first: int
    last: int
    peak: float


def _background(peaks: list[float], index: int, threshold: float) -> float | None:
    before = peaks[index - _BEFORE:index]
    after = peaks[index + _BURST:index + _BURST + _AFTER]
    if 0.4 * max(before + after) > threshold:
        return None
    level = math.sqrt(max(math.sumprod(before, before) / _BEFORE, math.sumprod(after, after) / _AFTER))
    return level if level <= threshold else None


def _find_edges(
    changes: list[float], start: int, width: int, stride: int, edge: float, limit: float,
) -> tuple[int, int] | None:
    first = start - width
    last = start + _BURST * width - 1
    while first <= last and changes[first] < edge:
        first += 1
    while last > first and changes[last] < edge:
        last -= 1
    # Exclude the two samples used only to measure slope from the duration.
    count = last - first + 1
    if count <= 0 or count >= _BURST * width or count - 2 * stride > limit:
        return None
    return first - stride, last + stride


def _detect(
    samples: list[float], width: int, rate: int, settings: DeclickSettings,
) -> Iterator[_Burst]:
    stride = max(1, int(rate / 44100 + 0.5))
    sensitivity = settings.sensitivity / 100
    floor = 0.0005 + 0.005 * (1 - sensitivity) ** 2
    limit = settings.max_click_ms * rate / 1000
    # Measure changes of slope before any repairs. Align each bin with the
    # real-time detector, which looks ahead by one stride to compute slope.
    changes = [0.0] * stride + [
        abs(samples[i - stride] - 2 * samples[i] + samples[i + stride])
        for i in range(stride, len(samples) - stride)
    ]
    peaks = [max(changes[i:i + width]) for i in range(width - stride, len(changes), width)]
    index = _BEFORE
    while index + _BURST + _AFTER <= len(peaks):
        threshold = (peaks[index] - floor) / (8 - 5 * sensitivity)
        background = _background(peaks, index, threshold) if threshold >= 0 else None
        if background is None:
            index += 1
            continue
        peak = max(peaks[index:index + _BURST])
        edge = max(floor * 0.5, 1.65 * background, 0.025 * peak)
        start = (index + 1) * width - stride
        bounds = _find_edges(changes, start, width, stride, edge, limit)
        if bounds is None:
            index += 1
            continue
        first, last = bounds
        yield _Burst(first, last, peak)
        # A repaired click must not raise the threshold for the next one.
        skip = (last - start) // width + 3
        peaks[index:index + skip] = [background] * skip
        index += skip


def _predict(context: list[float], count: int) -> list[float]:
    """Fit an eighth-order Burg predictor to the clean side of one gap."""
    forward, backward = context.copy(), context.copy()
    coefficients = [1.0] + [0.0] * 8
    for order in range(1, 9):
        left, right = forward[order:], backward[order - 1:-1]
        energy = math.sumprod(left, left) + math.sumprod(right, right)
        if energy < 1e-14:
            break
        reflection = -2 * math.sumprod(left, right) / (energy * 1.000001)
        for i in range(len(context) - 1, order - 1, -1):
            a, b = forward[i], backward[i - 1]
            forward[i] = a + reflection * b
            backward[i] = b + reflection * a
        coefficients[1:order + 1] = [
            coefficients[i] + reflection * coefficients[order - i] for i in range(1, order + 1)
        ]
    limit = max(map(abs, context))
    history = context[-8:]
    taps = coefficients[:0:-1]
    output = []
    for _ in range(count):
        sample = -math.sumprod(taps, history)
        history = [*history[1:], sample]
        output.append(max(-limit, min(limit, sample)))
    return output


def _kernel(width: int, rate: int) -> list[float]:
    radius = 2 * width
    cutoff = min(3000 / rate, 0.4)
    kernel = []
    for i in range(-radius, radius + 1):
        t = math.pi * i
        window = 0.5 + 0.5 * math.cos(t / radius)
        kernel.append(window * (math.sin(2 * cutoff * t) / t if i else 2 * cutoff))
    total = sum(kernel)
    return [k / total for k in kernel]


def _fade(burst: _Burst, width: int) -> Iterator[tuple[int, float]]:
    for i in range(burst.first - width, burst.last + width + 1):
        yield i, min(width, i - burst.first + width, burst.last + width - i) / width


def _repair(samples: list[float], burst: _Burst, width: int, kernel: list[float]) -> None:
    first, last, peak = burst
    count = last - first + 1
    before = samples[first - 12 * width:first]
    after = samples[last + 1:last + 1 + 12 * width]
    if count > width and max(map(abs, before + after)) > 0.06 * peak:
        # Preserve voiced speech under longer bursts with a zero-phase FIR.
        radius = len(kernel) // 2
        repaired = []
        for i, mix in _fade(burst, width):
            filtered = math.sumprod(kernel, samples[i - radius:i + radius + 1])
            repaired.append(samples[i] + mix * (filtered - samples[i]))
        samples[first - width:last + width + 1] = repaired
        return
    left = _predict(before, count)
    right = _predict(after[::-1], count)
    for i in range(count):
        t = (i + 1) / (count + 1)
        fade = t * t * (3 - 2 * t)
        samples[first + i] = left[i] * (1 - fade) + right[-1 - i] * fade


def _repeats_with_pitch(samples: list[float], burst: _Burst, rate: int) -> bool:
    """Keep a voiced pulse when a neighboring pitch cycle has the same shape."""
    import numpy as np

    width = burst.last - burst.first + 1
    if width < rate / 1000:
        return False
    radius = rate // 50
    start = max(0, burst.first - radius)
    slope = np.diff(samples[start:burst.last + radius + 1], n=2)
    offset = burst.first - start
    pulse = slope[offset:offset + width - 2]
    energy = np.cumsum(np.concatenate(([0.0], slope * slope)))
    window_energy = energy[len(pulse):] - energy[:-len(pulse)]
    # Normalize by both energies so that a quiet vowel under a loud click
    # cannot match the click just because the vowel itself is periodic.
    similarity = 2 * np.correlate(slope, pulse, mode="valid")
    nearby = np.abs(np.arange(len(similarity)) - offset) >= rate / 300
    return bool(np.any(nearby & (similarity > 0.85 * (window_energy + pulse @ pulse))))


def _filter_impulses(
    source: list[float], other: list[float], rate: int, settings: DeclickSettings,
) -> list[float]:
    width = rate // 4000
    pad = (_BEFORE + 1) * width
    samples = [0.0] * pad + source + [0.0] * pad
    bursts = [
        burst for burst in _detect(samples, width, rate, settings)
        if not _repeats_with_pitch(samples, burst, rate)
    ]
    if not bursts:
        return source.copy()
    if settings.algorithm == "speech":
        kernel = _kernel(width, rate)
        for burst in bursts:
            _repair(samples, burst, width, kernel)
        return samples[pad:-pad]

    # The two general filters only affect detected clicks and their 1 ms fades.
    guard = [0.0] * len(samples)
    for burst in bursts:
        for i, gain in _fade(burst, 4 * width):
            guard[i] = max(guard[i], gain)
    sensitivity = 0.5 + 0.5 * settings.sensitivity / 100
    if settings.algorithm == "decrackle":
        wet = decrackle(source, other, rate, sensitivity)
    else:
        wet = declicker(source, rate, sensitivity)
    return [x + guard[i + pad] * (wet[i] - x) for i, x in enumerate(source)]


def _process_channel(
    source: list[float], other: list[float], rate: int, settings: DeclickSettings,
) -> list[float]:
    filtered = _filter_impulses(source, other, rate, settings)
    wet = suppress_resonances(source, filtered, rate, settings)
    if settings.strength == 100:
        return wet
    mix = settings.strength / 100
    return [x + mix * (y - x) for x, y in zip(source, wet, strict=True)]


def process_declick(
    channels: list[list[float]], sample_rate: int, settings: DeclickSettings,
) -> list[list[float]]:
    """Apply one bundled mouth de-click effect to aligned mono or stereo PCM."""
    if settings.algorithm not in {"speech", "decrackle", "declicker"}:
        raise ValueError("Mouth de-click needs a built-in algorithm")
    if not 8000 <= sample_rate <= 192000:
        raise ValueError("Mouth de-click requires a sample rate between 8 and 192 kHz")
    if len(channels) not in (1, 2) or len(channels[0]) != len(channels[-1]):
        raise ValueError("Mouth de-click requires aligned mono or stereo audio")
    if not settings.strength:
        return [channel.copy() for channel in channels]
    return [
        _process_channel(channel, channels[-1 - i], sample_rate, settings)
        for i, channel in enumerate(channels)
    ]
