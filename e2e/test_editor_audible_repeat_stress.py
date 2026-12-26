"""Observe unlimited repeat across user actions and old timer deadlines."""

import os
import wave

import pytest
from PyQt6.QtTest import QTest
from tests.media_oracles import db_ratio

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
from e2e.audio_gestures import click_command, click_visible, plot_gesture
from e2e.editor_region_loop_helpers import _set_repeat
from e2e.helpers import wait_for_js_condition
from e2e.test_editor_convert_workflow import _wait_for_generated_audio
from e2e.test_editor_real_media_repeat_workflow import (
    _install_real_audio_probe,
    _open_real_media_editor,
    _real_audio_probe_js,
    _stop_real_audio_playback,
)

pytestmark = [pytest.mark.shared_desktop, pytest.mark.trusted_input]
MENU = '[data-testid="aqe-split-0-play-menu"]'


def _at_pass(editor, number, *, gap=False):
    return wait_for_js_condition(
        editor.web, _real_audio_probe_js(),
        lambda s: s and s["playCalls"] == number and s["paused"] == gap
        and (gap or 4050 <= s["currentTimeMs"] < 4300), timeout=6,
    )


def _expected_passes(count, gap):
    events = []
    for index in range(count):
        if index:
            events.append({"kind": "silence", "minMs": max(0, gap - 80), "maxMs": gap + 100})
        events.append({
            "kind": "segment", "source": AUDIBLE_SOURCE_NAME,
            "startMs": 4000, "endMs": 4500, "startPositionToleranceMs": 70,
            "endPositionToleranceMs": 90,
        })
    events.append({"kind": "silence", "minMs": 1300, "maxMs": 2400})
    return events


@pytest.mark.parametrize("gap", [0, 200])
def test_audible_unlimited_repeat_survives_view_changes(anki_mw, ffmpeg_config, gap):
    """Require every pass and silence beyond two possible stale restarts."""
    count = 100 if os.environ.get("AQE_AUDIO_SOAK") == "1" else 12
    enable_audible_worklet(anki_mw)
    _, _, _, editor, parent, _ = _open_real_media_editor(
        anki_mw, ffmpeg_config, AUDIBLE_FIXTURE_DIR / AUDIBLE_SOURCE_NAME,
        config_overrides={"repeat_pause_seconds": gap / 1000},
    )
    try:
        plot_gesture(editor, 0.4, 0.45, shift=True)
        _set_repeat(editor, True)
        _install_real_audio_probe(editor)
        install_audible_capture(editor, max_duration_ms=count * (650 + gap) + 3000)
        click_command(editor, "aqe:play")
        actions = []
        controls = {
            3: [MENU, MENU],
            5: ['[data-testid="aqe-zoom-in-0"]'],
            7: ['[data-testid="aqe-zoom-fit-0"]'],
            count: [MENU],
        }
        for number in range(1, count + 1):
            state = _at_pass(editor, number)
            assert state["state"]["repeatEnabled"]
            assert not state["loop"]
            for selector in controls.get(number, []):
                action = click_visible(editor, selector)
                assert action["pass"] == number, action
                assert not action["paused"], action
                actions.append({"selector": selector, **action})
        if gap:
            _at_pass(editor, count, gap=True)
        disabled = click_visible(editor, '[data-testid="aqe-repeat-0"]')
        assert disabled["pass"] == count, disabled
        assert disabled["paused"] == bool(gap), disabled
        wait_for_js_condition(editor.web, _real_audio_probe_js(), lambda s: s and s["paused"]
                              and s["state"]["playbackState"] == "stopped", timeout=3)
        QTest.qWait(1600)
        final = wait_for_js_condition(editor.web, _real_audio_probe_js())
        assert final["playCalls"] == count
        assert final["paused"], final
        capture = finish_audible_capture(editor)
        assert capture["totalFrames"] < capture["maxFrames"]
        verdict = analyze_audible_capture(
            capture, contract=_expected_passes(count, gap), manifest_path=AUDIBLE_MANIFEST,
            source_file_name=AUDIBLE_SOURCE_NAME,
            options={"durationToleranceMs": 90, "maxTransitionMs": 40, "maxLeadingSilenceMs": 300},
        )
        record_result(f"repeat-{gap}", {"passes": count, "gap": gap, "backend": capture["backend"],
                                       "actions": actions, "disabled": disabled, **verdict})
        assert verdict["pass"], verdict["failures"]
    finally:
        _stop_real_audio_playback(editor)
        editor.set_note(None)
        parent.close()


