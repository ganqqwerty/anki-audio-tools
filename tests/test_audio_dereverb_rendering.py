"""De-reverb must keep the source and any existing destination safe on failure."""
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from anki_audio_quick_editor import audio_dereverb as rendering
from anki_audio_quick_editor import audio_dereverb_engines as engines
from anki_audio_quick_editor.audio_dereverb_pcm import read_pcm16, write_pcm16
from anki_audio_quick_editor.audio_dereverb_settings import DereverbSettings
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.errors import AudioProcessingError


@pytest.mark.parametrize("platform", ["macos-arm64", "macos-x86_64"])
def test_tool_restores_execute_permission_after_anki_zip_extraction(tmp_path, monkeypatch, platform):
    archive = tmp_path / "addon.zip"
    entry = zipfile.ZipInfo(f"{platform}/localvqe")
    entry.external_attr = 0o100755 << 16
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr(entry, b"native binary")
    with zipfile.ZipFile(archive) as package:
        package.extractall(tmp_path / "installed")
    monkeypatch.setattr(engines, "ASSET_ROOT", tmp_path / "installed")
    monkeypatch.setattr(engines, "current_platform_key", lambda: platform)
    tool = engines.bundled_dereverb_tool("localvqe")
    assert tool.stat().st_mode & 0o100


def test_render_rejects_source_as_destination(tmp_path):
    source = tmp_path / "voice.wav"
    source.write_bytes(b"original")
    with pytest.raises(AudioProcessingError, match="separate output"):
        rendering.render_dereverb_audio(source, AudioProcessingConfig(), source)
    assert source.read_bytes() == b"original"


@pytest.mark.parametrize("failed_stage", ["decode", "engine", "encode", "probe"])
def test_failed_render_preserves_both_files(monkeypatch, tmp_path, failed_stage):
    source, output = tmp_path / "source.wav", tmp_path / "output.wav"
    source.write_bytes(b"source")
    output.write_bytes(b"previous output")
    monkeypatch.setattr(rendering, "find_ffmpeg", lambda _: Path("ffmpeg"))
    monkeypatch.setattr(rendering, "resolve_output_policy", lambda *_a, **_k: SimpleNamespace(extension=".wav"))
    monkeypatch.setattr(rendering, "codec_args_for_output_policy", lambda _: ("-c:a", "pcm_s16le"))

    def stage(command, _observer):
        name = "decode" if command[-1].endswith("decoded.wav") else "encode"
        Path(command[-1]).write_bytes(b"partial")
        if name == failed_stage:
            raise AudioProcessingError(name)

    def process(_source, destination, *_args):
        if failed_stage == "engine":
            raise AudioProcessingError("engine")
        destination.write_bytes(b"processed")

    def probe(*_args):
        raise AudioProcessingError("probe")

    monkeypatch.setattr(rendering, "run_dereverb_stage", stage)
    monkeypatch.setattr(rendering, "process_dereverb_wav", process)
    monkeypatch.setattr(rendering, "probe_duration_ms", probe)
    with pytest.raises(AudioProcessingError, match=failed_stage):
        rendering.render_dereverb_audio(source, AudioProcessingConfig(), output)
    assert source.read_bytes() == b"source"
    assert output.read_bytes() == b"previous output"
    assert not list(tmp_path.glob(".aqe_dereverb_*"))


def test_truncated_engine_output_is_not_padded_into_apparent_success(monkeypatch, tmp_path):
    source, output = tmp_path / "source.wav", tmp_path / "output.wav"
    write_pcm16(source, [[.1] * 1600], 16000)
    monkeypatch.setattr(engines, "_process_channel", lambda *_args: [.1] * 100)
    with pytest.raises(AudioProcessingError, match="incomplete audio"):
        engines.process_dereverb_wav(source, output, DereverbSettings(), Path("ffmpeg"))
    assert not output.exists()
    assert len(read_pcm16(source)[0][0]) == 1600


@pytest.mark.parametrize("algorithm", ["nara_wpe", "localvqe", "cathar"])
def test_zero_mix_preserves_stereo_pcm_without_starting_engine(tmp_path, monkeypatch, algorithm):
    source, output = tmp_path / "source.wav", tmp_path / "output.wav"
    write_pcm16(source, [[.1] * 1600, [-.2] * 1600], 44100)
    monkeypatch.setattr(engines, "run_dereverb_stage", lambda *_args: pytest.fail("Zero mix started an engine"))
    engines.process_dereverb_wav(source, output, DereverbSettings(algorithm=algorithm, mix=0), Path("ffmpeg"))
    assert source.read_bytes() == output.read_bytes()
