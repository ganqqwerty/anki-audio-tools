"""Undo and redo behavior for editor audio edits."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from .editor_edit_history import UndoEntry
from .editor_history_settings import (
    DEFAULT_EDITOR_HISTORY_SIZE,
    normalize_editor_history_size,
)
from .editor_history_snapshot import HistorySnapshot, history_snapshot_for_field
from .editor_persistent_undo import (
    HistoryJournalError,
    update_history_journal,
)
from .editor_reload_status import reload_editor_with_pending_status
from .editor_session import EditorSession
from .editor_status import (
    redo_status_message,
    restored_status_summary,
    undo_status_message,
)
from .errors import AudioProcessingError
from .i18n import t
from .media_paths import existing_media_file_path
from .sound_refs import (
    replace_sound_reference,
    select_first_sound_reference,
)

if TYPE_CHECKING:
    from .editor_deps_protocols import HistoryDeps


def sync_history_availability(editor: Any, session: EditorSession, deps: HistoryDeps) -> None:
    """Reflect current undo/redo history into the editor toolbar."""
    deps.eval_history_snapshot(editor, session.field_index, history_snapshot(editor, session, deps))


def request_history_availability_after_edit(editor: Any, session: EditorSession, deps: HistoryDeps) -> None:
    """Retry history sync after the editor remounts controls."""
    deps.request_history_snapshot_after_edit(editor, session.field_index, history_snapshot(editor, session, deps))


def history_snapshot(editor: Any, session: EditorSession, deps: HistoryDeps) -> HistorySnapshot:
    """Return the current history snapshot for the session field."""
    latest_persistent_undo_item = getattr(deps, "latest_persistent_undo_item", lambda _editor, _field_index: None)
    persistent_undo_items = getattr(deps, "persistent_undo_items", None)
    return history_snapshot_for_field(
        editor,
        field_index=session.field_index,
        session=session,
        history_size=_history_size(editor, deps),
        can_persistent_undo=deps.can_persistent_undo,
        latest_persistent_undo_item=latest_persistent_undo_item,
        persistent_undo_items=persistent_undo_items,
    )


def _history_size(editor: Any, deps: HistoryDeps) -> object:
    if not hasattr(deps, "config"):
        return DEFAULT_EDITOR_HISTORY_SIZE
    try:
        config = deps.config(editor)
    except (AttributeError, TypeError):
        return DEFAULT_EDITOR_HISTORY_SIZE
    return config.get("editor_history_size", DEFAULT_EDITOR_HISTORY_SIZE)


def undo(editor: Any, deps: HistoryDeps) -> None:
    """Restore the previous generated audio reference for the current field."""
    session, _source_path = deps.session_and_source(editor)
    if deps.is_busy(session):
        deps.eval_status(editor, deps.still_processing_message, kind="processing")
        return
    previous = session.undo_history.entries[-1] if session.undo_history.entries else None
    if previous is None:
        if deps.restore_persistent_undo(editor, session):
            sync_history_availability(editor, session, deps)
            request_history_availability_after_edit(editor, session, deps)
            return
        deps.eval_status(editor, t("editor.status.nothing_to_undo"))
        return
    if not _commit_journal(editor, [previous], True, deps):
        return
    session.undo_history.pop()
    deps.restore_history_entry(
        editor,
        session,
        previous,
        redo_current=True,
        status=undo_status_message(previous),
    )


def redo(editor: Any, deps: HistoryDeps) -> None:
    """Restore the next generated audio reference for the current field."""
    session, _source_path = deps.session_and_source(editor)
    if deps.is_busy(session):
        deps.eval_status(editor, deps.still_processing_message, kind="processing")
        return
    next_entry = session.redo_history.entries[-1] if session.redo_history.entries else None
    if next_entry is None:
        deps.eval_status(editor, t("editor.status.nothing_to_redo"))
        return
    if not _commit_journal(editor, [next_entry], False, deps):
        return
    session.redo_history.pop()
    deps.restore_history_entry(
        editor,
        session,
        next_entry,
        redo_current=False,
        status=redo_status_message(next_entry),
    )


def history_jump(editor: Any, payload: Any, deps: HistoryDeps) -> None:
    """Restore a selected undo/redo history depth."""
    session, _source_path = deps.session_and_source(editor)
    if deps.is_busy(session):
        deps.eval_status(editor, deps.still_processing_message, kind="processing")
        return
    direction, steps = _history_jump_request(editor, payload, deps)
    if direction is None or steps is None:
        deps.eval_status(editor, t("editor.status.history_selection_unavailable"))
        return
    entries = _history_jump_entries(session, direction, steps)
    if entries is None:
        if _restore_persistent_history_jump(editor, session, direction, steps, deps):
            return
        deps.eval_status(editor, t("editor.status.history_selection_unavailable"))
        return
    if not _commit_journal(editor, entries, direction == "undo", deps):
        return
    stack = session.undo_history if direction == "undo" else session.redo_history
    for entry in entries:
        stack.pop()
        deps.restore_history_entry(
            editor,
            session,
            entry,
            redo_current=direction == "undo",
            status=undo_status_message(entry) if direction == "undo" else redo_status_message(entry),
        )


def _restore_persistent_history_jump(
    editor: Any,
    session: EditorSession,
    direction: str,
    steps: int,
    deps: HistoryDeps,
) -> bool:
    if direction != "undo" or session.undo_history.entries:
        return False
    restore_persistent_steps = getattr(deps, "restore_persistent_undo_steps", None)
    if not callable(restore_persistent_steps) or not restore_persistent_steps(editor, session, steps):
        return False
    sync_history_availability(editor, session, deps)
    request_history_availability_after_edit(editor, session, deps)
    return True


def _history_jump_request(editor: Any, payload: Any, deps: HistoryDeps) -> tuple[str | None, int | None]:
    field_ord = getattr(payload, "field_ord", None)
    if field_ord is None or int(field_ord) != int(deps.current_field_index(editor)):
        return None, None
    direction = getattr(payload, "history_direction", None)
    steps = getattr(payload, "history_steps", None)
    max_steps = normalize_editor_history_size(_history_size(editor, deps))
    if direction not in {"undo", "redo"} or not isinstance(steps, int) or steps < 1 or steps > max_steps:
        return None, None
    return direction, steps


def _history_jump_entries(
    session: EditorSession,
    direction: str,
    steps: int,
) -> list[UndoEntry] | None:
    stack = session.undo_history if direction == "undo" else session.redo_history
    if len(stack.entries) < steps:
        return None
    return list(reversed(stack.entries[-steps:]))


def _commit_journal(editor: Any, entries: list[UndoEntry], is_undo: bool, deps: HistoryDeps) -> bool:
    try:
        update_history_journal(editor, entries, undo=is_undo)
    except (HistoryJournalError, OSError) as exc:
        deps.eval_status(editor, str(exc), kind="error")
        return False
    return True


def restore_history_entry(
    editor: Any,
    session: EditorSession,
    entry: UndoEntry,
    *,
    redo_current: bool,
    status: str,
    deps: HistoryDeps,
) -> None:
    """Replace the current audio field with a history entry."""
    session.pending_editor_intent = None
    field_index = deps.current_field_index(editor)
    field_html = editor.note.fields[field_index]
    selection = select_first_sound_reference(field_html)
    if selection.selected is None:
        raise AudioProcessingError(deps.current_field_audio_missing)
    current_state = session.state
    current_filename = session.current_filename
    editor.note.fields[field_index] = replace_sound_reference(field_html, selection.selected, entry.filename)
    if redo_current:
        session.redo_history.push(
            current_state,
            current_filename,
            status_summary=session.status_summary,
            persistent_operation_id=entry.persistent_operation_id,
        )
    else:
        session.undo_history.push(
            current_state,
            current_filename,
            status_summary=session.status_summary,
            persistent_operation_id=entry.persistent_operation_id,
        )
    session.state = entry.state
    session.current_filename = entry.filename
    session.field_index = field_index
    session.status_summary = restored_status_summary(entry)
    session.cursor_ms = 0
    session.finish_processing_without_edit()
    restored_path = existing_media_file_path(Path(editor.mw.col.media.dir()), entry.filename)
    restored_mtime_ns = restored_path.stat().st_mtime_ns if restored_path is not None else None
    session.source_mtime_ns = restored_mtime_ns
    session.bind_backend_media_target(
        field_index,
        entry.filename,
        restored_mtime_ns,
        force_replacement=True,
    )
    deps.request_playback_after_edit(
        editor,
        field_index,
        require_graph_redraw=field_index in session.analysis.graph_active_fields,
        source_kind="existing_media",
    )
    reload_editor_with_pending_status(
        editor,
        session,
        field_index,
        message=status,
        deps=deps,
    )
    sync_history_availability(editor, session, deps)
    request_history_availability_after_edit(editor, session, deps)
    if field_index in session.analysis.graph_active_fields:
        deps.request_graph_redraw(editor, entry.filename)
