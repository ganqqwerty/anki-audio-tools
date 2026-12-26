from __future__ import annotations

import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from anki_audio_quick_editor.audio_output_policy import AudioSourceMetadata
from anki_audio_quick_editor.audio_processor import (
    render_external_error_message,
    render_noise_reduced_audio,
    select_deep_filter_output,
)
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.errors import (
    AudioProcessingError,
)

DEEP_FILTER = str(Path("/bin/deep-filter"))
FFMPEG = str(Path("/bin/ffmpeg"))


def _write_test_wav(path: Path, frames: int = 1000) -> None:
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        output.writeframes(bytes(2 * frames))


def _source_metadata(
    source_path: Path,
    *,
    visible_format: str = "mp3",
    codec_name: str = "mp3",
    sample_rate: int = 22050,
    channels: int = 2,
    bit_rate: int | None = 96000,
    bits_per_raw_sample: int | None = None,
    sample_fmt: str | None = None,
) -> AudioSourceMetadata:
    return AudioSourceMetadata(
        path=source_path,
        visible_format=visible_format,
        codec_name=codec_name,
        sample_rate=sample_rate,
        channels=channels,
        bit_rate=bit_rate,
        bits_per_raw_sample=bits_per_raw_sample,
        sample_fmt=sample_fmt,
    )


def test_select_deep_filter_output_accepts_exactly_one_wav(tmp_path: Path) -> None:
    output = tmp_path / "cleaned.wav"
    output.write_bytes(b"wav")
    (tmp_path / "notes.txt").write_text("ignored")

    assert select_deep_filter_output(tmp_path) == output


def test_select_deep_filter_output_rejects_zero_or_multiple_wavs(tmp_path: Path) -> None:
    with pytest.raises(AudioProcessingError, match="did not produce"):
        select_deep_filter_output(tmp_path)

    (tmp_path / "a.wav").write_bytes(b"a")
    (tmp_path / "b.wav").write_bytes(b"b")

    with pytest.raises(AudioProcessingError, match="multiple"):
        select_deep_filter_output(tmp_path)


def test_render_noise_reduced_audio_runs_prepare_deep_filter_and_encode(
    monkeypatch,
    tmp_path: Path,
) -> None:
    calls: list[list[str]] = []
    commands: list[tuple[str, ...]] = []

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.find_deep_filter",
        lambda *_args: Path("/bin/deep-filter"),
    )
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.probe_duration_ms", lambda *_args: 1000)
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.probe_audio_metadata",
        lambda source_path, _config: _source_metadata(source_path),
    )

    def fake_run(
        cmd: list[str],
        capture_output: bool,
        text: bool,
        check: bool,
        **_kwargs: object,
    ) -> SimpleNamespace:
        calls.append(cmd)
        if cmd[-1].endswith("prepared.wav"):
            _write_test_wav(Path(cmd[-1]))
        if cmd[0] == DEEP_FILTER:
            output_dir = Path(cmd[cmd.index("-o") + 1])
            output_dir.mkdir(parents=True, exist_ok=True)
            _write_test_wav(output_dir / "input_48k_mono.wav")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.subprocess.run", fake_run)

    output = tmp_path / "cleaned.mp3"
    result = render_noise_reduced_audio(
        tmp_path / "source.mp3",
        AudioProcessingConfig(deep_filter_post_filter=True),
        output_path=output,
        on_command=commands.append,
    )

    assert calls[0][:13] == [
        FFMPEG,
        "-y",
        "-i",
        str(tmp_path / "source.mp3"),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "48000",
        "-xerror", "-abort_on", "empty_output",
        "-codec:a",
    ]
    assert calls[1][0:3] == [DEEP_FILTER, "-D", "--pf"]
    assert calls[2][0:4] == [FFMPEG, "-y", "-i", calls[2][3]]
    assert calls[2][5:7] == ["-filter:a", "atrim=end_sample=1000"]
    assert calls[2][-9:] == ["-codec:a", "libmp3lame", "-b:a", "96k", "-ar", "22050", "-ac", "2", str(output)]
    assert commands == [tuple(call) for call in calls]
    assert result.output_path == output
    assert result.command == tuple(calls[1])
    assert result.duration_ms == 1000


def test_render_noise_reduced_audio_reports_deep_filter_parameter_errors(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.find_deep_filter",
        lambda *_args: Path("/bin/deep-filter"),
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
        **_kwargs: object,
    ) -> SimpleNamespace:
        if cmd[-1].endswith("prepared.wav"):
            _write_test_wav(Path(cmd[-1]))
        if cmd[0] == DEEP_FILTER:
            return SimpleNamespace(returncode=2, stdout="", stderr="error: unexpected argument '--atten-lim'")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.subprocess.run", fake_run)

    with pytest.raises(AudioProcessingError, match="unexpected argument '--atten-lim'"):
        render_noise_reduced_audio(
            tmp_path / "source.mp3",
            AudioProcessingConfig(),
            output_path=tmp_path / "cleaned.mp3",
        )


def test_render_noise_reduced_audio_reports_deep_filter_launch_errors(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.find_deep_filter",
        lambda *_args: Path("/bin/deep-filter"),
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
        **_kwargs: object,
    ) -> SimpleNamespace:
        if cmd[-1].endswith("prepared.wav"):
            _write_test_wav(Path(cmd[-1]))
        if cmd[0] == DEEP_FILTER:
            raise PermissionError(13, "Permission denied", "/bin/deep-filter")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.subprocess.run", fake_run)

    with pytest.raises(AudioProcessingError, match="Could not start DeepFilterNet noise removal"):
        render_noise_reduced_audio(
            tmp_path / "source.mp3",
            AudioProcessingConfig(),
            output_path=tmp_path / "cleaned.mp3",
        )


