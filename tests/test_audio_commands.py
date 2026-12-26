from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from anki_audio_quick_editor.audio_commands import (
    build_audio_encode_command,
    build_ffmpeg_command,
    build_filter_complex_render_command,
    build_mp3_encode_command,
    build_region_delete_command,
    build_rnnoise_encode_command,
    build_wav_filter_command,
)
from anki_audio_quick_editor.audio_processor import (
    build_audio_filters,
    build_convert_audio_command,
    build_region_delete_plan,
    build_region_keep_plan,
    build_silencedetect_command,
    build_size_reduction_audio_command,
    build_working_original_filters,
)
from anki_audio_quick_editor.audio_state import AudioEditState, AudioProcessingConfig
from anki_audio_quick_editor.errors import (
    AudioProcessingError,
)

FinalCommandBuilder = Callable[[Path], tuple[str, ...]]
FFMPEG = str(Path("/bin/ffmpeg"))


def test_build_audio_filters_includes_crop_speed_and_silence_steps() -> None:
    state = AudioEditState(
        "clip.mp3",
        left_trim_ms=200,
        right_trim_ms=100,
        speed=1.15,
        volume_db=3.0,
        remove_internal_pauses_enabled=True,
    )

    filters = build_audio_filters(3000, state)

    assert "atrim=start=0.200:end=2.900" in filters
    assert "silenceremove" not in filters
    assert "volume=3.00dB" in filters
    assert "atempo=1.150" in filters
    assert filters.index("volume=3.00dB") < filters.index("atempo=1.150")


def test_build_audio_filters_omits_volume_filter_when_unchanged() -> None:
    filters = build_audio_filters(3000, AudioEditState("clip.mp3"))

    assert "volume=" not in filters


def test_build_audio_filters_omits_atempo_when_speed_is_unchanged() -> None:
    filters = build_audio_filters(3000, AudioEditState("clip.mp3", speed=1.0))

    assert "atempo=" not in filters


def test_build_working_original_filters_omits_volume_speed_and_pause_removal() -> None:
    filters = build_working_original_filters(
        3000,
        AudioEditState(
            "clip.mp3",
            speed=1.25,
            volume_db=3.0,
            remove_internal_pauses_enabled=True,
        ),
    )

    assert filters == "atrim=start=0.000:end=3.000,asetpts=PTS-STARTPTS"


def test_build_silencedetect_command_uses_exact_pause_threshold_and_gap_values(tmp_path: Path) -> None:
    config = AudioProcessingConfig(
        pause_silencedetect_threshold_db=-41,
        pause_silencedetect_min_silence_seconds=0.275,
    )

    command = build_silencedetect_command(
        Path("/bin/ffmpeg"),
        tmp_path / "analysis.wav",
        threshold_db=config.pause_silencedetect_threshold_db,
        min_duration_ms=round(config.pause_silencedetect_min_silence_seconds * 1000),
    )

    assert command == (
        FFMPEG,
        "-y",
        "-i",
        str(tmp_path / "analysis.wav"),
        "-af",
        "silencedetect=noise=-41dB:d=0.275",
        "-f",
        "null",
        "-",
    )


@pytest.mark.parametrize(
    ("target_format", "codec_args"),
    [
        ("mp3", ("-codec:a", "libmp3lame", "-q:a", "4")),
        ("m4a", ("-codec:a", "aac", "-b:a", "192k")),
        ("wav", ("-codec:a", "pcm_s16le")),
        ("flac", ("-codec:a", "flac", "-compression_level", "5")),
    ],
)
def test_build_convert_audio_command_uses_format_codec_args(
        target_format: str,
        codec_args: tuple[str, ...],
        tmp_path: Path,
) -> None:
    command = build_convert_audio_command(
        Path("/bin/ffmpeg"),
        tmp_path / "source.wav",
        tmp_path / f"converted.{target_format}",
        target_format,
    )

    assert command == (
        FFMPEG,
        "-y",
        "-i",
        str(tmp_path / "source.wav"),
        "-vn",
        "-xerror", "-abort_on", "empty_output",
        *codec_args,
        str(tmp_path / f"converted.{target_format}"),
    )


