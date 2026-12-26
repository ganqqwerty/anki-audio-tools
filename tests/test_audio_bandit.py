"""Check the transform and session lifetime without downloading weights."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from anki_audio_quick_editor import audio_bandit as bandit
from anki_audio_quick_editor import runtime_bandit as runtime
from anki_audio_quick_editor.errors import AudioProcessingError
from anki_audio_quick_editor.runtime_manifest import RuntimeInstallError, RuntimePack


class _PassThrough:
    def run(self, spectrum):
        assert spectrum.flags.c_contiguous
        assert spectrum.dtype == np.float32
        assert spectrum.shape[0] == 1
        assert spectrum.shape[2:] == (1025, 2)
        assert spectrum.shape[1] <= 751
        return spectrum.transpose(0, 2, 1, 3)


@pytest.fixture(autouse=True)
def _clear_model_cache():
    clear = bandit._session.cache_clear
    clear()
    yield
    clear()


@pytest.mark.parametrize("length", [1, 325, 512, 116472, 384000, 384001, 937641])
def test_bandit_roundtrip_preserves_boundaries_and_long_clip_seams(monkeypatch, length):
    data = np.random.default_rng(23).integers(-32768, 32767, size=length, dtype="<i2")
    monkeypatch.setattr(bandit, "_session", _PassThrough)
    result = bandit.separate_dialogue(data.tobytes())
    np.testing.assert_array_equal(np.frombuffer(result, dtype="<i2"), data)


def test_session_reused_across_different_clips(monkeypatch, tmp_path):
    load = Mock(return_value=_PassThrough())
    monkeypatch.setattr(bandit, "BanditSession", load)
    monkeypatch.setattr(bandit, "find_onnx_library", lambda *_: tmp_path / "lib")
    monkeypatch.setattr(bandit, "ensure_bandit_model", lambda *_: tmp_path / "model")
    for size in (8000, 12800):
        bandit.separate_dialogue(bytes(size))
    load.assert_called_once_with(tmp_path / "lib", tmp_path / "model")


def test_no_model_loaded_for_invalid_pcm():
    for payload in (b"", b"\x01"):
        with pytest.raises(AudioProcessingError):
            bandit.separate_dialogue(payload)


def test_nonfinite_result_rejected(monkeypatch):
    fake = Mock()
    fake.run.side_effect = lambda x: np.full_like(x.transpose(0, 2, 1, 3), np.nan)
    monkeypatch.setattr(bandit, "_session", lambda: fake)
    with pytest.raises(AudioProcessingError, match="invalid"):
        bandit.separate_dialogue(bytes(24000))


def test_download_failure_does_not_poison_next_run(monkeypatch):
    load = Mock(side_effect=[RuntimeInstallError("bad checksum"), Path("model")])
    monkeypatch.setattr(bandit, "find_onnx_library", lambda *_: Path("lib"))
    monkeypatch.setattr(bandit, "ensure_bandit_model", load)
    monkeypatch.setattr(bandit, "BanditSession", lambda *_: _PassThrough())
    with pytest.raises(AudioProcessingError, match="bad checksum"):
        bandit.separate_dialogue(bytes(8000))
    assert bandit.separate_dialogue(bytes(8000)) == bytes(8000)


def test_bandit_cache_is_verified_and_repaired(monkeypatch, tmp_path):
    content = b"test speech graph"
    pack = RuntimePack("test.onnx", "https://example.org/model", hashlib.sha256(content).hexdigest(), len(content))
    monkeypatch.setattr(runtime, "BANDIT_MODEL", pack)
    fetch = Mock(side_effect=[io.BytesIO(content), io.BytesIO(b"!" * len(content)), io.BytesIO(content)])
    monkeypatch.setattr("urllib.request.urlopen", fetch)
    assert not runtime.bandit_model_ready(tmp_path)
    path = runtime.ensure_bandit_model(tmp_path)
    assert runtime.bandit_model_ready(tmp_path)
    assert runtime.ensure_bandit_model(tmp_path) == path
    assert fetch.call_count == 1
    path.write_bytes(b"?" * len(content))
    assert not runtime.bandit_model_ready(tmp_path)
    with pytest.raises(RuntimeInstallError, match="checksum"):
        runtime.ensure_bandit_model(tmp_path)
    assert not path.exists()
    assert not list(path.parent.glob("*.download"))
    assert runtime.ensure_bandit_model(tmp_path).read_bytes() == content


def test_onnx_lookup_prefers_managed_and_falls_back_to_development(monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "current_platform_key", lambda: "windows-x86_64")
    managed = tmp_path / "managed" / "onnxruntime.dll"
    bundled = tmp_path / "bin" / "windows-x86_64" / "onnxruntime.dll"
    monkeypatch.setattr(runtime, "managed_tool_path", lambda *_: managed.with_name("sherpa-spleeter.exe"))
    with pytest.raises(RuntimeInstallError, match="ONNX"):
        runtime.find_onnx_library(tmp_path)
    for path in (bundled, managed):
        path.parent.mkdir(parents=True)
        path.touch()
        assert runtime.find_onnx_library(tmp_path) == path
    monkeypatch.setattr(runtime, "current_platform_key", lambda: None)
    with pytest.raises(RuntimeInstallError):
        runtime.find_onnx_library(tmp_path)


def test_session_load_failure_releases_native_handles(monkeypatch, tmp_path):
    from anki_audio_quick_editor import audio_bandit_session as native

    api = Mock()
    api.create_session.side_effect = RuntimeError("invalid graph")
    monkeypatch.setattr(native, "_Ort", lambda _path: api)
    with pytest.raises(RuntimeError, match="invalid graph"):
        native.BanditSession(tmp_path / "lib", tmp_path / "model")
    api.release_env.assert_called_once()
    api.release_memory.assert_called_once()
    api.release_options.assert_called_once()
    api.release_session.assert_not_called()


def test_session_run_failure_releases_both_tensors(monkeypatch, tmp_path):
    from anki_audio_quick_editor import audio_bandit_session as native

    api = Mock()
    api.run.side_effect = RuntimeError("inference failed")
    monkeypatch.setattr(native, "_Ort", lambda _path: api)
    session = native.BanditSession(tmp_path / "lib", tmp_path / "model")
    with pytest.raises(RuntimeError, match="inference failed"):
        session.run(np.zeros((1, 2, 1025, 2), dtype=np.float32))
    assert api.release_tensor.call_count == 2
    api.disable_cpu_arena.assert_called_once()


def test_session_copies_native_error_and_releases_status():
    from anki_audio_quick_editor import audio_bandit_session as native

    api = native._Ort.__new__(native._Ort)
    api.release_status = Mock()
    api.message = Mock(return_value=b"bad tensor shape")
    api.check(None)
    with pytest.raises(RuntimeError, match="bad tensor shape"):
        api.check(42)
    api.release_status.assert_called_once_with(42)
