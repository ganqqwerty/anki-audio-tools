"""Speech controls for clicks that rise gradually instead of starting with a spike."""

import math
import random
import wave
from pathlib import Path

import pytest

from anki_audio_quick_editor.audio_declick_dsp import process_declick
from anki_audio_quick_editor.audio_declick_settings import DeclickSettings
from anki_audio_quick_editor.audio_declick_spectral import _peaks

ENGINES = ("speech", "decrackle", "declicker")


def _vowel(rate: int) -> list[float]:
    harmonics = ((1, 0.12), (3, 0.052), (7, 0.028), (14, 0.012), (21, 0.008), (31, 0.004))
    count = rate // 10
    return [
        math.sin(math.pi * i / count) ** 2
        * sum(amp * math.sin(math.tau * 165 * h * i / rate) for h, amp in harmonics)
        for i in range(count)
    ]


def _add_wet_click(voice: list[float], rate: int) -> list[float]:
    # Model the two strongest bands around 2.129 s in qubodup's CC0 recording
    # https://freesound.org/people/qubodup/sounds/861353/ so the clean vowel is known.
    result = voice.copy()
    count = round(0.0045 * rate)
    for i in range(count):
        phase = math.tau * (i - count / 2) / rate
        burst = 0.8 * math.sin(5170 * phase) + 0.2 * math.sin(5700 * phase)
        result[len(voice) // 2 + i] += 0.145 * math.sin(math.pi * i / count) ** 2 * burst
    return result


def _error(samples: list[float], clean: list[float]) -> float:
    return sum((a - b) ** 2 for a, b in zip(samples, clean, strict=True))


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("rate", [44100, 48000])
def test_reduces_wet_click_over_vowel_without_damaging_clean_channel(engine, rate):
    clean = _vowel(rate)
    clicked = _add_wet_click(clean, rate)
    output, other = process_declick([clicked, clean], rate, DeclickSettings(algorithm=engine))
    assert other == clean
    assert output[:round(0.045 * rate)] == clean[:round(0.045 * rate)]
    assert output[round(0.060 * rate):] == clean[round(0.060 * rate):]
    assert _error(output, clean) < 0.5 * _error(clicked, clean)


@pytest.mark.parametrize("engine", ENGINES)
def test_preserves_sustained_sibilance_with_a_sharp_onset(engine):
    rate = 48000
    count = rate // 25
    ramp = count // 8
    rng = random.Random(7)
    noise = [rng.uniform(-0.04, 0.04) for _ in range(count + 1)]
    hiss = [
        (noise[i + 1] - noise[i]) * min(1, i / ramp, (count - 1 - i) / ramp)
        for i in range(count)
    ]
    pause = [0.0] * (count // 2)
    signal = pause + hiss + pause
    output, = process_declick([signal], rate, DeclickSettings(algorithm=engine))
    assert output == signal


def _mono_48k(fixture: Path) -> list[float]:
    import numpy as np

    with wave.open(str(fixture)) as stream:
        assert stream.getframerate() == 48000
        assert stream.getnchannels() == 1
        assert stream.getsampwidth() == 2
        return (np.frombuffer(stream.readframes(stream.getnframes()), "<i2") / 32768).tolist()


def test_peak_allows_one_frame_between_broad_and_narrow_rises():
    import numpy as np

    # A loud sound 5 ms later changes the broadband baseline one frame
    # before the narrow-band maximum, as in the Steinberg recording.
    for gap in (1, 2):
        power = np.full((220, 6), 1e-7)
        power[:, 4] = 0.001
        power[100, 4] = 0.028
        power[100 - gap, 4] = 0.016
        power[100 - gap, 3] = 0.008
        power[115:132, 3] = 0.029
        peaks = [i for i, _ in _peaks(power, 50) if i < 115]
        assert peaks == ([100] if gap == 1 else [])


@pytest.mark.parametrize("engine", ENGINES)
def test_recorded_click_before_speech_onset_keeps_the_following_sound(engine):
    # Add qubodup's isolated click to a different speaker at 1.24 s.
    fixture = Path(__file__).parents[1] / "e2e/fixtures/audio/3d8ca69aee6_input_48k_mono.wav"
    clean = _mono_48k(fixture)[57120:61920]
    click = _mono_48k(Path(__file__).parent / "fixtures/audio/qubodup-isolated-click.wav")
    start = (len(clean) - len(click)) // 2
    source = clean.copy()
    for i, sample in enumerate(click, start):
        source[i] += sample
    settings = DeclickSettings(algorithm=engine)
    assert process_declick([clean], 48000, settings) == [clean]
    result, = process_declick([source], 48000, settings)
    assert result[:start] == clean[:start]
    assert result[start + len(click):] == clean[start + len(click):]
    assert _error(result, clean) < 0.2 * _error(source, clean)


@pytest.mark.parametrize("engine", ENGINES)
def test_real_wet_clicks_lose_high_frequency_energy_but_keep_voice(engine):
    import numpy as np

    # 1.95-2.55 seconds of qubodup's CC0 Freesound 861353, decoded from
    # https://cdn.freesound.org/previews/861/861353_71257-hq.ogg
    fixture = Path(__file__).parent / "fixtures/audio/qubodup-wet-clicks.wav"
    rate = 48000
    audio = _mono_48k(fixture)
    out, = process_declick([audio], rate, DeclickSettings(algorithm=engine))
    assert len(out) == len(audio)
    assert out[rate // 4:rate // 3] == audio[rate // 4:rate // 3]
    for second in (0.1795, 0.515):
        center = round(second * rate)
        frames = np.stack([audio, out])[:, center - 120:center + 120]
        before, after = np.fft.rfft(frames * np.hanning(240))
        # With 200 Hz bins, compare the click band (3-10 kHz) and the
        # underlying voice (below 1.4 kHz) independently.
        assert np.linalg.norm(after[15:50]) < 0.7 * np.linalg.norm(before[15:50])
        assert np.linalg.norm((after - before)[:7]) < 0.01 * np.linalg.norm(before[:7])


@pytest.mark.parametrize("engine", ENGINES)
def test_default_filter_preserves_voice_band_on_separate_speech_recording(engine):
    import numpy as np

    fixture = Path(__file__).parents[1] / "e2e/fixtures/audio/3d8ca69aee6_input_48k_mono.wav"
    audio = _mono_48k(fixture)
    out, = process_declick([audio], 48000, DeclickSettings(algorithm=engine))
    delta = np.subtract(audio, out)
    # Allow local edits, but keep 99% of the take within one PCM step and
    # the change below 1.4 kHz at least 60 dB below the voice in that band.
    assert np.mean(np.abs(delta) > 1 / 32768) < 0.01
    stop = round(1400 * len(audio) / 48000)
    original = np.fft.rfft(audio)[:stop]
    assert np.linalg.norm(np.fft.rfft(delta)[:stop]) < 0.001 * np.linalg.norm(original)


def test_periodic_voiced_pulses_are_not_isolated_clicks():
    rate = 48000
    signal = [0.0] * (rate // 7)
    for start in range(1000, 4000, 720):
        for j in range(144):
            signal[start + j] = 0.14 * math.sin(math.tau * 2900 * j / rate) * math.sin(math.pi * j / 144) ** 2
    assert process_declick([signal], rate, DeclickSettings()) == [signal]


def test_wet_click_uses_one_mix_and_respects_length_across_analysis_blocks():
    rate = 48000
    voice = _vowel(rate)
    source = _add_wet_click(voice, rate)
    wet, = process_declick([source], rate, DeclickSettings())
    half, = process_declick([source], rate, DeclickSettings(strength=50))
    assert half == pytest.approx([(x + y) / 2 for x, y in zip(source, wet, strict=True)])
    short, = process_declick([source], rate, DeclickSettings(max_click_ms=1))
    assert short == source
    # Move the same burst to straddle a block boundary without changing phase.
    pad = [0.0] * (rate - 2512)
    moved, = process_declick([pad + source], rate, DeclickSettings())
    assert moved[len(pad):] == pytest.approx(wet, abs=1e-9)
    # A final partial block too short for analysis must keep the tail intact.
    fade_in = voice[:rate // 200]
    tail = fade_in + fade_in[::-1]
    extended = source + [0.0] * (rate - len(source)) + tail
    output, = process_declick([extended], rate, DeclickSettings())
    assert output[:len(wet)] == wet
    assert output[len(wet):] == extended[len(wet):]
