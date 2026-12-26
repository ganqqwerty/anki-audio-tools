"""Bind the Bandit speech graph to the same ONNX Runtime library as Sherpa."""

from __future__ import annotations

import ctypes as ct
import os
import weakref
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

_P = ct.c_void_p
_SIZE = ct.c_size_t
_NAME = ct.c_char_p
_INT = ct.c_int
_API_VERSION = 24


class _Ort:
    """Small subset of the stable OrtApi v24 C function table."""

    def __init__(self, library: Path) -> None:
        self.library = ct.CDLL(str(library))
        get_base = self.library.OrtGetApiBase
        get_base.argtypes = []
        get_base.restype = ct.POINTER(_P)
        get_api = ct.CFUNCTYPE(ct.POINTER(_P), ct.c_uint32)(get_base()[0])
        api = get_api(_API_VERSION)
        if not api:
            raise RuntimeError("Dialogue needs ONNX Runtime 1.24 or newer.")

        # Zero-based OrtApi slots in microsoft/onnxruntime v1.24.4,
        # include/onnxruntime/core/session/onnxruntime_c_api.h. All targets are 64-bit.
        self.message = ct.CFUNCTYPE(_NAME, _P)(api[2])
        self.create_env = ct.CFUNCTYPE(_P, _INT, _NAME, _P)(api[3])
        self.create_session = ct.CFUNCTYPE(_P, _P, _P, _P, _P)(api[7])
        self.run = ct.CFUNCTYPE(_P, _P, _P, _P, _P, _SIZE, _P, _SIZE, _P)(api[9])
        self.create_options = ct.CFUNCTYPE(_P, _P)(api[10])
        self.disable_cpu_arena = ct.CFUNCTYPE(_P, _P)(api[19])
        self.set_threads = ct.CFUNCTYPE(_P, _P, _INT)(api[24])
        self.create_tensor = ct.CFUNCTYPE(_P, _P, _P, _SIZE, _P, _SIZE, _INT, _P)(api[49])
        self.cpu_memory = ct.CFUNCTYPE(_P, _INT, _INT, _P)(api[69])
        release = ct.CFUNCTYPE(None, _P)
        self.release_env = release(api[92])
        self.release_status = release(api[93])
        self.release_memory = release(api[94])
        self.release_session = release(api[95])
        self.release_tensor = release(api[96])
        self.release_options = release(api[100])

    def check(self, status: int | None) -> None:
        """Copy the native error text before freeing its owner."""
        if status:
            try:
                raise RuntimeError(self.message(status).decode("utf-8", errors="replace"))
            finally:
                self.release_status(status)


class BanditSession:
    """Own one CPU session. Input and output memory belongs to NumPy."""

    def __init__(self, library: Path, model: Path) -> None:
        self._api = api = _Ort(library)
        self._session = _P()
        self._memory = _P()
        env = _P()
        options = _P()
        path = ct.c_wchar_p(str(model)) if os.name == "nt" else _NAME(os.fsencode(model))
        with ExitStack() as cleanup:
            api.check(api.create_env(3, b"aqe-dialogue", ct.byref(env)))
            cleanup.callback(api.release_env, env)
            api.check(api.cpu_memory(1, 0, ct.byref(self._memory)))
            cleanup.callback(api.release_memory, self._memory)
            api.check(api.create_options(ct.byref(options)))
            try:
                # Cache the model without retaining the largest clip's scratch buffers.
                api.check(api.disable_cpu_arena(options))
                api.check(api.set_threads(options, 1))
                api.check(api.create_session(env, path, options, ct.byref(self._session)))
                cleanup.callback(api.release_session, self._session)
            finally:
                api.release_options(options)
            # A daemon worker can still be inside Run when Python shuts down.
            # Only release this session once the last caller has dropped it.
            weakref.finalize(self, cleanup.pop_all().close).atexit = False  # type: ignore[misc]  # writable property on slotted finalize

    def _tensor(self, data: NDArray[np.float32], cleanup: ExitStack) -> ct.c_void_p:
        handle = _P()
        shape = (ct.c_int64 * data.ndim)(*data.shape)
        # ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT = 1
        self._api.check(self._api.create_tensor(
            self._memory, data.ctypes.data, data.nbytes, shape, data.ndim, 1, ct.byref(handle),
        ))
        cleanup.callback(self._api.release_tensor, handle)
        return handle

    def run(self, spectrum: NDArray[np.float32]) -> NDArray[np.float32]:
        """Map complex pairs from [batch, frames, bins, 2] to [batch, bins, frames, 2]."""
        import numpy as np

        spectrum = np.ascontiguousarray(spectrum, dtype=np.float32)
        batch, frames, bins, pair = spectrum.shape
        output = np.empty((batch, bins, frames, pair), dtype=np.float32)
        with ExitStack() as cleanup:
            source = self._tensor(spectrum, cleanup)
            target = self._tensor(output, cleanup)
            self._api.check(self._api.run(
                self._session, None, ct.byref(_NAME(b"spec")), ct.byref(source), 1,
                ct.byref(_NAME(b"speech")), 1, ct.byref(target),
            ))
        return output
