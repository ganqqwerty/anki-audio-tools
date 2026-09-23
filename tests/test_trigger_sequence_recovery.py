"""Regression tests for ordered rules, live generations, and interrupted writes."""

from dataclasses import replace
from types import SimpleNamespace

from anki_audio_quick_editor import trigger_executor
from anki_audio_quick_editor.batch_operation_types import BatchNoteResult
from anki_audio_quick_editor.trigger_scheduler import schedule_trigger_event
from anki_audio_quick_editor.trigger_state import TriggerStateStore, release_trigger
from tests.test_trigger_runner import _config, _Mw, _Note


class DeferredTaskman:
    def __init__(self):
        self.pending = []

    def run_in_background(self, task, done, *, uses_collection):
        assert uses_collection
        self.pending.append((task, done))

    def finish(self):
        task, done = self.pending.pop(0)
        result = task()
        done(SimpleNamespace(result=lambda: result))


def setup_sequence(tmp_path, monkeypatch):
    config = _config(event="edit")
    first = config["audio_trigger_rules"][0]
    config["audio_trigger_rules"].append({**first, "id": "second", "name": "Second"})
    note = _Note()
    mw = _Mw(config, note, tmp_path)
    mw.taskman = DeferredTaskman()
    calls = []

    def process(snapshot, *, rule, **_kwargs):
        source = snapshot.fields["Audio"]
        calls.append((rule.id, source))
        name = f"{rule.id}.flac"
        return BatchNoteResult(
            note_id=note.id, status="written", message="converted", target_field="Audio",
            target_html=f"[sound:{name}]", original_target_html=source,
            audio_filename=source.split("[sound:")[1].split("]")[0], written_filename=name,
        )

    monkeypatch.setattr(trigger_executor, "process_trigger_operation", process)
    return mw, note, calls


def state(mw):
    path = next((mw.addonManager.addon_dir / "aqe_artifacts" / "trigger_state").glob("*.json"))
    return TriggerStateStore.load(path)


def test_sequence_consumes_predecessor_and_does_not_repeat_after_text_edit(tmp_path, monkeypatch):
    mw, note, calls = setup_sequence(tmp_path, monkeypatch)
    assert schedule_trigger_event(mw, note, "edit") == 2
    assert len(mw.taskman.pending) == 1
    assert schedule_trigger_event(mw, note, "edit") == 0
    mw.taskman.finish()
    assert calls == [("clean", "before [sound:clip.mp3] after"), ("second", "[sound:clean.flac]")]
    entries = list(state(mw).entries.values())
    assert all(entry.status == "succeeded" for entry in entries)
    assert all(entry.last_handled_field_filename == "second.flac" for entry in entries)
    assert {entry.last_successful_output_filename for entry in entries} == {"clean.flac", "second.flac"}
    note["Audio"] += " text edit"
    assert schedule_trigger_event(mw, note, "edit") == 0


def test_manual_source_change_is_not_adopted_as_predecessor(tmp_path, monkeypatch):
    mw, note, calls = setup_sequence(tmp_path, monkeypatch)
    schedule_trigger_event(mw, note, "edit")
    note["Audio"] = "[sound:manual.mp3]"
    mw.taskman.finish()
    assert calls == []
    assert note["Audio"] == "[sound:manual.mp3]"
    assert all(entry.status == "failed" for entry in state(mw).entries.values())


def test_orphan_running_generations_retry_but_live_generations_do_not(tmp_path, monkeypatch):
    mw, note, calls = setup_sequence(tmp_path, monkeypatch)
    schedule_trigger_event(mw, note, "edit")
    store = state(mw)
    for key, entry in store.entries.items():
        release_trigger(store.path, key, entry.generation_token)
    assert schedule_trigger_event(mw, note, "edit") == 2
    mw.taskman.finish()  # The superseded task must not render or change the new token.
    assert calls == []
    assert all(entry.status == "running" for entry in state(mw).entries.values())
    mw.taskman.finish()
    assert len(calls) == 2


