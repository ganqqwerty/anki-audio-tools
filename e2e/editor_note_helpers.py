"""Shared Anki editor setup helpers for editor E2E tests."""

from __future__ import annotations

import re
import shutil
from dataclasses import asdict
from pathlib import Path
from typing import Any

from PyQt6.QtWidgets import QWidget

from e2e.helpers import click_selector, wait_for_condition, wait_for_js_condition

ADDON_NUMERIC_ID = "1000000002"

DEFAULT_VISIBLE_EDITOR_BUTTONS = (
    "aqe:play",
    "aqe:analyze",
    "aqe:chorusing-previous",
    "aqe:chorusing-next",
    "aqe:show-file",
    "aqe:share",
    "aqe:preset",
    "aqe:convert",
    "aqe:reduce-size",
    "aqe:remove-pauses",
    "aqe:denoise-standard",
    "aqe:dereverb",
    "aqe:declick",
    "aqe:pitch-hum",
    "aqe:slower",
    "aqe:faster",
    "aqe:volume-down",
    "aqe:volume-up",
    "aqe:delete-selection",
    "aqe:delete-rest",
    "aqe:undo",
    "aqe:redo",
    "aqe:settings",
)

DEFAULT_EDITOR_BUTTON_MODES = {
    "aqe:play": "text",
    "aqe:analyze": "text",
    "aqe:chorusing-previous": "text",
    "aqe:chorusing-next": "text",
    "aqe:record-voice": "icon",
    "aqe:play-recording": "icon",
    "aqe:show-file": "text",
    "aqe:share": "text",
    "aqe:preset": "text",
    "aqe:convert": "text",
    "aqe:reduce-size": "text",
    "aqe:remove-pauses": "text",
    "aqe:denoise-standard": "text",
    "aqe:declick": "text",
    "aqe:pitch-hum": "text",
    "aqe:slower": "text",
    "aqe:faster": "text",
    "aqe:volume-down": "text",
    "aqe:volume-up": "text",
    "aqe:delete-selection": "icon",
    "aqe:delete-rest": "icon",
    "aqe:undo": "text",
    "aqe:redo": "text",
    "aqe:settings": "text",
}


def _basic_audio_note(anki_mw, audio_filename: str):
    notetype = anki_mw.col.models.by_name("Basic")
    assert notetype is not None
    note = anki_mw.col.new_note(notetype)
    note["Front"] = f"Prompt [sound:{audio_filename}]"
    note["Back"] = "Back"
    deck_id = anki_mw.col.decks.id("Default")
    assert deck_id is not None
    anki_mw.col.add_note(note, deck_id)
    return note


def _three_audio_field_note(anki_mw, audio_filenames: tuple[str, str, str]):
    models = anki_mw.col.models
    notetype = models.new("AQE E2E Three Audio Fields")
    for name in ("One", "Two", "Three"):
        models.add_field(notetype, models.new_field(name))
    template = models.new_template("Card 1")
    template["qfmt"] = "{{One}}"
    template["afmt"] = "{{FrontSide}}<hr>{{Two}} {{Three}}"
    models.add_template(notetype, template)
    models.add(notetype)
    note = anki_mw.col.new_note(notetype)
    for index, filename in enumerate(audio_filenames):
        note.fields[index] = f"Field {index + 1} [sound:{filename}]"
    deck_id = anki_mw.col.decks.id("Default")
    assert deck_id is not None
    anki_mw.col.add_note(note, deck_id)
    return note


def _sound_filename(field_html: str) -> str:
    match = re.search(r"\[sound:([^\]]+)\]", field_html)
    assert match is not None
    return match.group(1)


