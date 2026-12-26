"""E2E tests for deleting selected inline graph regions."""

from __future__ import annotations

import wave
from array import array
from pathlib import Path

from e2e.conftest import import_runtime_addon_module
from e2e.editor_graph_helpers import (
    _click_graph_and_wait,
    _graph_state_js,
    _set_full_time_viewport,
    _wait_for_visualizer_track,
)
from e2e.editor_note_helpers import (
    _basic_audio_note,
    _button_selector,
    _configure_ffmpeg,
    _open_editor,
    _sound_filename,
    _wait_for_generated_mp3,
    _wait_for_status,
    _wait_for_status_flow,
)
from e2e.helpers import (
    click_selector,
    generate_tone,
    run_js,
    wait_for_condition,
    wait_for_js_condition,
    wait_for_selector,
)


def _plot_pointer_script(ord_: int, start_ratio: float, end_ratio: float) -> str:
    return f"""
    (() => {{
      const ord = {ord_};
      const svg = document.querySelector(`.aqe-visualizer[data-aqe-field-ord="${{ord}}"] .aqe-visualizer-svg`);
      const rect = svg?.getBoundingClientRect();
      const bounds = window.__aqeGraphPixelBoundsForTest?.(ord);
      if (!svg || !rect || !bounds) return;
      const xFor = (ratio) => bounds.left + bounds.width * ratio;
      const EventCtor = window.PointerEvent || window.MouseEvent;
      svg.dispatchEvent(new EventCtor("pointerdown", {{
        bubbles: true,
        clientX: xFor({start_ratio}),
        clientY: rect.top + 40,
        shiftKey: true,
      }}));
      window.dispatchEvent(new EventCtor("pointermove", {{
        bubbles: true,
        clientX: xFor({end_ratio}),
        clientY: rect.top + 40,
        shiftKey: true,
      }}));
      window.dispatchEvent(new EventCtor("pointerup", {{
        bubbles: true,
        clientX: xFor({end_ratio}),
        clientY: rect.top + 40,
        shiftKey: true,
      }}));
    }})()
    """


def _shift_drag_region(editor, start_ratio: float, end_ratio: float, ord_: int = 0) -> None:
    _set_full_time_viewport(editor, ord_)
    run_js(editor.web, _plot_pointer_script(ord_, start_ratio, end_ratio))


def _check_cut_edges(path: Path, duration_ms: int, join_ms: int | None = None) -> None:
    with wave.open(str(path), "rb") as reader:
        rate = reader.getframerate()
        assert reader.getnchannels() == 1
        assert reader.getsampwidth() == 2
        assert reader.getnframes() == rate * duration_ms // 1000
        samples = array("h", reader.readframes(reader.getnframes()))
    # The 440 Hz fixture has 4,096 peak amplitude. Check the first and last 0.5 ms of the cut.
    width = rate // 2000
    join = rate * join_ms // 1000 if join_ms is not None else 0
    edges = samples[join - width:join] if join else samples[-width:]
    edges.extend(samples[join:join + width])
    assert max(map(abs, samples)) > 4000
    assert max(map(abs, edges)) < 800


