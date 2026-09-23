"""Regression tests for journal updates during in-memory Undo and Redo."""

import pytest

from anki_audio_quick_editor.audio_state import AudioEditState
from anki_audio_quick_editor.editor_callbacks import handle_bridge_command
from anki_audio_quick_editor.editor_persistent_undo import collection_id_for_editor
from anki_audio_quick_editor.editor_runtime import SESSIONS
from anki_audio_quick_editor.editor_session import EditorSession
from anki_audio_quick_editor.persistent_history import (
    PersistentHistoryRepository,
    PersistentHistoryUnavailableError,
)
from tests.test_editor_persistent_undo_integration import (
    _append_persistent_operation,
    _persistent_undo_editor,
)


def setup_history(tmp_path, monkeypatch):
    SESSIONS.clear()
    media = tmp_path / "media"
    media.mkdir()
    for name in ("a.mp3", "b.mp3", "c.mp3"):
        (media / name).write_bytes(name.encode())
    editor = _persistent_undo_editor(media, note_id=1001, field_html="[sound:c.mp3]")
    db = tmp_path / "history.sqlite3"
    monkeypatch.setattr("anki_audio_quick_editor.editor_persistent_undo.history_db_path_for_editor", lambda _editor: db)
    monkeypatch.setattr("aqt.qt.QTimer.singleShot", lambda _delay, callback: callback())
    session = EditorSession(state=AudioEditState("c.mp3"), current_filename="c.mp3", field_index=0)
    for old, new in (("a.mp3", "b.mp3"), ("b.mp3", "c.mp3")):
        operation_id = _append_persistent_operation(db, editor, old_filename=old, new_filename=new)
        session.undo_history.push(AudioEditState(old), old, persistent_operation_id=operation_id)
    SESSIONS[editor] = session
    return editor, session, PersistentHistoryRepository(db)


@pytest.mark.parametrize("redo", [False, True])
def test_memory_undo_reopen_uses_correct_persistent_head(tmp_path, monkeypatch, redo):
    editor, session, _repository = setup_history(tmp_path, monkeypatch)
    handle_bridge_command(editor, "aqe:undo")
    assert editor.note.fields == ["[sound:b.mp3]"]
    assert session.redo_history.entries[-1].persistent_operation_id is not None
    if redo:
        handle_bridge_command(editor, "aqe:redo")
        assert editor.note.fields == ["[sound:c.mp3]"]
    SESSIONS.clear()
    handle_bridge_command(editor, "aqe:undo")
    assert editor.note.fields == ["[sound:b.mp3]" if redo else "[sound:a.mp3]"]


def test_journal_failure_keeps_field_and_both_history_stacks(tmp_path, monkeypatch):
    editor, session, _repository = setup_history(tmp_path, monkeypatch)
    before = list(session.undo_history.entries)

    def fail(*_args, **_kwargs):
        raise PersistentHistoryUnavailableError("disk full")

    monkeypatch.setattr(PersistentHistoryRepository, "set_undone", fail)
    handle_bridge_command(editor, '{"command":"aqe:history-jump","fieldOrd":0,"direction":"undo","steps":2}')
    assert editor.note.fields == ["[sound:c.mp3]"]
    assert session.undo_history.entries == before
    assert session.redo_history.entries == []


def test_history_jump_updates_all_rows_in_journal(tmp_path, monkeypatch):
    editor, _session, repository = setup_history(tmp_path, monkeypatch)
    handle_bridge_command(editor, '{"command":"aqe:history-jump","fieldOrd":0,"direction":"undo","steps":2}')
    assert repository.latest_undoable(collection_id_for_editor(editor), 1001, 0) is None
    handle_bridge_command(editor, '{"command":"aqe:history-jump","fieldOrd":0,"direction":"redo","steps":2}')
    assert len(repository.recent_undoable(collection_id_for_editor(editor), 1001, 0, limit=10)) == 2
    assert editor.note.fields == ["[sound:c.mp3]"]