def _configure_ffmpeg(anki_mw, ffmpeg_config, **overrides: Any) -> None:
    config = anki_mw.addonManager.getConfig(ADDON_NUMERIC_ID) or {}
    processing_values = asdict(ffmpeg_config)
    processing_values.pop("dereverb", None)
    processing_values.pop("declick", None)
    config.update(processing_values)
    config.update(ffmpeg_config.dereverb.to_mapping())
    config.update(ffmpeg_config.declick.to_mapping())
    config.update(
        {
            "ffmpeg_path": ffmpeg_config.ffmpeg_path,
            "repeat_playback_by_default": False,
            "repeat_pause_seconds": 0.0,
            "chorusing_pause_seconds": 0.0,
            "chorusing_auto_advance_by_default": False,
            "chorusing_auto_advance_repeats": 3,
            "voice_recording_countdown_seconds": 0,
            "share_target": "litterbox",
            "show_graph_by_default": False,
            "selection_marker_shift_buttons_enabled": False,
            "visible_editor_buttons": list(DEFAULT_VISIBLE_EDITOR_BUTTONS),
            "editor_button_modes": dict(DEFAULT_EDITOR_BUTTON_MODES),
            "audio_processing_presets": [],
            **overrides,
        }
    )
    anki_mw.addonManager.writeConfig(ADDON_NUMERIC_ID, config)


def _artifact_root(anki_mw) -> Path:
    return Path(anki_mw.addonManager.addonsFolder(ADDON_NUMERIC_ID)) / "aqe_artifacts"


def _artifact_dirs_for_source(artifact_root: Path, source: Path) -> set[Path]:
    if not artifact_root.exists():
        return set()
    return set(artifact_root.glob(f"{source.stem}__*"))


def _cleanup_artifact_dirs(artifact_root: Path, source: Path) -> None:
    for run_dir in _artifact_dirs_for_source(artifact_root, source):
        shutil.rmtree(run_dir, ignore_errors=True)


def _button_selector(command: str, ord_: int = 0) -> str:
    return f'.aqe-controls[data-aqe-field-ord="{ord_}"] [data-aqe-command="{command}"]'


class _EditorTestParent(QWidget):
    editor: Any | None = None

    # noinspection PyPep8Naming
    def closeEvent(self, event) -> None:
        if self.editor is not None:
            self.editor.cleanup()
            self.editor = None
        super().closeEvent(event)


def _open_editor(anki_mw, note):
    from aqt.editor import Editor, EditorMode

    parent = _EditorTestParent()
    container = QWidget(parent)
    parent.resize(1400, 900)
    parent.show()
    editor = Editor(anki_mw, container, parent, editor_mode=EditorMode.BROWSER)
    parent.editor = editor
    editor.set_note(note, hide=False, focusTo=0)
    return editor, parent


def _wait_for_generated_mp3(note, media_dir: Path, previous_name: str, field_index: int = 0) -> str:
    wait_for_condition(
        lambda: (
            (filename := _sound_filename(note.fields[field_index])) != previous_name
            and "__aqe_" in filename
            and (media_dir / filename).is_file()
        ),
        timeout=30.0,
        message="Editor did not replace the field with a newly generated audio file",
    )
    return _sound_filename(note.fields[field_index])


def _click_and_wait_for_new_file(
    editor,
    note,
    media_dir: Path,
    command: str,
    previous_name: str,
    field_index: int = 0,
) -> str:
    click_selector(editor.web, _button_selector(command, field_index), timeout=5.0)
    return _wait_for_generated_mp3(note, media_dir, previous_name, field_index)


def _status_js(ord_: int = 0) -> str:
    return """
    (() => {
      const status = document.querySelector('[data-testid="aqe-status-__ORD__"]');
      return status ? {
        text: status.textContent,
        title: status.getAttribute('data-aqe-tooltip-content') || "",
        kind: status.dataset.kind || "",
        statusOwner: status.dataset.statusOwner || "",
      } : null;
    })()
    """.replace("__ORD__", str(ord_))


def _processing_status_js() -> str:
    return _status_js()


def _wait_for_status(
    editor,
    predicate,
    timeout: float = 10.0,
    ord_: int = 0,
):
    return wait_for_js_condition(
        editor.web,
        _status_js(ord_),
        predicate,
        timeout=timeout,
    )


def _wait_for_status_flow(
    editor,
    final_predicate,
    *,
    processing_predicate=None,
    timeout: float = 10.0,
    ord_: int = 0,
):
    try:
        _wait_for_status(
            editor,
            lambda status: status is not None
            and status["kind"] == "processing"
            and (processing_predicate(status) if processing_predicate else True),
            timeout=min(2.0, timeout),
            ord_=ord_,
        )
    except TimeoutError:
        pass
    return _wait_for_status(
        editor,
        lambda status: status is not None
        and status["kind"] != "processing"
        and final_predicate(status),
        timeout=timeout,
        ord_=ord_,
    )
