"""Find brief resonances above voiced speech and attenuate only excess energy."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from .audio_declick_settings import DeclickSettings

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

# Analysis frames are about 1/3 ms apart. Keep 20 ms on either side so that
# even a low-pitched voice has time to repeat a normal glottal pulse.
_CONTEXT = 60
_BLOCK = 3000


def _band_power(frames: NDArray[np.float64]) -> NDArray[np.float64]:
    """Pool adjacent bins to follow small changes in the resonance frequency."""
    import numpy as np

    size = frames.shape[1]
    spectrum = np.fft.rfft(frames * np.hanning(size))
    # Centers span roughly 3.4 to 10.5 kHz, limited by the input Nyquist frequency.
    power: NDArray[np.float64] = (np.abs(spectrum[:, 8:30]) * (4 / size)) ** 2
    return power[:, :-2] + power[:, 1:-1] + power[:, 2:]


def _flanks(total: NDArray[np.float64], inner: int, outer: int) -> NDArray[np.float64]:
    """Take the louder side of a gap to spare the onset and end of a consonant."""
    import numpy as np

    count = outer - inner
    start = _CONTEXT
    stop = len(total) - _CONTEXT - 1
    before = total[start - inner:stop - inner] - total[start - outer:stop - outer]
    after = total[start + outer + 1:stop + outer + 1] - total[start + inner + 1:stop + inner + 1]
    return np.maximum(before, after) / count


def _peaks(power: NDArray[np.float64], sensitivity: int) -> Iterator[tuple[int, int]]:
    """Match a narrow peak to a broadband rise within one analysis hop."""
    import numpy as np

    total = np.cumsum(np.pad(power, ((1, 0), (0, 0))), axis=0)
    center = power[_CONTEXT:-_CONTEXT]
    floor = 0.002 ** 2
    # Compare against 3-10 ms on both sides. Extend the baseline to 20 ms
    # at reduced weight to catch slower cycles without masking nearby clicks.
    background = np.maximum(_flanks(total, 9, 31), 0.45 * _flanks(total, 9, _CONTEXT))
    contrast = center / (background + floor)
    rise = center.sum(axis=1) / (_flanks(total, 8, 15).sum(axis=1) + floor)
    # A nearby consonant can enter the comparison window between the two
    # peaks. Give the bonus only to evidence from the same frame.
    padded = np.pad(rise, 1)
    adjacent = np.maximum(padded[:-2], padded[2:])
    score = np.minimum(contrast.max(axis=1), np.maximum(1.55 * rise, adjacent))
    threshold = 19 * 2 ** ((50 - sensitivity) / 50)
    for i in np.flatnonzero(score >= threshold):
        # Choose one center for the entire repair, including its two fades.
        left = max(0, int(i) - 15)
        if left + np.argmax(score[left:i + 16]) == i:
            yield int(i) + _CONTEXT, int(contrast[i].argmax())


def _is_short_burst(band: NDArray[np.float64], i: int, limit: float) -> bool:
    """Measure the contiguous burst down to 9 dB below its peak."""
    edge = band[i] / 8
    first = last = i
    while first > i - 16 and band[first - 1] >= edge:
        first -= 1
    while last < i + 16 and band[last + 1] >= edge:
        last += 1
    return last - first + 1 <= limit


def _centers(dry: NDArray[np.float64], rate: int, settings: DeclickSettings) -> Iterator[int]:
    import numpy as np

    hop = round(rate / 3000)
    if len(dry) < (2 * _CONTEXT + 8) * hop:
        return
    frames = np.lib.stride_tricks.sliding_window_view(dry, hop * 8)[::hop]
    limit = settings.max_click_ms * rate / (1000 * hop)
    # Overlap blocks for context and peak selection, but emit each center once.
    margin = _CONTEXT + 15
    for start in range(0, len(frames), _BLOCK):
        offset = max(0, start - margin)
        part = frames[offset:start + _BLOCK + margin]
        if len(part) <= 2 * _CONTEXT:
            continue
        power = _band_power(part)
        for i, j in _peaks(power, settings.sensitivity):
            if not start <= offset + i < start + _BLOCK:
                continue
            band = power[:, j]
            # In the lowest bands, reject recurring peaks from a voiced sound.
            if j < 3 and max(band[i - 48:i - 9].max(), band[i + 10:i + 49].max()) > 0.4 * band[i]:
                continue
            if _is_short_burst(band, i, limit):
                yield (offset + i + 4) * hop


def _repair_ceiling(
    background: NDArray[np.float64], close: NDArray[np.float64], high: NDArray[np.bool_],
) -> NDArray[np.float64]:
    """Keep a louder sound several milliseconds away from masking a short click."""
    import numpy as np

    ceiling: NDArray[np.float64] = 1.15 * np.max(background, axis=0)
    local = np.max(np.abs(np.fft.rfft(close)), axis=0)
    # When the outer frames have at least 6 dB more high-frequency energy,
    # cap only those frequencies using the louder side immediately nearby.
    if np.max(np.sum(background[:, high] ** 2, axis=1)) > 4 * np.sum(local[high] ** 2):
        ceiling[high] = np.minimum(ceiling[high], 2 * local[high])
    return ceiling


def suppress_resonances(
    source: list[float], filtered: list[float], rate: int, settings: DeclickSettings,
) -> list[float]:
    """Limit short ringing clicks without replacing the speech under them."""
    import numpy as np

    dry = np.asarray(source)
    centers = list(_centers(dry, rate, settings))
    if not centers:
        return filtered
    wet = np.asarray(filtered, dtype=np.float64)
    radius = round(rate * 0.0025)
    index = np.arange(-radius, radius)
    window = np.hanning(2 * radius)
    step = round(radius / 3)
    frames = np.arange(-3, 4)[:, None] * step + index
    offsets = np.rint(rate * np.array([4.5, 6, 7.5, 9]) / 1000).astype(int)
    context = np.concatenate((-offsets, offsets))[:, None] + index
    close = np.array([-1, 1])[:, None] * round(rate * 0.003) + index
    taper = np.clip((settings.max_click_ms / 2 - np.abs(frames) * 1000 / rate) / 0.8, 0, 1)
    weights = window * taper * (step / (window @ window))
    frequencies = np.fft.rfftfreq(2 * radius, 1 / rate)
    high = frequencies >= 3000
    voice = frequencies < 1650
    for center in centers:
        nearby = dry[center + context]
        area = slice(center - radius, center + radius)
        # Leave isolated, high-crest ticks to the original impulse filter.
        if np.max(np.abs(dry[area])) > 4 * np.max(np.abs(nearby)) and not np.array_equal(dry[area], wet[area]):
            continue
        background = np.abs(np.fft.rfft(nearby * window))
        ceiling = _repair_ceiling(background, dry[center + close] * window, high)
        spectrum = np.fft.rfft(wet[center + frames] * window)
        excess = 1 - np.minimum(1, ceiling / np.maximum(1e-10, np.abs(spectrum))) ** 2
        # A simultaneous low-frequency attack can be a consonant. Spare the
        # midrange too when the voice energy doubles relative to both sides.
        attack = np.sum(np.abs(spectrum[len(frames) // 2, voice]) ** 2)
        onset = attack > 2 * np.max(np.sum(background[:, voice] ** 2, axis=1))
        excess[:, frequencies < 4000 if onset else voice] = 0
        removed = np.fft.irfft(spectrum * excess)
        np.add.at(wet, center + frames, -0.95 * weights * removed)
    result: list[float] = wet.tolist()
    return result
