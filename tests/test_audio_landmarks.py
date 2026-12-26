"""Independent frequency, stereo and splice checks against known sample indices."""

from __future__ import annotations

import math
import wave
from array import array
from pathlib import Path

import pytest

from anki_audio_quick_editor.audio_processor import (
    render_audio_region_deleted,
    render_audio_region_kept,
)
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.prosody_fallback import analyze_with_fallback
from anki_audio_quick_editor.prosody_praat import analyze_with_praat
from tests.pitch_signal import PLATEAUS, write_pitch_signal

pytestmark = pytest.mark.allow_managed_runtime


@pytest.mark.parametrize("engine", ["fallback", pytest.param("praat", marks=pytest.mark.praat)])
def test_pitch_accuracy_and_voicing_follow_source_time(tmp_path: Path, engine: str) -> None:
    source = tmp_path / "landmarks.wav"
    write_pitch_signal(source, gap=True)
    config = AudioProcessingConfig(graph_connect_short_dropouts_ms=0, graph_smoothness="raw")
    analyze = analyze_with_praat if engine == "praat" else analyze_with_fallback
    track = analyze(source, config)
    gap = [p for p in track.points if 1420 <= p.time_ms < 1530]
    assert gap
    assert all(not p.voiced and p.pitch_hz is None for p in gap)
    start = 0
    for end, hz in PLATEAUS:
        points = [p for p in track.points if start + 65 <= p.time_ms < end - 65 and not 1280 < p.time_ms < 1670]
        correct = [p for p in points if p.voiced and p.pitch_hz and abs(1200 * math.log2(p.pitch_hz / hz)) <= 50]
        assert points
        assert len(correct) / len(points) >= 0.95, (engine, start, end, points)
        start = end


@pytest.mark.parametrize(("left", "right"), [(0, 300), (300, 700), (700, 1000)])
@pytest.mark.parametrize("keep", [False, True])
def test_stereo_splice_preserves_every_sample_outside_cut_fades(tmp_path: Path, left: int, right: int, keep: bool) -> None:
    source, output = tmp_path / "source.wav", tmp_path / "result.wav"
    signal = array("h", (v for i in range(16000) for v in (i, -i))).tobytes()
    with wave.open(str(source), "wb") as writer:
        writer.setparams((2, 2, 16000, 0, "NONE", "not compressed"))
        writer.writeframes(signal)
    render = render_audio_region_kept if keep else render_audio_region_deleted
    render(source, left, right, AudioProcessingConfig(output_format="wav"), output_path=output)
    with wave.open(str(output), "rb") as reader:
        assert (reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) == (2, 2, 16000)
        actual = reader.readframes(reader.getnframes())
    a, b = left * 16, right * 16
    ranges = [(a, b)] if keep else [(0, a), (b, 16000)]
    offset = 0
    for start, end in ranges:
        if start == end:
            continue
        frames = end - start
        segment = array("h", actual[4 * offset:4 * (offset + frames)])
        fade_in = 48 if start else 0
        fade_out = 48 if end < 16000 else 0
        assert segment[2 * fade_in:2 * (frames - fade_out)].tobytes() == signal[
            4 * (start + fade_in):4 * (end - fade_out)
        ]
        for index in (*range(fade_in), *range(frames - fade_out, frames)):
            gain = min(index, frames - index) / 48
            expected = (start + index) * gain
            assert segment[2 * index] == pytest.approx(expected, abs=1)
            assert segment[2 * index + 1] == pytest.approx(-expected, abs=1)
        offset += frames
    assert len(actual) == 4 * offset