def test_audible_volume_edit_during_gap_repeats_only_new_audio(anki_mw, ffmpeg_config, tmp_path):
    """Distinguish the old and edited files even when they have identical timing."""
    path = tmp_path / "short-loop.wav"
    with wave.open(str(AUDIBLE_FIXTURE_DIR / AUDIBLE_SOURCE_NAME)) as src, wave.open(str(path), "wb") as out:
        out.setparams(src.getparams())
        out.writeframes(src.readframes(round(src.getframerate() * 0.65)))
    enable_audible_worklet(anki_mw)
    media, source, note, editor, parent, _ = _open_real_media_editor(
        anki_mw, ffmpeg_config, path,
        config_overrides={"repeat_pause_seconds": 0.6, "volume_step_db": 15, "output_format": "wav"},
    )
    try:
        _set_repeat(editor, True)
        _install_real_audio_probe(editor)
        # Keep observing the old element across the edit. The editor must stop it,
        # and the probe must stay connected while the new element takes over.
        install_audible_capture(editor, max_duration_ms=13000, retain_old_sources=True)
        click_command(editor, "aqe:play")
        _at_pass(editor, 3, gap=True)
        edited = click_command(editor, "aqe:volume-down")
        assert edited["pass"] == 3, edited
        assert edited["paused"], edited
        name = _wait_for_generated_audio(note, media, source.name, suffix=".wav")
        wait_for_js_condition(
            editor.web, _real_audio_probe_js(),
            lambda s: s and s["state"]["sourceFilename"] == name and s["playCalls"] == 6
            and not s["paused"] and 50 <= s["currentTimeMs"] <= 350, timeout=7,
        )
        click_visible(editor, MENU)
        click_visible(editor, '[data-testid="aqe-repeat-0"]')
        wait_for_js_condition(editor.web, _real_audio_probe_js(), lambda s: s and s["paused"], timeout=2)
        QTest.qWait(1600)
        capture = finish_audible_capture(editor)
        assert capture["totalFrames"] < capture["maxFrames"]
        events = []
        for index in range(6):
            if index:
                events.append({"kind": "silence", "minMs": 50 if index == 3 else 500,
                               "maxMs": 3000 if index == 3 else 740})
            events.append({"kind": "segment", "source": AUDIBLE_SOURCE_NAME,
                           "startMs": 0, "endMs": 650, "startPositionToleranceMs": 70,
                           "endPositionToleranceMs": 80})
        events.append({"kind": "silence", "minMs": 1350, "maxMs": 2000})
        verdict = analyze_audible_capture(
            capture, contract=events, manifest_path=AUDIBLE_MANIFEST, source_file_name=AUDIBLE_SOURCE_NAME,
            options={"durationToleranceMs": 90, "maxTransitionMs": 40, "maxLeadingSilenceMs": 300},
        )
        assert verdict["pass"], verdict["failures"]
        levels = [s["meanRms"] for s in verdict["segments"] if s["kind"] == "content"]
        gains = [db_ratio(levels[0], level) for level in levels[3:]]
        assert len(gains) == 3
        assert all(abs(db + 15) < 1 for db in gains), gains
        record_result("edit-gap", {"gains": gains, "edited": edited, "passed": True})
    finally:
        _stop_real_audio_playback(editor)
        editor.set_note(None)
        parent.close()