def test_render_noise_reduced_audio_reports_prepare_failure_before_deep_filter(
    monkeypatch,
    tmp_path: Path,
) -> None:
    calls: list[list[str]] = []

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.find_deep_filter",
        lambda *_args: Path("/bin/deep-filter"),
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
        **_kwargs: object,
    ) -> SimpleNamespace:
        calls.append(cmd)
        return SimpleNamespace(returncode=1, stdout="", stderr="prepare failed")

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.subprocess.run", fake_run)

    with pytest.raises(AudioProcessingError, match="prepare failed"):
        render_noise_reduced_audio(
            tmp_path / "source.mp3",
            AudioProcessingConfig(),
            output_path=tmp_path / "cleaned.mp3",
        )

    assert len(calls) == 1
    assert calls[0][0] == FFMPEG


@pytest.mark.parametrize(
    ("prepared_frames", "cleaned_frames", "message", "commands"),
    [
        (0, 0, "DeepFilterNet needs a non-empty audio clip.", [FFMPEG]),
        (1000, None, "Invalid WAV during DeepFilterNet processing.", [FFMPEG, DEEP_FILTER]),
        (1000, 999, "DeepFilterNet returned incomplete audio.", [FFMPEG, DEEP_FILTER]),
        (1000, 1000, "Could not encode DeepFilterNet output.", [FFMPEG, DEEP_FILTER, FFMPEG]),
    ],
)
def test_render_noise_reduced_audio_rejects_invalid_audio_and_encode_failures(
    monkeypatch,
    tmp_path: Path,
    prepared_frames: int,
    cleaned_frames: int | None,
    message: str,
    commands: list[str],
) -> None:
    output = tmp_path / "cleaned.mp3"
    calls: list[list[str]] = []

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.find_deep_filter",
        lambda *_args: Path("/bin/deep-filter"),
    )
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.probe_audio_metadata",
        lambda source_path, _config: AudioSourceMetadata(
            path=source_path,
            visible_format="mp3",
            codec_name="mp3",
            sample_rate=22050,
            channels=2,
            bit_rate=96000,
            bits_per_raw_sample=None,
            sample_fmt=None,
        ),
    )

    def fake_run(
        cmd: list[str],
        capture_output: bool,
        text: bool,
        check: bool,
        **_kwargs: object,
    ) -> SimpleNamespace:
        calls.append(cmd)
        if cmd[-1].endswith("prepared.wav"):
            _write_test_wav(Path(cmd[-1]), prepared_frames)
        if cmd[0] == DEEP_FILTER:
            output_dir = Path(cmd[cmd.index("-o") + 1])
            output_dir.mkdir(parents=True, exist_ok=True)
            if cleaned_frames is None:
                (output_dir / "clean.wav").write_bytes(b"invalid")
            else:
                _write_test_wav(output_dir / "clean.wav", cleaned_frames)
        if cmd[-1] == str(output):
            return SimpleNamespace(returncode=1, stdout="", stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.subprocess.run", fake_run)

    with pytest.raises(AudioProcessingError) as exc_info:
        render_noise_reduced_audio(
            tmp_path / "source.mp3",
            AudioProcessingConfig(),
            output_path=output,
        )

    assert str(exc_info.value) == message
    assert [call[0] for call in calls] == commands


def test_render_noise_reduced_audio_uses_default_temp_output_path(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.find_ffmpeg", lambda _path: Path("/bin/ffmpeg"))
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.find_deep_filter",
        lambda *_args: Path("/bin/deep-filter"),
    )
    monkeypatch.setattr(
        "anki_audio_quick_editor.audio_processor.probe_audio_metadata",
        lambda source_path, _config: _source_metadata(source_path),
    )
    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.probe_duration_ms", lambda *_args: 1234)

    def fake_run(
        cmd: list[str],
        capture_output: bool,
        text: bool,
        check: bool,
        **_kwargs: object,
    ) -> SimpleNamespace:
        if cmd[-1].endswith("prepared.wav"):
            _write_test_wav(Path(cmd[-1]))
        if cmd[0] == DEEP_FILTER:
            output_dir = Path(cmd[cmd.index("-o") + 1])
            output_dir.mkdir(parents=True, exist_ok=True)
            _write_test_wav(output_dir / "clean.wav")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("anki_audio_quick_editor.audio_processor.subprocess.run", fake_run)

    result = render_noise_reduced_audio(tmp_path / "source.mp3", AudioProcessingConfig())

    assert result.output_path.name.startswith("aqe_denoised_")
    assert result.output_path.suffix == ".mp3"
    assert result.duration_ms == 1234


@pytest.mark.parametrize(
    ("result", "default_message", "expected"),
    [
        (
            SimpleNamespace(stderr='{"error":"stderr json failed"}', stdout=""),
            "default failure",
            "stderr json failed",
        ),
        (
            SimpleNamespace(stderr="", stdout='{"error":"stdout json failed"}'),
            "default failure",
            "stdout json failed",
        ),
        (
            SimpleNamespace(stderr=" plain stderr failed ", stdout='{"error":"ignored"}'),
            "default failure",
            "plain stderr failed",
        ),
        (
            SimpleNamespace(stderr="   ", stdout=""),
            "default failure",
            "default failure",
        ),
    ],
)
def testrender_external_error_message_prefers_structured_and_plain_output(
    result: SimpleNamespace,
    default_message: str,
    expected: str,
) -> None:
    assert render_external_error_message(result, default_message) == expected
