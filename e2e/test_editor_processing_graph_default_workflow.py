"""E2E tests for processing while graph-default analysis is active."""

from __future__ import annotations

from pathlib import Path

import pytest

from e2e.audio_gestures import click_command
from e2e.editor_graph_helpers import (
    _graph_state_js,
    _wait_for_visualizer_track,
)
from e2e.editor_note_helpers import (
    _configure_ffmpeg,
    _open_editor,
    _sound_filename,
    _three_audio_field_note,
    _wait_for_status,
    _wait_for_status_flow,
)
from e2e.helpers import (
    generate_tone,
    wait_for_condition,
    wait_for_js,
    wait_for_js_condition,
)
from e2e.test_editor_convert_workflow import _wait_for_generated_audio

pytestmark = pytest.mark.trusted_input


def _split_popover_state_js(command: str, ord_: int = 0) -> str:
    slug = (
        "volume"
        if command in {"aqe:volume-up", "aqe:volume-down"}
        else "speed"
        if command in {"aqe:faster", "aqe:slower"}
        else command.removeprefix("aqe:")
    )
    return f"""
    (() => {{
      const popover = document.querySelector('[data-testid="aqe-split-{ord_}-{slug}-popover"]');
      const slider = document.querySelector('[data-testid="aqe-split-{ord_}-{slug}-slider"]');
      const anchor = document.querySelector('[data-testid="aqe-split-{ord_}-{slug}-menu"]')?.closest('.aqe-split-button');
      if (!popover || !slider || !anchor) return null;
      const popoverRect = popover.getBoundingClientRect();
      const anchorRect = anchor.getBoundingClientRect();
      return {{
        text: popover.textContent,
        sliderValue: slider.value,
        bottom: popoverRect.bottom,
        left: popoverRect.left,
        right: popoverRect.right,
        top: popoverRect.top,
        buttonBottom: anchorRect.bottom,
        viewportHeight: window.innerHeight,
        viewportWidth: window.innerWidth,
        centerDelta: Math.abs(
          popoverRect.left + popoverRect.width / 2 - (anchorRect.left + anchorRect.width / 2)
        )
      }};
    }})()
    """


def _assert_wav_ready_without_warning(editor, filename: str) -> None:
    wait_for_js_condition(
        editor.web,
        _graph_state_js(),
        lambda state: state is not None
        and state["sourceFilename"] == filename
        and state["htmlAudioReadinessState"] == "ready",
        timeout=5.0,
    )
    assert wait_for_js(editor.web, """document.querySelector('[data-testid="aqe-playback-warning-0"]')?.hidden""")


def _expected_processing_status(command: str) -> str:
    return {
        "aqe:faster": "Increased speed to x1.5.",
        "aqe:volume-up": "Increased volume by 15 dB.",
        "aqe:remove-pauses": "Shortened pauses with Normal level.",
        "aqe:rnnoise": "Cleaned audio with RNNoise.",
    }[command]

@pytest.mark.parametrize(
    "command",
    [
        "aqe:faster",
        "aqe:volume-up",
        "aqe:remove-pauses",
    ],
)
def test_multi_field_processing_undo_redo_survives_graph_default_auto_analysis(
    anki_mw,
    ffmpeg_config,
    command: str,
) -> None:
    media_dir = Path(anki_mw.col.media.dir())
    slug = command.removeprefix("aqe:").replace("-", "_")
    sources = (
        media_dir / f"editor_graph_default_{slug}_one.wav",
        media_dir / f"editor_graph_default_{slug}_two.wav",
        media_dir / f"editor_graph_default_{slug}_three.wav",
    )
    for index, source in enumerate(sources):
        generate_tone(ffmpeg_config, source, duration_s=1.4 + index * 0.1)
    note = _three_audio_field_note(anki_mw, tuple(source.name for source in sources))
    _configure_ffmpeg(
        anki_mw,
        ffmpeg_config,
        deep_filter_post_filter=True,
        show_graph_by_default=True,
    )

    editor, parent = _open_editor(anki_mw, note)
    try:
        _wait_for_visualizer_track(
            editor,
            lambda value: value["sourceFilename"] == sources[2].name,
            ord_=2,
            timeout=10.0,
        )
        click_command(editor, command)
        generated_name = _wait_for_generated_audio(note, media_dir, sources[0].name, suffix=".wav", timeout=30.0)
        assert "__aqe_" in generated_name
        _wait_for_status_flow(
            editor,
            lambda status: status["text"] == _expected_processing_status(command),
            timeout=10.0,
        )
        _wait_for_visualizer_track(
            editor,
            lambda value: value["sourceFilename"] == sources[2].name,
            ord_=2,
            timeout=10.0,
        )
        _wait_for_status(
            editor,
            lambda status: status["text"] == _expected_processing_status(command)
            and status["statusOwner"] == "edit",
            timeout=5.0,
        )

        _assert_wav_ready_without_warning(editor, generated_name)
        click_command(editor, "aqe:undo")
        wait_for_condition(
            lambda: _sound_filename(note.fields[0]) == sources[0].name,
            timeout=5.0,
            message=f"Undo after {command} failed after graph-default auto-analysis crossed fields",
        )
        _wait_for_status_flow(
            editor,
            lambda status: status["text"] == "Undid: Original audio.",
            timeout=10.0,
        )
        _wait_for_visualizer_track(
            editor,
            lambda value: value["sourceFilename"] == sources[2].name,
            ord_=2,
            timeout=10.0,
        )
        _wait_for_status(
            editor,
            lambda status: status["text"] == "Undid: Original audio."
            and status["statusOwner"] == "edit",
            timeout=5.0,
        )
        _assert_wav_ready_without_warning(editor, sources[0].name)
        click_command(editor, "aqe:redo")
        wait_for_condition(
            lambda: _sound_filename(note.fields[0]) == generated_name,
            timeout=5.0,
            message=f"Redo after {command} failed after graph-default auto-analysis crossed fields",
        )
        _wait_for_status_flow(
            editor,
            lambda status: status["text"] == f"Redid: {_expected_processing_status(command)}",
            timeout=10.0,
        )
        _wait_for_status(
            editor,
            lambda status: status["text"] == f"Redid: {_expected_processing_status(command)}"
            and status["statusOwner"] == "edit",
            timeout=5.0,
        )

        _assert_wav_ready_without_warning(editor, generated_name)
        assert _sound_filename(note.fields[1]) == sources[1].name
        assert _sound_filename(note.fields[2]) == sources[2].name
    finally:
        editor.set_note(None)
        parent.close()
