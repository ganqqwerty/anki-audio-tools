"""Batch loudness, field scope and note safety."""

import threading

import pytest

from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.batch_normalization import gain_from_report
from anki_audio_quick_editor.batch_operations import (
    BatchNoteSnapshot,
    field_groups_for_notes,
    process_note_batch_operation,
)
from anki_audio_quick_editor.browser_batch_runner import run_batch
from anki_audio_quick_editor.browser_dialog_state import (
    request_from_batch_start_payload,
)
from tests.browser_batch_fixtures import FakeCol


@pytest.mark.parametrize(("lufs", "peak", "expected"), [
    (-24, -12, 8), (-11, -1, -5), (-23, -3, 1.5), (-36, -20, 12),
    (-16.3, -5, 0), (-16.5, -5, 0.5), (-15.5, -5, -0.5),
    (-16, -1.25, -0.25), ("-inf", "-inf", 0),
])
def test_normalization_gain(lufs, peak, expected):
    assert gain_from_report({"input_i": lufs, "input_tp": peak})[0] == expected


@pytest.mark.parametrize("report", [{}, {"input_i": "nan"}, {"input_i": -22, "input_tp": "-inf"}])
def test_invalid_analysis(report):
    with pytest.raises(ValueError, match="Invalid"):
        gain_from_report(report)


def _request(groups, fields):
    return request_from_batch_start_payload({
        "operation": "normalize_volume", "parameters": {}, "source_field": "",
        "field_selections": [{"notetype_name": "Basic", "fields": fields}],
    }, groups=groups)


def test_field_scope_and_invalid_requests():
    groups = field_groups_for_notes([
        BatchNoteSnapshot(1, "Basic", {"A": "text", "B": "", "C": ""}),
        BatchNoteSnapshot(2, "Basic", {"A": "[sound:x.wav]", "B": "[sound:x.mov]"}),
        BatchNoteSnapshot(3, "Other", {"C": "[sound:y.wav]"}),
    ])
    assert groups[0].sound_fields == ("A", "B")
    assert _request(groups, ["B"]).field_selections == {"Basic": ("B",)}
    for fields in ([], ["C"], ["unknown"], ["A", "A"]):
        with pytest.raises(ValueError, match="audio field"):
            _request(groups, fields)


def test_all_markers_and_atomic_failure(tmp_path, monkeypatch):
    note = BatchNoteSnapshot(1, "Basic", {
        "A": "<b>[sound:a.wav]</b>[sound:x.mov] [sound:a.wav]",
        "B": "[sound:b.wav]", "C": "[sound:a.wav]",
    })
    groups = field_groups_for_notes([note])
    (tmp_path / "a.wav").write_bytes(b"original")
    writes = []

    def render(source, config, directory):
        return source, "+3 dB"

    def write(name, data):
        writes.append(data)
        return "new.wav"

    monkeypatch.setattr("anki_audio_quick_editor.batch_normalization.render_normalized", render)

    def run(fields):
        return process_note_batch_operation(
            note, request=_request(groups, fields), media_dir=tmp_path,
            config=AudioProcessingConfig(), media_writer=write,
        )

    failed = run(["A", "B"])
    assert failed.failure
    assert failed.field_updates is None
    assert not writes
    result = run(["A"])
    assert result.field_updates == {"A": "<b>[sound:new.wav]</b>[sound:x.mov] [sound:new.wav]"}
    assert result.original_field_html == {"A": note.fields["A"]}
    assert writes == [b"original"]


def test_failed_media_write_leaves_note_intact_and_continues(tmp_path, monkeypatch):
    col = FakeCol()
    col.notes[1].fields["Image"] = "[sound:second.mp3]"
    first = col.notes[1].fields.copy()
    for name in ("clip.mp3", "second.mp3"):
        (tmp_path / name).write_bytes(b"source")
    staged = []

    def render(source, config, directory):
        output = directory / source.name
        output.write_bytes(b"processed")
        staged.append(output)
        return output, "+3 dB"

    def write(name, data):
        if name == "second.mp3":
            raise OSError("disk full")
        return "result.mp3"

    monkeypatch.setattr("anki_audio_quick_editor.batch_normalization.render_normalized", render)
    col.media.write_data = write
    groups = field_groups_for_notes([BatchNoteSnapshot(1, "Basic", first)])
    report = run_batch(
        col, [1, 2], _request(groups, ["Audio", "Image"]), tmp_path, AudioProcessingConfig(),
        threading.Event(), lambda _: None, lambda *_: None,
    )
    assert (report.failures, report.written) == (1, 1)
    assert col.notes[1].fields == first
    assert col.notes[2].fields["Audio"] == "[sound:result.mp3]"
    assert col.updated == [2]
    assert col.merged == [42]
    assert all(not output.exists() for output in staged)


def test_no_applicable_clips_create_no_undo_step(tmp_path):
    col = FakeCol()
    col.notes[1].fields["Audio"] = "[sound:unsupported.mov]"
    col.notes[2].fields["Audio"] = "text"
    groups = field_groups_for_notes([BatchNoteSnapshot(1, "Basic", col.notes[1].fields)])
    report = run_batch(
        col, [1, 2], _request(groups, ["Audio"]), tmp_path, AudioProcessingConfig(),
        threading.Event(), lambda _: None, lambda *_: None,
    )
    assert report.skipped == 2
    assert not col.custom_undo_entries
