"""Typed boundary for the vendored NumPy WPE entry point used by this add-on."""
import numpy as np
from numpy.typing import NDArray

def wpe_v8(
    Y: NDArray[np.complex128],
    taps: int = ...,
    delay: int = ...,
    iterations: int = ...,
    psd_context: int = ...,
    statistics_mode: str = ...,
) -> NDArray[np.complex128]: ...
