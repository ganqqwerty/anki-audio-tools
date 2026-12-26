"""PCM regressions for automatic and manual cuts, using the real renderers."""

from __future__ import annotations

import json
import math
import wave
from array import array
from itertools import pairwise
from pathlib import Path

import pytest

from anki_audio_quick_editor.audio_processor import (
    render_audio,
    render_audio_region_deleted,
    render_audio_region_kept,
)
from anki_audio_quick_editor.audio_state import AudioEditState, AudioProcessingConfig
from anki_audio_quick_editor.errors import NoSpeechDetectedError

pytestmark = pytest.mark.allow_managed_runtime


def _write_samples(path: Path, samples: array[int]) -> None:
    with wave.open(str(path), "wb") as writer:
        writer.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        writer.writeframes(samples.tobytes())


def _read_samples(path: Path) -> array[int]:
    with wave.open(str(path), "rb") as reader:
        assert (reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) == (1, 2, 48000)
        return array("h", reader.readframes(reader.getnframes()))


@pytest.mark.parametrize("detector", ["silencedetect", "silero_vad"])
@pytest.mark.parametrize("amplitude", [0, 120])
def test_no_detectable_speech_protects_original_and_destination(
    tmp_path: Path, detector: str, amplitude: int,
) -> None:
    source, output = tmp_path / "quiet.wav", tmp_path / "result.wav"
    _write_samples(source, array("h", (round(amplitude * math.sin(i / 30)) for i in range(48000))))
    original = source.read_bytes()
    output.write_bytes(b"existing audio")
    with pytest.raises(NoSpeechDetectedError, match="would remove the entire clip"):
        render_audio(
            source,
            AudioEditState(source.name, remove_internal_pauses_enabled=True),
            AudioProcessingConfig(pause_detection_algorithm=detector, pause_silencedetect_preprocess_denoise=False),
            output_path=output,
            artifact_root=tmp_path / "artifacts",
        )
    assert source.read_bytes() == original
    assert output.read_bytes() == b"existing audio"
    manifest = json.loads(next(tmp_path.glob("artifacts/*/manifest.json")).read_text())
    assert all(stage["name"] != "render_final_output" for stage in manifest["stages"])


def test_manual_cut_controls_pcm_jump_without_changing_duration(tmp_path: Path) -> None:
    source, output = tmp_path / "tone.wav", tmp_path / "cut.wav"
    samples = array("h", (round(23000 * math.sin(math.tau * 250 * i / 48000)) for i in range(48000)))
    _write_samples(source, samples)
    config = AudioProcessingConfig()
    # The cut jumps directly from the positive peak to the negative peak without fades.
    render_audio_region_deleted(source, 201, 403, config, output_path=output)
    cut = _read_samples(output)
    assert len(cut) == 798 * 48
    assert max(abs(b - a) for a, b in pairwise(cut)) < 1000
    assert cut[:198 * 48] == samples[:198 * 48]
    assert cut[204 * 48:] == samples[406 * 48:]

    render_audio_region_kept(source, 201, 403, config, output_path=output)
    kept = _read_samples(output)
    assert len(kept) == 202 * 48
    assert max(abs(kept[0]), abs(kept[-1])) < 200
    assert kept[3 * 48:-3 * 48] == samples[204 * 48:400 * 48]


def test_automatic_cut_keeps_speech_margins_and_tapers_the_join(tmp_path: Path) -> None:
    source, output = tmp_path / "speech.wav", tmp_path / "cut.wav"
    # A low background that changes polarity across the pause exposes a hard splice.
    samples = array("h", [10000] * 12000 + [160] * 12000 + [-160] * 12000 + [-10000] * 12000)
    _write_samples(source, samples)
    render_audio(
        source,
        AudioEditState(source.name, remove_internal_pauses_enabled=True),
        AudioProcessingConfig(pause_silencedetect_preprocess_denoise=False),
        output_path=output,
        artifact_root=tmp_path / "artifacts",
    )
    cut = _read_samples(output)
    assert len(cut) == 600 * 48
    assert cut[:297 * 48] == samples[:297 * 48]
    assert cut[303 * 48:] == samples[703 * 48:]
    assert abs(cut[14400] - cut[14399]) < 4


def test_automatic_cut_skips_gaps_shorter_than_both_margins(tmp_path: Path) -> None:
    source, output = tmp_path / "brief.wav", tmp_path / "cut.wav"
    samples = array("h", [10000] * 12000 + [0] * 3840 + [-10000] * 12000)
    _write_samples(source, samples)
    render_audio(
        source,
        AudioEditState(source.name, remove_internal_pauses_enabled=True),
        AudioProcessingConfig(
            pause_silencedetect_preprocess_denoise=False,
            pause_silencedetect_min_silence_seconds=0.05,
        ),
        output_path=output,
        artifact_root=tmp_path / "artifacts",
    )
    assert _read_samples(output) == samples
