"""Anki editor compatibility from source tag through an edited and reopened note."""

from pathlib import Path

import pytest
from tests.media_oracles import db_ratio, rms

from e2e.audible_audio_capture import (
    AUDIBLE_MANIFEST,
    AUDIBLE_SOURCE_NAME,
    analyze_audible_capture,
    enable_audible_worklet,
    finish_audible_capture,
    install_audible_capture,
)
from e2e.audio_corpus import (
    CODECS,
    build_reference,
    digest,
    expects_aac,
    record_result,
    verify_media,
)
from e2e.audio_gestures import click_command, plot_gesture
from e2e.conftest import import_runtime_addon_module
from e2e.editor_graph_helpers import _click_graph_and_wait, _graph_state_js
from e2e.editor_note_helpers import _open_editor, _sound_filename
from e2e.helpers import wait_for_condition, wait_for_js_condition
from e2e.test_editor_convert_workflow import _wait_for_generated_audio
from e2e.test_editor_real_media_repeat_workflow import (
    _install_real_audio_probe,
    _open_real_media_editor,
    _real_audio_probe_js,
    _stop_real_audio_playback,
    _wait_for_real_audio_ready,
    _wait_for_real_html_playback,
)

pytestmark = [pytest.mark.shared_desktop, pytest.mark.trusted_input]


def test_matrix_tracks_every_recognized_extension():
    assert {"." + ext for ext in CODECS} == import_runtime_addon_module(".sound_refs").SUPPORTED_AUDIO_EXTENSIONS


def _play(editor, position):
    _install_real_audio_probe(editor)
    click_command(editor, "aqe:play")
    _wait_for_real_html_playback(editor)
    wait_for_js_condition(
        editor.web, _real_audio_probe_js(),
        lambda s: s and s["currentTimeMs"] >= position + 620, timeout=5,
    )
    _stop_real_audio_playback(editor)
    return finish_audible_capture(editor)


@pytest.mark.parametrize("ext", CODECS)
def test_audible_format_edit_and_reopen(anki_mw, ffmpeg_config, tmp_path, ext):
    enable_audible_worklet(anki_mw)
    ffmpeg = Path(ffmpeg_config.ffmpeg_path)
    reference = build_reference(tmp_path, ffmpeg, ext)
    row = {"extension": ext, "codec": CODECS[ext], "hash": digest(reference), "passed": False}
    before = verify_media(reference, ffmpeg, CODECS[ext], report=row)
    media, source, note, editor, parent, graph = _open_real_media_editor(
        anki_mw, ffmpeg_config, reference, config_overrides={"output_format": "mp3", "volume_step_db": 15},
        require_browser_audio_ready=False,
    )
    try:
        row.update(duration=graph["durationMs"], analyzer=graph.get("analyzerName"))
        assert abs(graph["durationMs"] - 10000) <= 150, graph
        state = wait_for_js_condition(
            editor.web, _graph_state_js(), lambda s: s and s["htmlAudioReadinessState"] in ("ready", "failed"),
            timeout=10,
        )
        row["readiness"] = state["htmlAudioReadinessState"]
        row["reason"] = state["htmlAudioReadinessReason"]
        if CODECS[ext] == "aac" and not expects_aac():
            assert row["readiness"] == "failed"
            assert state["htmlAudioReadinessReason"] == "audio_error", state
        else:
            assert row["readiness"] == "ready", state
            plot_gesture(editor, 0.4)
            wait_for_js_condition(editor.web, _graph_state_js(), lambda s: abs(s["cursorMs"] - 4000) <= 25)
            install_audible_capture(editor, max_duration_ms=1800)
            capture = _play(editor, 4000)
            verdict = analyze_audible_capture(
                capture, contract=[{"kind": "segment", "source": AUDIBLE_SOURCE_NAME,
                                    "startMs": 4000, "endMs": 4620, "startPositionToleranceMs": 70,
                                    "endPositionToleranceMs": 150}],
                manifest_path=AUDIBLE_MANIFEST, source_file_name=AUDIBLE_SOURCE_NAME,
                options={"durationToleranceMs": 150, "maxLeadingSilenceMs": 350},
            )
            row.update(backend=capture["backend"], rate=capture["sampleRate"], segments=verdict["segments"])
            assert verdict["pass"], verdict
        click_command(editor, "aqe:volume-down")
        name = _wait_for_generated_audio(note, media, source.name, suffix=".mp3")
        wait_for_js_condition(editor.web, _graph_state_js(), lambda s: s and s["sourceFilename"] == name
                              and s["playbackState"] == "playing", timeout=12)
        after = verify_media(media / name, ffmpeg, "mp3")
        row["gainDb"] = db_ratio(rms(before), rms(after))
        assert abs(row["gainDb"] + 15) < 1.2, row
        assert digest(source) == row["hash"]
        _stop_real_audio_playback(editor)
        callbacks = []
        editor.call_after_note_saved(lambda: callbacks.append(True))
        wait_for_condition(lambda: bool(callbacks), timeout=5)
        wait_for_condition(lambda: _sound_filename(anki_mw.col.get_note(note.id).fields[0]) == name, timeout=5)
        editor.set_note(None)
        parent.close()
        saved = anki_mw.col.get_note(note.id)
        assert _sound_filename(saved.fields[0]) == name
        editor, parent = _open_editor(anki_mw, saved)
        _click_graph_and_wait(editor, lambda s: s["sourceFilename"] == name)
        _wait_for_real_audio_ready(editor)
        install_audible_capture(editor, max_duration_ms=1800)
        replay = _play(editor, 0)
        verdict = analyze_audible_capture(
            replay, contract=[{"kind": "segment", "source": AUDIBLE_SOURCE_NAME,
                               "startMs": 0, "endMs": 620, "startPositionToleranceMs": 100,
                               "endPositionToleranceMs": 160}],
            manifest_path=AUDIBLE_MANIFEST, source_file_name=AUDIBLE_SOURCE_NAME,
            options={"durationToleranceMs": 160, "maxLeadingSilenceMs": 350, "maxTransitionMs": 40},
        )
        row["replay"] = verdict["segments"]
        assert verdict["pass"], verdict
        row["passed"] = True
    finally:
        record_result(ext, row)
        if editor.web:
            _stop_real_audio_playback(editor)
            editor.set_note(None)
        parent.close()
