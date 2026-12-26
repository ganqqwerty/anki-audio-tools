"""Signal checks against the original Anti-Chavk Open effects."""

import math

import pytest

from anki_audio_quick_editor.audio_declick_dsp import process_declick
from anki_audio_quick_editor.audio_declick_settings import DeclickSettings

ENGINES = ("speech", "decrackle", "declicker")


def _speech_with_clicks(rate):
    size = rate // 10 + 7
    tone = [
        0.03 * math.sin(math.tau * 173 * i / rate) * math.sin(math.pi * i / size) ** 2
        for i in range(size)
    ]
    noisy = tone.copy()
    noisy[rate // 40] += 0.48
    for i in range(rate // 200):
        t = i / rate
        noisy[rate // 16 + i] += 0.32 * math.exp(-1250 * t) * math.sin(math.tau * 5200 * t)
    return noisy, tone


@pytest.mark.parametrize(("engine", "reference"), [
    ("speech", [0.01333451, 0.03597307, -0.03282106, -0.00292878]),
    ("decrackle", [0.04468420, 0.01437157, 0.01046830, 0.04841316]),
    ("declicker", [0.03139704, -0.03784069, -0.10533479, -0.05090147]),
])
def test_matches_original_effect_after_removing_its_delay(engine, reference):
    # Original OpenEffects.hpp, open_effects_test --render with 576 zero
    # frames appended for lookahead. Measure both a single tick and a burst.
    noisy, _ = _speech_with_clicks(48000)
    output, = process_declick([noisy], 48000, DeclickSettings(algorithm=engine))
    assert [output[i] for i in (1200, 3002, 3010, 3047)] == pytest.approx(reference, abs=1e-6)


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("rate", [16000, 44100, 96000])
def test_reduces_clicks_and_keeps_unaffected_audio_and_timing(engine, rate):
    noisy, clean = _speech_with_clicks(rate)
    source = noisy.copy()
    output, other = process_declick([noisy, clean], rate, DeclickSettings(algorithm=engine))
    assert other == clean
    assert noisy == source
    assert len(output) == len(source)
    assert output[:rate // 50] == clean[:rate // 50]
    assert output[-rate // 50:] == clean[-rate // 50:]
    error = sum((a - b) ** 2 for a, b in zip(output, clean, strict=True))
    original = sum((a - b) ** 2 for a, b in zip(source, clean, strict=True))
    assert error < 0.7 * original


@pytest.mark.parametrize("engine", ENGINES)
def test_maximum_duration_spares_long_bursts_and_mix_is_linear(engine):
    noisy, _ = _speech_with_clicks(48000)
    short = DeclickSettings(algorithm=engine, max_click_ms=1)
    full, = process_declick([noisy], 48000, short)
    assert full[1200] < 0.1
    assert full[2400:] == noisy[2400:]
    half, = process_declick([noisy], 48000, DeclickSettings(algorithm=engine, max_click_ms=1, strength=50))
    assert half[1200] == pytest.approx((noisy[1200] + full[1200]) / 2)
    assert process_declick([noisy], 48000, DeclickSettings(algorithm=engine, strength=0)) == [noisy]


def test_sensitivity_controls_quiet_tick_detection():
    source = [0.0] * 1600
    source[800] = 0.002
    assert process_declick([source], 16000, DeclickSettings(sensitivity=0)) == [source]
    assert process_declick([source], 16000, DeclickSettings(sensitivity=100)) == [[0.0] * len(source)]


@pytest.mark.parametrize("engine", ENGINES)
def test_short_clips_and_last_frame(engine):
    settings = DeclickSettings(algorithm=engine)
    assert process_declick([[]], 8000, settings) == [[]]
    assert process_declick([[0.0] * 3], 192000, settings) == [[0.0] * 3]
    source = [0.0] * 75 + [0.7]
    result, = process_declick([source], 48000, settings)
    assert len(result) == len(source)
    assert abs(result[-1]) < 0.2


@pytest.mark.parametrize(("channels", "rate", "algorithm"), [
    ([[], [], []], 48000, "speech"),
    ([[0.0], []], 48000, "speech"),
    ([[0.0]], 2000, "speech"),
    ([[0.0]], 16000, "izotope"),
])
def test_rejects_unsupported_inputs(channels, rate, algorithm):
    with pytest.raises(ValueError, match="Mouth"):
        process_declick(channels, rate, DeclickSettings(algorithm=algorithm))
