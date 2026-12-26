"""Verify graph placement and concurrent browser PCM against known pitch steps."""

import pytest
from PyQt6.QtTest import QTest
from tests.pitch_signal import EDGES, write_pitch_signal

from e2e.audible_audio_capture import (
    enable_audible_worklet,
    finish_audible_capture,
    install_audible_capture,
    save_audio_failure,
)
from e2e.audio_corpus import record_result
from e2e.audio_gestures import click_command, click_visible, plot_gesture
from e2e.editor_region_loop_helpers import _set_repeat
from e2e.helpers import wait_for_js, wait_for_js_condition
from e2e.pitch_measurement import analyze_pitch_capture, rendered_edges, trace_cursor
from e2e.test_editor_real_media_repeat_workflow import (
    _install_real_audio_probe,
    _open_real_media_editor,
    _real_audio_probe_js,
    _stop_real_audio_playback,
)

pytestmark = [pytest.mark.shared_desktop, pytest.mark.trusted_input]


def _aligned(actual, expected):
    return len(actual) == len(expected) and all(abs(a - b) <= 50 for a, b in zip(actual, expected, strict=True))


@pytest.mark.parametrize("mode", ["full", "seek", "repeat", "stall"])
def test_audible_pitch_edges_match_rendered_cursor(anki_mw, ffmpeg_config, tmp_path, mode):
    enable_audible_worklet(anki_mw)
    path = tmp_path / f"pitch-{mode}.wav"
    write_pitch_signal(path)
    _, _, _, editor, parent, _ = _open_real_media_editor(
        anki_mw, ffmpeg_config, path, config_overrides={"graph_smoothness": "raw", "repeat_pause_seconds": 0.2},
    )
    try:
        edges = rendered_edges(editor)
        assert _aligned(edges, EDGES), edges
        assert not _aligned([t + 100 for t in edges], EDGES)
        if mode == "seek":
            plot_gesture(editor, 0.25)
        if mode == "repeat":
            _set_repeat(editor, True)
        _install_real_audio_probe(editor)
        install_audible_capture(editor, max_duration_ms=8000)
        trace_cursor(editor)
        click_command(editor, "aqe:play")
        if mode == "stall":
            wait_for_js_condition(editor.web, _real_audio_probe_js(),
                                  lambda s: s and s["currentTimeMs"] >= 100)
            # Hold the real decoder before the first pitch step without pausing the session.
            clock = "window.__aqeAudibleCapture.audio"
            before = wait_for_js(editor.web, f"({clock}.playbackRate = 0, {clock}.currentTime)")
            QTest.qWait(200)
            after = wait_for_js(editor.web, f"({clock}.playbackRate = 1, {clock}.currentTime)")
            assert abs(after - before) < 0.03
        if mode == "full":
            wait_for_js_condition(editor.web, _real_audio_probe_js(), lambda s: s and s["currentTimeMs"] >= 650)
            click_visible(editor, '[data-testid="aqe-zoom-in-0"]')
        passes = 2 if mode == "repeat" else 1
        wait_for_js_condition(editor.web, _real_audio_probe_js(), lambda s: s and s["playCalls"] == passes
                              and s["currentTimeMs"] > 2850, timeout=10)
        capture = finish_audible_capture(editor)
        frames = wait_for_js(editor.web, "window.__pitchFrames")
        try:
            result = analyze_pitch_capture(capture, frames, start=800 if mode == "seek" else 0, passes=passes)
            record_result(f"pitch-{mode}", {"staticMs": edges, "frames": len(frames), **result})
            assert result["worstMs"] <= 80, result
            assert abs(result["medianMs"]) <= 45, result
            for offset in (-100, 100):
                shifted = [[pos + offset, *times] for pos, *times in frames]
                bad = analyze_pitch_capture(capture, shifted, start=800 if mode == "seek" else 0, passes=passes)
                assert bad["medianMs"] * offset > 4500, bad
        except AssertionError:
            save_audio_failure(capture, {"frames": frames, "staticMs": edges})
            raise
    finally:
        _stop_real_audio_playback(editor)
        editor.set_note(None)
        parent.close()


def test_pitch_timeline_rescales_after_speed_change_and_undo(anki_mw, ffmpeg_config, tmp_path):
    from e2e.editor_graph_helpers import _graph_state_js

    path = tmp_path / "pitch-edit.wav"
    write_pitch_signal(path)
    _, _, _, editor, parent, _ = _open_real_media_editor(
        anki_mw, ffmpeg_config, path,
        config_overrides={"graph_smoothness": "raw", "speed_step": 1.25, "output_format": "wav"},
    )
    try:
        assert _aligned(rendered_edges(editor), EDGES)
        for command, scale in (("aqe:faster", 0.8), ("aqe:undo", 1)):
            click_command(editor, command)
            state = wait_for_js_condition(
                editor.web, _graph_state_js(),
                lambda s, scale=scale: s and s["hasTrack"] and bool(s["sourceFilename"])
                and (s["sourceFilename"] == path.name) == (scale == 1)
                and abs(s["durationMs"] - 3200 * scale) <= 50, timeout=12,
            )
            edges = rendered_edges(editor)
            assert _aligned(edges, [edge * scale for edge in EDGES]), (edges, state)
    finally:
        _stop_real_audio_playback(editor)
        editor.set_note(None)
        parent.close()
