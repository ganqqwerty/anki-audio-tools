"""Reconcile interrupted trigger writes without applying an audio edit twice."""

from __future__ import annotations

from dataclasses import replace

from .trigger_rules import first_supported_sound_filename
from .trigger_state import (
    TriggerStateEntry,
    TriggerStateKey,
    TriggerStateStore,
    is_live_trigger,
    mark_succeeded,
)


def recover_applied_triggers(store: TriggerStateStore, note_id: int, fields: dict[str, str]) -> None:
    """Accept an orphan's checkpoint only when every intended field is present."""
    changed = False
    for key, entry in tuple(store.entries.items()):
        if not _recoverable(store, key, entry, note_id, fields):
            continue
        assert entry.generation_token is not None
        filename = first_supported_sound_filename(fields.get(key.source_field, ""))
        if filename is None:
            continue
        mark_succeeded(store, key, entry.generation_token, filename, entry.pending_output_filename)
        _normalize_recovered_source(store, key, entry.input_filename, filename)
        changed = True
    if changed:
        store.save()


def _recoverable(
    store: TriggerStateStore, key: TriggerStateKey, entry: TriggerStateEntry,
    note_id: int, fields: dict[str, str],
) -> bool:
    if key.note_id != note_id or entry.status != "running" or not entry.pending_field_updates:
        return False
    if entry.generation_token is None or is_live_trigger(store.path, key, entry.generation_token):
        return False
    return all(fields.get(field) == html for field, html in entry.pending_field_updates.items())


def _normalize_recovered_source(
    store: TriggerStateStore, key: TriggerStateKey, previous_filename: str | None, filename: str,
) -> None:
    for previous_key, previous in tuple(store.entries.items()):
        if (previous_key.note_id == key.note_id and previous_key.source_field == key.source_field
                and previous.status == "succeeded"
                and previous.last_handled_field_filename == previous_filename):
            store.set(previous_key, replace(previous, last_handled_field_filename=filename))
