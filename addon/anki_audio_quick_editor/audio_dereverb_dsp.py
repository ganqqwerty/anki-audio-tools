"""Sample-aligned speech de-reverb DSP, independent of Anki and media writes."""

from __future__ import annotations

import math
from typing import cast


def blend_audio(original: list[float], processed: list[float], mix: float) -> list[float]:
    """Blend aligned samples and scale overloads without hard clipping."""
    if len(original) != len(processed):
        raise ValueError("De-reverb changed the number of audio samples")
    if not all(math.isfinite(value) for value in processed):
        raise ValueError("De-reverb output must contain only finite samples")
    if mix == 0:
        return list(original)
    blended = [dry * (1 - mix) + wet * mix for dry, wet in zip(original, processed, strict=True)]
    peak = max((abs(value) for value in blended), default=0)
    if peak > 0.999:
        blended = [value * 0.999 / peak for value in blended]
    return blended


def wpe_dereverb(
    signal: list[float], sample_rate: int, *, taps: int, delay: int, iterations: int,
) -> list[float]:
    """Run the pinned NARA-WPE NumPy core with full-band, padded STFT audio."""
    import numpy as np
    from nara_wpe.wpe import wpe_v8

    fft_size = 2 ** math.ceil(math.log2(max(256, sample_rate * 0.032)))
    hop = fft_size // 4
    if len(signal) < fft_size or max(map(abs, signal), default=0) < 1e-7:
        return list(signal)
    padded = np.pad(np.asarray(signal, dtype=np.float64), (fft_size, fft_size))
    window = np.hanning(fft_size)
    frames = np.lib.stride_tricks.sliding_window_view(padded, fft_size)[::hop]
    spectra = np.fft.rfft(frames * window, axis=-1).T[:, None, :]
    if spectra.shape[-1] <= taps + delay + 2:
        return list(signal)
    cleaned = wpe_v8(spectra, taps=taps, delay=delay, iterations=iterations)
    reconstructed = np.fft.irfft(cleaned[:, 0, :].T, n=fft_size, axis=-1)
    output = np.zeros_like(padded)
    weights = np.zeros_like(padded)
    for index, frame in enumerate(reconstructed):
        offset = index * hop
        output[offset:offset + fft_size] += frame * window
        weights[offset:offset + fft_size] += window * window
    output /= np.maximum(weights, 1e-12)
    return cast(list[float], output[fft_size:fft_size + len(signal)].tolist())