def test_recovery_recognizes_applied_checkpoint_without_rendering_twice(tmp_path, monkeypatch):
    mw, note, calls = setup_sequence(tmp_path, monkeypatch)
    mw.addonManager.config["audio_trigger_rules"].pop()
    schedule_trigger_event(mw, note, "edit")
    store = state(mw)
    key, entry = next(iter(store.entries.items()))
    note["Audio"] = "[sound:clean.flac]"
    store.set(key, replace(entry, pending_field_updates={"Audio": note["Audio"]}, pending_output_filename="clean.flac"))
    store.save()
    release_trigger(store.path, key, entry.generation_token)
    assert schedule_trigger_event(mw, note, "edit") == 0
    recovered = state(mw).get(key)
    assert recovered.status == "succeeded"
    assert recovered.last_handled_field_filename == "clean.flac"
    assert calls == []


def test_partial_failure_retries_only_failed_rule(tmp_path, monkeypatch):
    mw, note, calls = setup_sequence(tmp_path, monkeypatch)
    process = trigger_executor.process_trigger_operation

    def fail_second(snapshot, *, rule, **kwargs):
        if rule.id == "second":
            return BatchNoteResult(note_id=note.id, status="failed", message="render failed")
        return process(snapshot, rule=rule, **kwargs)

    monkeypatch.setattr(trigger_executor, "process_trigger_operation", fail_second)
    schedule_trigger_event(mw, note, "edit")
    mw.taskman.finish()
    monkeypatch.setattr(trigger_executor, "process_trigger_operation", process)
    assert schedule_trigger_event(mw, note, "edit") == 1
    mw.taskman.finish()
    assert [rule for rule, _source in calls] == ["clean", "second"]
    assert all(entry.last_handled_field_filename == "second.flac" for entry in state(mw).entries.values())
    assert schedule_trigger_event(mw, note, "edit") == 0


def test_recovery_does_not_adopt_manual_target_change(tmp_path, monkeypatch):
    mw, note, _calls = setup_sequence(tmp_path, monkeypatch)
    schedule_trigger_event(mw, note, "edit")
    store = state(mw)
    for key, entry in tuple(store.entries.items()):
        store.set(key, replace(entry, pending_field_updates={"Audio": "[sound:never-applied.flac]"}))
        release_trigger(store.path, key, entry.generation_token)
    store.save()
    note["Audio"] = "[sound:manual.mp3]"
    assert schedule_trigger_event(mw, note, "edit") == 2
    assert all(entry.input_filename == "manual.mp3" for entry in state(mw).entries.values())


def test_rules_with_different_source_fields_keep_their_inputs(tmp_path, monkeypatch):
    mw, note, calls = setup_sequence(tmp_path, monkeypatch)
    note["Other"] = "[sound:other.mp3]"
    mw.addonManager.config["audio_trigger_rules"][1]["source_field"] = "Other"

    def process(snapshot, *, rule, **_kwargs):
        source = snapshot.fields[rule.source_field]
        calls.append((rule.id, source))
        return BatchNoteResult(note_id=note.id, status="written", message="converted",
                               target_field=rule.source_field, target_html=f"[sound:{rule.id}.flac]",
                               original_target_html=source, written_filename=f"{rule.id}.flac")

    monkeypatch.setattr(trigger_executor, "process_trigger_operation", process)
    assert schedule_trigger_event(mw, note, "edit") == 2
    mw.taskman.finish()
    assert calls == [("clean", "before [sound:clip.mp3] after"), ("second", "[sound:other.mp3]")]
    assert schedule_trigger_event(mw, note, "edit") == 0


def test_new_process_does_not_inherit_live_trigger_reservations(tmp_path, monkeypatch):
    import subprocess
    import sys
    from pathlib import Path

    mw, note, _calls = setup_sequence(tmp_path, monkeypatch)
    schedule_trigger_event(mw, note, "edit")
    store = state(mw)
    module_path = Path(__file__).resolve().parents[1] / "addon/anki_audio_quick_editor/trigger_state.py"
    completed = subprocess.run(
        [sys.executable, "-c", """
import importlib.util
import sys
from pathlib import Path
spec = importlib.util.spec_from_file_location('restart_state', sys.argv[1])
state = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = state
spec.loader.exec_module(state)
store = state.TriggerStateStore.load(Path(sys.argv[2]))
for key, entry in store.entries.items():
    assert entry.status == 'running'
    live = state.is_live_trigger(store.path, key, entry.generation_token)
    assert not live
    assert state.should_schedule(entry, entry.input_filename, entry.action_fingerprint, live=live)
""", str(module_path), str(store.path)],
        check=False, capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    # The original process still owns its jobs and must not schedule duplicates.
    assert schedule_trigger_event(mw, note, "edit") == 0
    mw.taskman.finish()
