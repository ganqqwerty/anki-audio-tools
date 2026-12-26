from __future__ import annotations

import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from anki_audio_quick_editor.audio_output_policy import AudioSourceMetadata
from anki_audio_quick_editor.audio_processor import render_voice_only_audio
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.errors import AudioProcessingError
from anki_audio_quick_editor.support import (
    clear_latest_spleeter_support_incident,
    latest_spleeter_support_incident,
)

ACCOMPANIMENT_MODEL = str(Path("/models/accompaniment.fp16.onnx"))
FFMPEG = str(Path("/bin/ffmpeg"))
SPLEETER = str(Path("/bin/sherpa-spleeter"))
VOCALS_MODEL = str(Path("/models/vocals.fp16.onnx"))


def _write_stereo_wav(path: Path, frames: int) -> None:
    with wave.open(str(path), "wb") as output:
        output.setparams((2, 2, 44100, 0, "NONE", "not compressed"))
        output.writeframes(bytes(4 * frames))


def _source_metadata(source_path: Path) -> AudioSourceMetadata:
    return AudioSourceMetadata(
        path=source_path,
        visible_format="mp3",
        codec_name="mp3",
        sample_rate=32000,
        channels=1,
        bit_rate=64000,
        bits_per_raw_sample=None,
        sample_fmt=None,
    )


def test_render_voice_only_audio_runs_prepare_spleeter_and_encode(
    monkeypatch,
    tmp_path: Path,
) -> None:
    clear_latest_spleeter_support_incident()
    calls: list[list[str]] = []
    commands: list[tuple[str, ...]] = []

    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.find_ffmpeg",
        lambda _path: Path("/bin/ffmpeg"),
    )
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.find_spleeter_bundle",
        lambda: (
            Path("/bin/sherpa-spleeter"),
            Path("/models/vocals.fp16.onnx"),
            Path("/models/accompaniment.fp16.onnx"),
        ),
    )
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.probe_duration_ms",
        lambda *_args: 1234,
    )
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.probe_audio_metadata",
        lambda source_path, _config: _source_metadata(source_path),
    )

    def fake_run(
        cmd: list[str],
        capture_output: bool,
        text: bool,
        check: bool,
        timeout: float | None = None,
        **_kwargs: object,
    ) -> SimpleNamespace:
        calls.append(cmd)
        if len(calls) == 1:
            _write_stereo_wav(Path(cmd[-1]), 73206 + 4096)
        if cmd[0] == SPLEETER:
            vocals_arg = next(value for value in cmd if value.startswith("--output-vocals-wav="))
            _write_stereo_wav(Path(vocals_arg.split("=", 1)[1]), 76800)
            return SimpleNamespace(returncode=0, stdout='{"ok":true}', stderr="")
        if len(calls) == 3:
            Path(cmd[-1]).write_bytes(b"mp3")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.subprocess.run", fake_run)

    output = tmp_path / "voice.mp3"
    result = render_voice_only_audio(
        tmp_path / "source.mp3",
        AudioProcessingConfig(),
        output_path=output,
        on_command=commands.append,
    )

    assert calls[0] == [
        FFMPEG,
        "-y",
        "-i",
        str(tmp_path / "source.mp3"),
        "-vn",
        "-af",
        "aresample=44100,apad=pad_len=4096",
        "-ac",
        "2",
        "-ar",
        "44100",
        "-xerror", "-abort_on", "empty_output",
        "-codec:a",
        "pcm_s16le",
        calls[0][-1],
    ]
    assert calls[1] == [
        SPLEETER,
        f"--spleeter-vocals={VOCALS_MODEL}",
        f"--spleeter-accompaniment={ACCOMPANIMENT_MODEL}",
        f"--input-wav={calls[0][-1]}",
        calls[1][4],
        calls[1][5],
        "--num-threads=1",
    ]
    vocals_wav = calls[1][4].split("=", 1)[1]
    assert calls[1][4].startswith("--output-vocals-wav=")
    assert calls[1][5].startswith("--output-accompaniment-wav=")
    assert calls[2][0:4] == [FFMPEG, "-y", "-i", vocals_wav]
    assert calls[2][5:7] == ["-filter:a", "atrim=end_sample=73206"]
    assert calls[2][-9:] == ["-codec:a", "libmp3lame", "-b:a", "64k", "-ar", "32000", "-ac", "1", str(output)]
    assert commands == [tuple(call) for call in calls]
    assert result.output_path == output
    assert result.command == tuple(calls[1])
    assert result.duration_ms == 1234
    assert latest_spleeter_support_incident() is None