def test_build_size_reduction_audio_command_uses_source_aware_codec_args(tmp_path: Path) -> None:
    command = build_size_reduction_audio_command(
        Path("/bin/ffmpeg"),
        tmp_path / "source.mp3",
        tmp_path / "smaller.mp3",
        ("-codec:a", "libmp3lame", "-b:a", "64k", "-ar", "32000", "-ac", "1"),
    )

    assert command == (
        FFMPEG,
        "-y",
        "-i",
        str(tmp_path / "source.mp3"),
        "-vn",
        "-xerror", "-abort_on", "empty_output",
        "-codec:a",
        "libmp3lame",
        "-b:a",
        "64k",
        "-ar",
        "32000",
        "-ac",
        "1",
        str(tmp_path / "smaller.mp3"),
    )


@pytest.mark.parametrize(
    "builder",
    [
        pytest.param(
            lambda tmp_path: build_convert_audio_command(
                Path("/bin/ffmpeg"),
                tmp_path / "source.wav",
                tmp_path / "bad.mp3",
                "wav",
            ),
            id="convert",
        ),
        pytest.param(
            lambda tmp_path: build_size_reduction_audio_command(
                Path("/bin/ffmpeg"),
                tmp_path / "source.wav",
                tmp_path / "bad.mp3",
                ("-codec:a", "pcm_s16le"),
            ),
            id="size-reduction",
        ),
        pytest.param(
            lambda tmp_path: build_ffmpeg_command(
                Path("/bin/ffmpeg"),
                tmp_path / "source.wav",
                "atrim=start=0.000,asetpts=PTS-STARTPTS",
                tmp_path / "bad.mp3",
                ("-codec:a", "pcm_s16le"),
            ),
            id="simple-render",
        ),
        pytest.param(
            lambda tmp_path: build_filter_complex_render_command(
                Path("/bin/ffmpeg"),
                tmp_path / "source.wav",
                tmp_path / "filters.txt",
                tmp_path / "bad.mp3",
                ("-codec:a", "pcm_s16le"),
            ),
            id="filter-complex",
        ),
        pytest.param(
            lambda tmp_path: build_region_delete_command(
                Path("/bin/ffmpeg"),
                tmp_path / "source.wav",
                "[0:a]anull[out]",
                tmp_path / "bad.mp3",
                ("-codec:a", "pcm_s16le"),
            ),
            id="region-delete",
        ),
        pytest.param(
            lambda tmp_path: build_audio_encode_command(
                Path("/bin/ffmpeg"),
                tmp_path / "source.wav",
                tmp_path / "bad.mp3",
                ("-codec:a", "pcm_s16le"),
            ),
            id="audio-encode",
        ),
        pytest.param(
            lambda tmp_path: build_rnnoise_encode_command(
                Path("/bin/ffmpeg"),
                tmp_path / "source.s16le",
                tmp_path / "bad.mp3",
                ("-codec:a", "pcm_s16le"),
            ),
            id="rnnoise-encode",
        ),
        pytest.param(
            lambda tmp_path: build_mp3_encode_command(
                Path("/bin/ffmpeg"),
                tmp_path / "source.wav",
                tmp_path / "bad.wav",
            ),
            id="mp3-encode",
        ),
    ],
)
def test_final_ffmpeg_command_builders_reject_mismatched_output_contract(
        builder: FinalCommandBuilder,
        tmp_path: Path,
) -> None:
    with pytest.raises(AudioProcessingError, match="does not match ffmpeg audio codec"):
        builder(tmp_path)


def test_build_wav_filter_command_rejects_non_wav_intermediate_output(tmp_path: Path) -> None:
    with pytest.raises(AudioProcessingError, match="WAV output"):
        build_wav_filter_command(
            Path("/bin/ffmpeg"),
            tmp_path / "source.mp3",
            "anull",
            tmp_path / "working.mp3",
        )


