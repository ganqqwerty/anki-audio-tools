"""E2E tests for DeepFilter comparison and failure paths."""

from __future__ import annotations

import shutil
import wave
from pathlib import Path

import pytest

from e2e.editor_audio_generation_helpers import _render_direct_deep_filter_reference
from e2e.editor_note_helpers import (
    _basic_audio_note,
    _button_selector,
    _configure_ffmpeg,
    _open_editor,
    _processing_status_js,
    _sound_filename,
    _wait_for_generated_mp3,
)
from e2e.helpers import click_selector, wait_for_js_condition

DEEP_FILTER_SAMPLE_FIXTURE = (
    Path(__file__).parent / "fixtures" / "audio" / "3d8ca69aee6_input_48k_mono.wav"
)


def test_standard_denoise_menu_matches_direct_deep_filter_and_keeps_the_tail(
    anki_mw,
    ffmpeg_config,
    tmp_path,
) -> None:
    media_dir = Path(anki_mw.col.media.dir())
    source = media_dir / DEEP_FILTER_SAMPLE_FIXTURE.name
    shutil.copyfile(DEEP_FILTER_SAMPLE_FIXTURE, source)
    direct_output = tmp_path / "3d8ca69aee6_input_48k_mono_direct_deep_filter.wav"
    _render_direct_deep_filter_reference(
        ffmpeg_config,
        source,
        direct_output,
        post_filter=True,
    )

    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(
        anki_mw,
        ffmpeg_config,
        deep_filter_post_filter=True,
        show_ffmpeg_commands=True,
    )

    editor, parent = _open_editor(anki_mw, note)
    try:
        click_selector(editor.web, _button_selector("aqe:denoise-standard"), timeout=5.0)
        generated_name = _wait_for_generated_mp3(note, media_dir, source.name)
        generated_path = media_dir / generated_name

        with (
            wave.open(str(source), "rb") as original,
            wave.open(str(generated_path), "rb") as generated,
            wave.open(str(direct_output), "rb") as direct,
        ):
            assert generated.getnframes() == original.getnframes()
            # The bare CLI loses three hops and zero-fills the last partial hop.
            # Compare only the complete frames that it actually processed.
            common_frames = direct.getnframes() // 480 * 480
            assert common_frames > 0
            assert generated.readframes(common_frames) == direct.readframes(common_frames)
    finally:
        editor.set_note(None)
        parent.close()


@pytest.mark.allow_error_log(
    r"^(?:1000000002\.editor_transform_failure_support: standard denoise failed:|"
    r"1000000002\.editor_special_transform_worker: boundary failed: editor\.worker\.standard denoise failed|"
    r"1000000002\.editor_frontend\.status: editor status displayed error: AQE-AUDIO-001:)"
)
def test_standard_denoise_failure_leaves_note_unchanged(
    anki_mw,
    ffmpeg_config,
) -> None:
    media_dir = Path(anki_mw.col.media.dir())
    source = media_dir / "editor_standard_denoise_failure_source.wav"
    source.write_bytes(b"not an audio file")
    original_field = f"Prompt [sound:{source.name}]"
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(
        anki_mw,
        ffmpeg_config,
        deep_filter_post_filter=True,
    )

    editor, parent = _open_editor(anki_mw, note)
    try:
        click_selector(editor.web, _button_selector("aqe:denoise-standard"), timeout=10.0)
        status = wait_for_js_condition(
            editor.web,
            _processing_status_js(),
            lambda value: value is not None
            and value["kind"] == "error"
            and "Invalid data" in value["text"],
            timeout=10.0,
        )

        assert status["title"] == ""
        assert note.fields[0] == original_field
        assert _sound_filename(note.fields[0]) == source.name
        assert not list(media_dir.glob("editor_standard_denoise_failure_source__aqe_*"))
    finally:
        editor.set_note(None)
        parent.close()