def test_delete_region_button_cuts_middle_region_and_redraws_graph(
    anki_mw,
    ffmpeg_config,
) -> None:
    audio_processor = import_runtime_addon_module(".audio_processor")
    audio_processing_config = audio_processor.AudioProcessingConfig
    probe_duration_ms = audio_processor.probe_duration_ms

    media_dir = Path(anki_mw.col.media.dir())
    source = media_dir / "editor_region_delete_middle.wav"
    generate_tone(ffmpeg_config, source, duration_s=2.0)
    original_bytes = source.read_bytes()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config)

    editor, parent = _open_editor(anki_mw, note)
    try:
        track = _click_graph_and_wait(editor, lambda value: value["sourceFilename"] == source.name)
        assert 1900 <= track["durationMs"] <= 2100

        _shift_drag_region(editor, 0.25, 0.625)
        selected = wait_for_js_condition(
            editor.web,
            _graph_state_js(),
            lambda state: state is not None
            and state["selectionActive"] is True
            and state["selectionToolbarHidden"] is False
            and state["regionDeleteButtonHidden"] is False
            and state["regionDeleteButtonDisabled"] is False,
            timeout=5.0,
        )
        assert selected["selectionStartMs"] == 500
        assert selected["selectionEndMs"] == 1250

        previous_name = _sound_filename(note.fields[0])
        click_selector(editor.web, _button_selector("aqe:delete-selection"), timeout=5.0)
        generated_name = _wait_for_generated_mp3(note, media_dir, previous_name)
        _wait_for_status_flow(
            editor,
            lambda status: status["text"] == "Deleted selection 500-1250 ms.",
            timeout=10.0,
        )
        redrawn = _wait_for_visualizer_track(
            editor,
            lambda value: value["sourceFilename"] == generated_name
            and value["selectionActive"] is True
            and value["selectionStartMs"] == 0
            and abs(value["selectionEndMs"] - value["durationMs"]) <= 1
            and value["cursorMs"] == 0,
            timeout=10.0,
        )
        _wait_for_status(
            editor,
            lambda status: status["text"] == "Deleted selection 500-1250 ms."
            and status["statusOwner"] == "edit",
            timeout=5.0,
        )

        generated_duration = probe_duration_ms(media_dir / generated_name, audio_processing_config.from_config({}))
        assert source.read_bytes() == original_bytes
        assert generated_name.startswith("editor_region_delete_middle__aqe_")
        assert 1050 <= generated_duration <= 1450
        _check_cut_edges(media_dir / generated_name, 1250, join_ms=500)
        assert redrawn["sourceFilename"] == generated_name
    finally:
        editor.set_note(None)
        parent.close()

    reopened, reopened_parent = _open_editor(anki_mw, note)
    try:
        wait_for_selector(reopened.web, _button_selector("aqe:delete-selection"), timeout=10.0)
        click_selector(reopened.web, '[data-testid="aqe-split-0-undo-menu"]', timeout=5.0)
        wait_for_selector(reopened.web, '[data-testid="aqe-history-0-undo-1"]', timeout=5.0)
        click_selector(reopened.web, '[data-testid="aqe-history-0-undo-1"]', timeout=5.0)
        wait_for_condition(
            lambda: source.name in note.fields[0],
            timeout=5.0,
            message="Persistent region-delete undo did not restore the original source reference",
        )
    finally:
        reopened.set_note(None)
        reopened_parent.close()


def test_delete_rest_button_keeps_selected_middle_region_and_redraws_graph(
    anki_mw,
    ffmpeg_config,
) -> None:
    audio_processor = import_runtime_addon_module(".audio_processor")
    audio_processing_config = audio_processor.AudioProcessingConfig
    probe_duration_ms = audio_processor.probe_duration_ms

    media_dir = Path(anki_mw.col.media.dir())
    source = media_dir / "editor_delete_rest_middle.wav"
    generate_tone(ffmpeg_config, source, duration_s=2.0)
    original_bytes = source.read_bytes()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config)

    editor, parent = _open_editor(anki_mw, note)
    try:
        track = _click_graph_and_wait(editor, lambda value: value["sourceFilename"] == source.name)
        assert 1900 <= track["durationMs"] <= 2100

        _shift_drag_region(editor, 0.25, 0.625)
        selected = wait_for_js_condition(
            editor.web,
            _graph_state_js(),
            lambda state: state is not None
            and state["selectionActive"] is True
            and state["selectionToolbarHidden"] is False
            and state["regionDeleteRestButtonHidden"] is False
            and state["regionDeleteRestButtonDisabled"] is False,
            timeout=5.0,
        )
        assert selected["selectionStartMs"] == 500
        assert selected["selectionEndMs"] == 1250

        previous_name = _sound_filename(note.fields[0])
        click_selector(editor.web, _button_selector("aqe:delete-rest"), timeout=5.0)
        generated_name = _wait_for_generated_mp3(note, media_dir, previous_name)
        _wait_for_status_flow(
            editor,
            lambda status: status["text"] == "Kept only selection 500-1250 ms.",
            timeout=10.0,
        )
        redrawn = _wait_for_visualizer_track(
            editor,
            lambda value: value["sourceFilename"] == generated_name
            and value["selectionActive"] is True
            and value["selectionStartMs"] == 0
            and abs(value["selectionEndMs"] - value["durationMs"]) <= 1
            and value["cursorMs"] == 0,
            timeout=10.0,
        )
        _wait_for_status(
            editor,
            lambda status: status["text"] == "Kept only selection 500-1250 ms."
            and status["statusOwner"] == "edit",
            timeout=5.0,
        )

        generated_duration = probe_duration_ms(media_dir / generated_name, audio_processing_config.from_config({}))
        assert source.read_bytes() == original_bytes
        assert generated_name.startswith("editor_delete_rest_middle__aqe_")
        assert 600 <= generated_duration <= 900
        _check_cut_edges(media_dir / generated_name, 750)
        assert redrawn["sourceFilename"] == generated_name
    finally:
        editor.set_note(None)
        parent.close()