def test_build_wav_filter_command_uses_explicit_pcm_codec_args(tmp_path: Path) -> None:
    command = build_wav_filter_command(
        Path("/bin/ffmpeg"),
        tmp_path / "source.flac",
        "anull",
        tmp_path / "working.wav",
        ("-codec:a", "pcm_s24le"),
    )

    assert command == (
        FFMPEG,
        "-y",
        "-i",
        str(tmp_path / "source.flac"),
        "-vn",
        "-filter:a",
        "anull",
        "-xerror", "-abort_on", "empty_output",
        "-codec:a",
        "pcm_s24le",
        str(tmp_path / "working.wav"),
    )


def test_build_audio_filters_omits_edge_silence_filter_parameters() -> None:
    config = AudioProcessingConfig(
        pause_silencedetect_threshold_db=-47,
        pause_silencedetect_min_silence_seconds=0.509,
    )
    state = AudioEditState(
        "clip.mp3",
        remove_internal_pauses_enabled=True,
    )

    filters = build_audio_filters(3000, state)
    pause_threshold = f"{config.pause_silencedetect_threshold_db:g}dB"

    assert "silenceremove" not in filters
    assert "start_duration=0.509" not in filters
    assert pause_threshold not in filters


def test_build_audio_filters_preserves_precise_trim_boundaries() -> None:
    state = AudioEditState("clip.mp3", left_trim_ms=999, right_trim_ms=222)

    filters = build_audio_filters(3000, state)

    assert filters.startswith("atrim=start=0.999:end=2.778,asetpts=PTS-STARTPTS")


def test_build_region_delete_plan_concats_audio_around_middle_selection() -> None:
    plan = build_region_delete_plan(500, 1250, 2000)

    assert plan.removed_duration_ms == 750
    assert plan.expected_duration_ms == 1250
    assert plan.filter_complex == (
        "[0:a]atrim=start=0.000:end=0.500,asetpts=PTS-STARTPTS,afade=t=out:st=0.4970:d=0.003[a0];"
        "[0:a]atrim=start=1.250:end=2.000,asetpts=PTS-STARTPTS,afade=t=in:d=0.003[a1];"
        "[a0][a1]concat=n=2:v=0:a=1[out]"
    )


def test_build_region_delete_plan_handles_prefix_and_suffix_deletion() -> None:
    assert build_region_delete_plan(0, 400, 2000).filter_complex == (
        "[0:a]atrim=start=0.400:end=2.000,asetpts=PTS-STARTPTS,afade=t=in:d=0.003[out]"
    )
    assert build_region_delete_plan(1400, 2000, 2000).filter_complex == (
        "[0:a]atrim=start=0.000:end=1.400,asetpts=PTS-STARTPTS,afade=t=out:st=1.3970:d=0.003[out]"
    )


def test_build_region_delete_plan_rejects_whole_audio_deletion() -> None:
    with pytest.raises(AudioProcessingError, match="whole audio"):
        build_region_delete_plan(0, 2000, 2000)


def test_build_region_keep_plan_keeps_middle_selection() -> None:
    plan = build_region_keep_plan(500, 1250, 2000)

    assert plan.kept_duration_ms == 750
    assert plan.removed_duration_ms == 1250
    assert plan.expected_duration_ms == 750
    assert plan.filter_complex == (
        "[0:a]atrim=start=0.500:end=1.250,asetpts=PTS-STARTPTS,"
        "afade=t=in:d=0.003,afade=t=out:st=0.7470:d=0.003[out]"
    )


def test_build_region_keep_plan_handles_edge_selections() -> None:
    assert build_region_keep_plan(0, 400, 2000).filter_complex == (
        "[0:a]atrim=start=0.000:end=0.400,asetpts=PTS-STARTPTS,afade=t=out:st=0.3970:d=0.003[out]"
    )
    assert build_region_keep_plan(1400, 2000, 2000).filter_complex == (
        "[0:a]atrim=start=1.400:end=2.000,asetpts=PTS-STARTPTS,afade=t=in:d=0.003[out]"
    )


def test_build_region_keep_plan_rejects_empty_and_whole_audio_selection() -> None:
    with pytest.raises(AudioProcessingError, match="Select a region"):
        build_region_keep_plan(500, 500, 2000)
    with pytest.raises(AudioProcessingError, match="already covers the whole audio clip"):
        build_region_keep_plan(0, 2000, 2000)
