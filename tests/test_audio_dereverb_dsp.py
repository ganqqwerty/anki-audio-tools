"""Regression checks for speech de-reverb alignment and signal preservation."""

import math
from pathlib import Path

import pytest

from anki_audio_quick_editor.audio_dereverb_dsp import blend_audio, wpe_dereverb


def test_zero_mix_preserves_original_samples_exactly():
    original = [0.2, -0.4, 0.1]
    assert blend_audio(original, [0.8, 0.2, -0.5], 0) == original


def test_blend_rejects_nonfinite_engine_output():
    with pytest.raises(ValueError, match="finite"):
        blend_audio([0.1, 0.2], [float("nan"), 0.3], 0.5)


@pytest.mark.parametrize("length", [0, 1, 17, 1023, 32000])
def test_wpe_preserves_silence_and_short_clips(length):
    signal = [0.0] * length
    assert wpe_dereverb(signal, 16000, taps=10, delay=3, iterations=3) == signal


def test_wpe_keeps_length_and_finite_output_for_speech_like_bursts():
    signal = [
        0.2 * math.sin(2 * math.pi * 173 * n / 16000) * (n % 8000 < 5000)
        for n in range(24007)
    ]
    result = wpe_dereverb(signal, 16000, taps=10, delay=3, iterations=3)
    assert len(result) == len(signal)
    assert all(math.isfinite(value) for value in result)
    assert max(abs(value) for value in result) > 0.01


def test_blend_prevents_overload_without_flattening_peaks():
    result = blend_audio([0.5, 0.25], [2.0, 1.0], 1.0)
    assert max(result) <= 1
    assert result[0] == pytest.approx(2 * result[1])


@pytest.fixture(autouse=True)
def _activate_pure_python_vendor(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "addon/anki_audio_quick_editor/vendor"))
