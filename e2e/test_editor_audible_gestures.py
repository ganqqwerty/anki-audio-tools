"""Verify source position after trusted mouse input, including live seeks."""

import pytest
from PyQt6.QtTest import QTest

from e2e.audible_audio_capture import (
    AUDIBLE_FIXTURE_DIR,
    AUDIBLE_MANIFEST,
    AUDIBLE_SOURCE_NAME,
    analyze_audible_capture,
    enable_audible_worklet,
    finish_audible_capture,
    install_audible_capture,
)
from e2e.audio_corpus import record_result
from e2e.audio_gestures import click_command, plot_gesture
from e2e.helpers import wait_for_js_condition
from e2e.test_editor_real_media_repeat_workflow import (
    _install_real_audio_probe,
    _open_real_media_editor,
    _real_audio_probe_js,
    _stop_real_audio_playback,
    _wait_for_real_html_playback,
)

pytestmark = [pytest.mark.shared_desktop, pytest.mark.trusted_input]


def _wait_at(editor, start, end):
    return wait_for_js_condition(
        editor.web, _real_audio_probe_js(),
        lambda s: s and not s["paused"] and start <= s["currentTimeMs"] <= end, timeout=4,
    )


def _segment(start, duration, tolerance):
    return {
        "kind": "segment", "source": AUDIBLE_SOURCE_NAME,
        "startMs": start, "endMs": start + duration,
        "endPositionToleranceMs": tolerance, "startPositionToleranceMs": 70,
        "minDurationMs": duration - tolerance, "maxDurationMs": duration + tolerance,
    }


@pytest.mark.parametrize(("ext", "paused"), [("wav", False), ("mp3", False), ("wav", True)])
def test_audible_pointer_seek_and_reverse(anki_mw, ffmpeg_config, ext, paused):
    enable_audible_worklet(anki_mw)
    _, _, _, editor, parent, _ = _open_real_media_editor(
        anki_mw, ffmpeg_config, AUDIBLE_FIXTURE_DIR / f"addressable-timecode.{ext}",
    )
    try:
        _install_real_audio_probe(editor)
        install_audible_capture(editor, max_duration_ms=5000)
        click_command(editor, "aqe:play")
        _wait_for_real_html_playback(editor)
        _wait_at(editor, 400, 850)
        if paused:
            click_command(editor, "aqe:play")
        forward = plot_gesture(editor, 0.1, 0.7)
        if paused:
            click_command(editor, "aqe:play")
        _wait_at(editor, 7700, 8100)
        backward = plot_gesture(editor, 0.8, 0.2)
        _wait_at(editor, 2700, 3100)
        click_command(editor, "aqe:play")
        QTest.qWait(350)
        capture = finish_audible_capture(editor)
        assert capture["totalFrames"] < capture["maxFrames"]
        verdict = analyze_audible_capture(
            capture, contract=[
                _segment(0, 500, 240),
                {"kind": "silence", "minMs": 60, "maxMs": 800 if paused else 380},
                _segment(7000, 700, 180),
                {"kind": "silence", "minMs": 60, "maxMs": 380},
                _segment(2000, 700, 180),
                {"kind": "silence", "minMs": 200, "maxMs": 700},
            ], manifest_path=AUDIBLE_MANIFEST, source_file_name=AUDIBLE_SOURCE_NAME,
            options={"maxLeadingSilenceMs": 350, "maxTransitionMs": 40},
        )
        record_result(f"seek-{ext}-{paused}", {
            "forward": forward, "reverse": backward, "backend": capture["backend"],
            "segments": verdict["segments"], "passed": verdict["pass"],
        })
        assert verdict["pass"], verdict
    finally:
        _stop_real_audio_playback(editor)
        editor.set_note(None)
        parent.close()


def test_audible_rapid_seeks_and_release_outside_plot(anki_mw, ffmpeg_config):
    enable_audible_worklet(anki_mw)
    _, _, _, editor, parent, _ = _open_real_media_editor(
        anki_mw, ffmpeg_config, AUDIBLE_FIXTURE_DIR / AUDIBLE_SOURCE_NAME,
    )
    try:
        _install_real_audio_probe(editor)
        install_audible_capture(editor, max_duration_ms=4000)
        plot_gesture(editor, 0.75)
        plot_gesture(editor, 0.35)
        outside = plot_gesture(editor, 0.4, -0.02)
        click_command(editor, "aqe:play")
        _wait_at(editor, 600, 900)
        _stop_real_audio_playback(editor)
        capture = finish_audible_capture(editor)
        verdict = analyze_audible_capture(
            capture, contract=[_segment(0, 600, 180)], manifest_path=AUDIBLE_MANIFEST,
            source_file_name=AUDIBLE_SOURCE_NAME, options={"maxLeadingSilenceMs": 1400},
        )
        assert verdict["pass"], (outside, verdict)
    finally:
        _stop_real_audio_playback(editor)
        editor.set_note(None)
        parent.close()


def test_audible_pause_and_resume_preserve_source_continuity(anki_mw, ffmpeg_config):
    """Compare both sides of the pause in decoded source time."""
    enable_audible_worklet(anki_mw)
    _, _, _, editor, parent, _ = _open_real_media_editor(
        anki_mw, ffmpeg_config, AUDIBLE_FIXTURE_DIR / AUDIBLE_SOURCE_NAME,
    )
    try:
        _install_real_audio_probe(editor)
        install_audible_capture(editor, max_duration_ms=4000)
        click_command(editor, "aqe:play")
        _wait_at(editor, 650, 900)
        paused = click_command(editor, "aqe:play")
        wait_for_js_condition(editor.web, _real_audio_probe_js(), lambda s: s and s["paused"], timeout=3)
        QTest.qWait(400)
        resumed = click_command(editor, "aqe:play")
        position = round(paused["sourceMs"])
        _wait_at(editor, position + 600, position + 900)
        _stop_real_audio_playback(editor)
        capture = finish_audible_capture(editor)
        assert capture["totalFrames"] < capture["maxFrames"]
        verdict = analyze_audible_capture(
            capture, contract=[
                _segment(0, position, 100),
                {"kind": "silence", "minMs": 300, "maxMs": 800},
                _segment(position, 600, 150),
            ], manifest_path=AUDIBLE_MANIFEST, source_file_name=AUDIBLE_SOURCE_NAME,
            options={"maxLeadingSilenceMs": 350, "maxTransitionMs": 40},
        )
        assert verdict["pass"], verdict
        before, after = [s for s in verdict["segments"] if s["kind"] == "content"]
        jump = after["sourceStartMs"] - before["sourceEndMs"]
        record_result("resume", {"paused": paused, "resumed": resumed, "jumpMs": jump,
                                 "passed": abs(jump) <= 70, "segments": verdict["segments"]})
        assert abs(jump) <= 70, (jump, before, after)
    finally:
        _stop_real_audio_playback(editor)
        editor.set_note(None)
        parent.close()
