"""Bandit v2 multilingual speech extraction on 48 kHz mono PCM."""

from __future__ import annotations

import logging
import threading
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from .audio_bandit_session import BanditSession
from .errors import AudioProcessingError
from .runtime_bandit import ensure_bandit_model, find_onnx_library

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

logger = logging.getLogger(__name__)
_FFT = 2048
_HOP = 512
_CHUNK = 8 * 48000
_OVERLAP = 48000
_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _session() -> BanditSession:
    root = Path(__file__).resolve().parent
    library = find_onnx_library(root)
    model = ensure_bandit_model(root)
    logger.info("Loading Bandit v2 speech model with %s", library)
    return BanditSession(library, model)


def _extract_window(session: BanditSession, samples: NDArray[np.float32]) -> NDArray[np.float32]:
    import numpy as np

    # Match the checkpoint's centered, energy-normalized periodic Hann STFT.
    window = np.hanning(_FFT + 1)[:-1].astype(np.float32)
    scale = np.linalg.norm(window)
    padded = np.pad(samples, _FFT // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, _FFT)[::_HOP]
    spectrum = np.ascontiguousarray(np.fft.rfft(frames * window).astype(np.complex64) / scale)
    pairs = spectrum.view(np.float32).reshape(1, len(frames), _FFT // 2 + 1, 2)
    speech = session.run(pairs)[0]
    restored = np.fft.irfft((speech[..., 0] + 1j * speech[..., 1]).T * scale, n=_FFT) * window
    output = np.zeros_like(padded)
    weights = np.zeros_like(padded)
    squared = window ** 2
    for index, frame in enumerate(restored):
        start = index * _HOP
        output[start:start + _FFT] += frame
        weights[start:start + _FFT] += squared
    valid = slice(_FFT // 2, _FFT // 2 + len(samples))
    return output[valid] / weights[valid]


def _extract(session: BanditSession, samples: NDArray[np.float32]) -> NDArray[np.float32]:
    import numpy as np

    if len(samples) <= _CHUNK:
        return _extract_window(session, samples)
    # Bound model memory on long recordings. Fade the shared second to avoid
    # a step when adjacent windows disagree near a boundary.
    output = np.empty_like(samples)
    fade = np.linspace(0, 1, _OVERLAP, dtype=np.float32)
    for start in range(0, len(samples) - _OVERLAP, _CHUNK - _OVERLAP):
        chunk = _extract_window(session, samples[start:start + _CHUNK])
        if start:
            chunk[:_OVERLAP] *= fade
            chunk[:_OVERLAP] += (1 - fade) * output[start:start + _OVERLAP]
        output[start:start + len(chunk)] = chunk
    return output


def separate_dialogue(samples: bytes) -> bytes:
    """Extract speech from signed 16-bit little-endian mono audio at 48 kHz."""
    if not samples or len(samples) % 2:
        raise AudioProcessingError("Dialogue requires complete PCM samples.")
    try:
        import numpy as np

        signal = np.frombuffer(samples, dtype="<i2").astype(np.float32) / np.float32(32768)
        # Serialize first use and keep simultaneous jobs from multiplying peak memory.
        with _LOCK:
            result = _extract(_session(), signal)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        raise AudioProcessingError(f"Dialogue extraction failed: {exc}") from exc
    if not np.isfinite(result).all():
        raise AudioProcessingError("Dialogue returned invalid samples.")
    peak = float(np.max(np.abs(result)))
    gain = 32768 if peak <= 1 else 32767 / peak
    pcm = np.asarray(np.rint(result * gain).clip(-32768, 32767), dtype="<i2")
    return pcm.tobytes()