def test_render_voice_only_audio_reports_spleeter_errors(
    monkeypatch,
    tmp_path: Path,
) -> None:
    clear_latest_spleeter_support_incident()
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.find_spleeter_bundle",
        lambda: (
            Path("/bin/sherpa-spleeter"),
            Path("/models/vocals.fp16.onnx"),
            Path("/models/accompaniment.fp16.onnx"),
        ),
    )
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.probe_audio_metadata",
        lambda source_path, _config: _source_metadata(source_path),
    )

    def fake_run(
        cmd: list[str],
        capture_output: bool,
        text: bool,
        check: bool,
        timeout: float | None = None,
        **_kwargs: object,
    ) -> SimpleNamespace:
        if cmd[0] == SPLEETER:
            return SimpleNamespace(returncode=5, stdout='{"error":"invalid wav"}', stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.subprocess.run", fake_run)

    with pytest.raises(AudioProcessingError, match="invalid wav"):
        render_voice_only_audio(
            tmp_path / "source.mp3",
            AudioProcessingConfig(),
            output_path=tmp_path / "voice.mp3",
        )
    incident = latest_spleeter_support_incident()
    assert incident is not None
    assert incident["operation"] == "voice_only"
    assert incident["media_filename"] == "source.mp3"
    assert incident["ffmpeg_path"] == FFMPEG
    assert incident["spleeter_path"] == SPLEETER
    assert incident["vocals_model_path"] == VOCALS_MODEL
    assert incident["accompaniment_model_path"] == ACCOMPANIMENT_MODEL
    assert len(incident["attempted_commands"]) == 2
    assert incident["attempted_commands"][1]["argv"][0] == SPLEETER
    assert incident["attempted_commands"][1]["returncode"] == 5
    assert incident["attempted_commands"][1]["stdout"] == '{"error":"invalid wav"}'


@pytest.mark.parametrize(
    ("run_behavior", "expected_message"),
    [
        ("missing_vocals", "did not produce vocals.wav"),
        ("short_vocals", "incomplete audio"),
        ("invalid_vocals", "invalid WAV data"),
        ("launch_error", "Could not start Voice Only extraction"),
        ("encode_error", "encode failed"),
    ],
)
def test_render_voice_only_audio_reports_output_launch_and_encode_failures(
    run_behavior: str,
    expected_message: str,
    monkeypatch,
    tmp_path: Path,
) -> None:
    clear_latest_spleeter_support_incident()
    work_dir = tmp_path / "spleeter-work"
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.tempfile.mkdtemp", lambda prefix: str(work_dir))
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.find_spleeter_bundle",
        lambda: (
            Path("/bin/sherpa-spleeter"),
            Path("/models/vocals.fp16.onnx"),
            Path("/models/accompaniment.fp16.onnx"),
        ),
    )
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.probe_audio_metadata",
        lambda source_path, _config: _source_metadata(source_path),
    )

    def fake_run(
        cmd: list[str],
        capture_output: bool,
        text: bool,
        check: bool,
        timeout: float | None = None,
        **_kwargs: object,
    ) -> SimpleNamespace:
        if cmd[-1].endswith("input_44k_stereo.wav"):
            _write_stereo_wav(Path(cmd[-1]), 73206 + 4096)
        if cmd[0] == SPLEETER:
            if run_behavior == "launch_error":
                raise PermissionError(13, "Permission denied", "/bin/sherpa-spleeter")
            if run_behavior != "missing_vocals":
                vocals_arg = next(value for value in cmd if value.startswith("--output-vocals-wav="))
                vocals = Path(vocals_arg.split("=", 1)[1])
                if run_behavior == "invalid_vocals":
                    vocals.write_bytes(b"invalid")
                else:
                    _write_stereo_wav(vocals, 72704 if run_behavior == "short_vocals" else 76800)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if len(list(work_dir.rglob("vocals.wav"))) == 1 and run_behavior == "encode_error":
            return SimpleNamespace(returncode=2, stdout="", stderr="encode failed")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.subprocess.run", fake_run)

    with pytest.raises(AudioProcessingError, match=expected_message):
        render_voice_only_audio(
            tmp_path / "source.mp3",
            AudioProcessingConfig(),
            output_path=tmp_path / "voice.mp3",
        )

    assert not work_dir.exists()
    incident = latest_spleeter_support_incident()
    assert incident is not None
    assert expected_message in incident["user_message"]
