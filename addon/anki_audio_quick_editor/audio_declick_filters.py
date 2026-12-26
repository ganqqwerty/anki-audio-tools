"""Offline ports of the two general click filters from Anti-Chavk Open.

See declick-LICENSE.txt for the Airwindows and Paradigm E notices.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass


def declicker(source: list[float], rate: int, sensitivity: float) -> list[float]:
    """Limit the slope and curvature of high frequencies with Paradigm E Declicker."""
    scale = 48000 / rate
    ratio = 1 - max(0, sensitivity - 0.75)
    delta = scale * (0.01 + 0.28 * (1 - sensitivity) ** 2)
    curvature = scale**2 * (0.004 + 0.90 * (1 - sensitivity) ** 3)
    radius = int(rate / 12000 + 0.5)
    padded = [0.0] * (2 * radius) + source + [0.0] * radius
    smoothed = limited = output = previous = 0.0
    result = []
    for i in range(radius, len(padded) - radius):
        base = sum(padded[i - radius:i + radius + 1]) / (2 * radius + 1)
        high = padded[i] - base
        smoothed += ratio * (high - smoothed)
        limited += max(-delta, min(delta, smoothed - limited))
        slope = limited - output
        candidate = previous + max(-curvature, min(curvature, slope - previous))
        previous = max(min(0.0, slope), min(max(0.0, slope), candidate))
        output += previous
        result.append(output + base)
    return result[radius:]


@dataclass(frozen=True)
class _Window:
    span: int
    gap: int
    trigger: int
    low: float
    advance: int
    envelope: float

    @classmethod
    def for_rate(cls, rate: int) -> _Window:
        """Scale DeCrackle's fixed window and compensate for low-pass delay."""
        scale = rate / 44100
        span = int(100 * scale) - 2
        low = min(0.52, (0.68 * 0.618 + 0.1) ** 2 / scale)
        a = (1 - low) ** 2
        lag = 6 * a / (1 - a * (1 + low))
        return cls(
            span=span,
            gap=max(1, int(2 * scale + 0.5)),
            trigger=int(0.625 * span) - span // 2,
            low=low,
            advance=min(span - span // 2, int(lag + 0.5)),
            envelope=min(0.8, 0.29 / scale),
        )


def _lowpass(sample: float, angle: list[float], history: list[float], coefficient: float) -> float:
    for i in range(6):
        angle[i] = angle[i] * (1 - coefficient) + (sample - history[i]) * coefficient
        base = (history[i] + angle[i] * coefficient) * (1 - coefficient)
        sample = base + sample * coefficient
        history[i] = base + sample * coefficient
    return sample


def _reference(value: float, envelope: list[float], coefficient: float) -> float:
    for i, stage in enumerate(envelope):
        value = stage * (1 - coefficient) + value * coefficient
        envelope[i] = stage * (1 - coefficient) + value * coefficient
    return value


def decrackle(
    source: list[float], other: list[float], rate: int, sensitivity: float,
) -> list[float]:
    """Blend Airwindows DeCrackle's softer signal around a stereo-linked trigger."""
    window = _Window.for_rate(rate)
    delay = window.span - window.span // 2
    step = 1.05 / (1 + window.trigger)
    threshold = ((0.512 + 0.225 * (1 - sensitivity) ** 2) * 0.618) ** 2 - 0.1
    padding = [0.0] * window.span
    x, y = padding + source + padding, padding + other + padding
    reference = deque(padding, maxlen=window.span + 1)
    angle, history, envelope = [0.0] * 6, [0.0] * 6, [0.0] * 6
    target = mix = 0.0
    result = []
    for i in range(window.span - delay, window.span + len(source)):
        # Compare the incoming change against the reference at both ends
        # of the window. The detector and low-pass tap each look ahead.
        end = i + delay
        change = max(abs(x[end] - x[end - window.gap]), abs(y[end] - y[end - window.gap]))
        reference.append(_reference(2.5 * change, envelope, window.envelope))
        floor = threshold + max(reference[0], reference[-1])
        detect = i + window.trigger
        a = (28 * max(0.0, abs(x[detect] - x[detect - window.gap]) - floor)) ** 3
        b = (28 * max(0.0, abs(y[detect] - y[detect - window.gap]) - floor)) ** 3
        target = max(target - step, min(2.0, max(a, 0.618 * b)))
        mix = min(mix + step, target)
        filtered = _lowpass(x[i + window.advance], angle, history, window.low)
        result.append(x[i] + (filtered - x[i]) * min(mix, 1.0))
    return result[delay:]
