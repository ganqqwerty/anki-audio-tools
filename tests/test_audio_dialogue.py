"""Dialogue keeps timing and never publishes a failed or nearly silent result."""

from __future__ import annotations

import wave
from array import array
from pathlib import Path
from types import SimpleNamespace

import pytest

from anki_audio_quick_editor import audio_dialogue as dialogue
from anki_audio_quick_editor.audio_output_policy import probe_audio_metadata
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.errors import AudioProcessingError, NoSpeechDetectedError
from anki_audio_quick_editor.i18n import t

pytestmark = pytest.mark.allow_managed_runtime


def _wav(path: Path, amplitude: int = 8000, *, rate: int = 48000, channels: int = 1, frames: int = 4800) -> None:
    with wave.open(str(path), "wb") as clip:
        clip.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
        clip.writeframes(array("h", [amplitude] * (channels * frames)))


def test_dialogue_resamples_to_model_format_and_restores_source_layout(tmp_path, monkeypatch):
    source, target = tmp_path / "source.wav", tmp_path / "output.wav"
    # Two resamples would round the length up by a frame without a final trim.
    _wav(source, rate=44100, channels=2, frames=73728)
    original = source.read_bytes()
    commands: list[tuple[str, ...]] = []

    def separate(pcm: bytes) -> bytes:
        assert len(pcm) == 80249 * 2
        assert min(array("h", pcm)) > 7500
        return array("h", [-4000] * 80249).tobytes()

    monkeypatch.setattr(dialogue, "separate_dialogue", separate)
    result = dialogue.render_dialogue_audio(source, AudioProcessingConfig(ffmpeg_path=""), target, commands.append)

    assert result.output_path == target
    assert result.duration_ms == 1672
    assert len(commands) == 2
    assert result.command == commands[-1]
    assert not Path(commands[0][-1]).exists()
    assert source.read_bytes() == original
    with wave.open(str(target), "rb") as clip:
        assert (clip.getnchannels(), clip.getframerate(), clip.getnframes()) == (2, 44100, 73728)
        samples = array("h", clip.readframes(73728))
        assert max(samples) < -2000
        assert samples[::2] == samples[1::2]


def test_dialogue_creates_temporary_output_in_requested_format(tmp_path, monkeypatch):
    source = tmp_path / "source.wav"
    _wav(source)
    config = AudioProcessingConfig(ffmpeg_path="", output_format="flac")
    monkeypatch.setattr(dialogue, "separate_dialogue", lambda samples: samples)
    result = dialogue.render_dialogue_audio(source, config)
    try:
        assert result.output_path.suffix == ".flac"
        assert probe_audio_metadata(result.output_path, config).codec_name == "flac"
        assert result.duration_ms == 100
    finally:
        result.output_path.unlink()


@pytest.mark.parametrize("filename", ["voice.flac", "unsupported.wav"])
def test_dialogue_uses_decoded_length_without_a_pcm_header(tmp_path, filename):
    source = tmp_path / filename
    source.write_bytes(b"compressed audio")
    assert dialogue._source_length_filter(source) == "anull"


@pytest.mark.parametrize(
    ("source_level", "result_level"),
    [(0, 0), (300, 10), (8000, 140), (8000, 0)],
)
def test_near_silent_dialogue_is_rejected_before_encoding(
    source_level, result_level, tmp_path, monkeypatch,
):
    source, target = tmp_path / "source.wav", tmp_path / "out.wav"
    _wav(source, source_level)
    original = source.read_bytes()
    target.write_bytes(b"previous")
    commands: list[tuple[str, ...]] = []
    monkeypatch.setattr(dialogue, "separate_dialogue", lambda pcm: array("h", [result_level] * (len(pcm) // 2)).tobytes())

    with pytest.raises(NoSpeechDetectedError) as caught:
        dialogue.render_dialogue_audio(source, AudioProcessingConfig(ffmpeg_path=""), target, commands.append)

    assert str(caught.value) == t("error.dialogue_near_silent")
    assert len(commands) == 1
    assert not Path(commands[0][-1]).exists()
    assert target.read_bytes() == b"previous"
    assert source.read_bytes() == original


def test_dialogue_does_not_overwrite_its_source(tmp_path):
    source = tmp_path / "source.wav"
    _wav(source)
    with pytest.raises(AudioProcessingError, match="separate output"):
        dialogue.render_dialogue_audio(source, AudioProcessingConfig(), source)


@pytest.mark.parametrize("failure", ["decode", "empty", "invalid", "model", "length", "encode", "probe"])
def test_dialogue_failure_cleans_up_and_preserves_destination(failure, tmp_path, monkeypatch):
    source, target = tmp_path / "source.wav", tmp_path / "out.wav"
    _wav(source)
    original = source.read_bytes()
    target.write_bytes(b"previous")
    commands: list[tuple[str, ...]] = []

    def stage(command, *_args, **_kwargs):
        path = Path(command[-1])
        stage_name = "decode" if len(commands) == 1 else "encode"
        if stage_name == "decode" and failure != "invalid":
            _wav(path, frames=0 if failure == "empty" else 4800)
        else:
            path.write_bytes(b"partial")
        return SimpleNamespace(returncode=int(stage_name == failure), stderr=failure, stdout="", args=command)

    def separate(pcm):
        if failure == "model":
            raise AudioProcessingError("model")
        return pcm[:-2] if failure == "length" else pcm

    def probe(*_args):
        assert failure == "probe"
        raise AudioProcessingError("probe")

    monkeypatch.setattr(dialogue, "run_external_command", stage)
    monkeypatch.setattr(dialogue, "separate_dialogue", separate)
    monkeypatch.setattr(dialogue, "probe_duration_ms", probe)

    with pytest.raises(AudioProcessingError):
        dialogue.render_dialogue_audio(source, AudioProcessingConfig(ffmpeg_path=""), target, commands.append)

    assert target.read_bytes() == b"previous"
    assert source.read_bytes() == original
    assert commands
    assert all(not Path(command[-1]).exists() for command in commands)
