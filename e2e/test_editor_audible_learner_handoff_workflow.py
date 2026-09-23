"""Real PCM regression coverage for target repeat to learner playback handoff."""

import json
import wave

import pytest

from e2e.audible_audio_capture import (
    AUDIBLE_FIXTURE_DIR,
    AUDIBLE_MANIFEST,
    AUDIBLE_SOURCE_NAME,
    analyze_audible_capture,
    enable_audible_worklet,
    finish_audible_capture,
    install_audible_capture,
)
from e2e.conftest import runtime_addon_import_path
from e2e.editor_graph_helpers import _graph_state_js
from e2e.editor_note_helpers import DEFAULT_VISIBLE_EDITOR_BUTTONS, _button_selector
from e2e.editor_region_loop_helpers import _set_repeat, _shift_drag_region
from e2e.helpers import click_selector, run_js, wait_for_js_condition
from e2e.test_editor_real_media_repeat_workflow import (
    _install_real_audio_probe,
    _open_real_media_editor,
    _real_audio_probe_js,
    _stop_real_audio_playback,
    _trusted_click_selector,
    _wait_for_real_html_playback,
)
from e2e.test_editor_voice_recording_comparison_workflow import _FakeRecorderFactory

pytestmark = [pytest.mark.shared_desktop, pytest.mark.trusted_input]


def test_audible_play_yours_cancels_target_repeat_gap(anki_mw, ffmpeg_config, monkeypatch, tmp_path):
    enable_audible_worklet(anki_mw)
    learner = tmp_path / "learner-prefix.wav"
    with (
        wave.open(str(AUDIBLE_FIXTURE_DIR / AUDIBLE_SOURCE_NAME), "rb") as source,
        wave.open(str(learner), "wb") as output,
    ):
        output.setparams(source.getparams())
        output.writeframes(source.readframes(int(source.getframerate() * 0.8)))
    monkeypatch.setattr(runtime_addon_import_path(".editor_dependencies", "_native_recorder_factory"), _FakeRecorderFactory(learner))
    _media, _source, _note, editor, parent, _track = _open_real_media_editor(
        anki_mw, ffmpeg_config, AUDIBLE_FIXTURE_DIR / AUDIBLE_SOURCE_NAME,
        config_overrides={
            "repeat_pause_seconds": 1.0, "voice_recording_countdown_seconds": 0,
            "visible_editor_buttons": [*DEFAULT_VISIBLE_EDITOR_BUTTONS, "aqe:record-voice", "aqe:play-recording"],
        },
    )
    try:
        click_selector(editor.web, _button_selector("aqe:record-voice"))
        wait_for_js_condition(editor.web, _graph_state_js(), lambda s: s and s["learnerRecordingStatus"] == "recording", timeout=5)
        click_selector(editor.web, _button_selector("aqe:record-voice"))
        wait_for_js_condition(editor.web, _graph_state_js(), lambda s: s and s["learnerRecordingStatus"] == "ready", timeout=20)
        _shift_drag_region(editor, 0.02, 0.06)
        _set_repeat(editor, True)
        _install_real_audio_probe(editor)
        install_audible_capture(editor, max_duration_ms=4000)
        _click_visible_control(editor, "aqe:play")
        _wait_for_real_html_playback(editor)
        wait_for_js_condition(editor.web, _real_audio_probe_js(), lambda s: s and s["playCalls"] == 1 and s["paused"], timeout=5)
        _click_visible_control(editor, "aqe:play-recording")
        # Capture beyond the old repeat deadline, including silence after the learner prefix.
        wait_for_js_condition(editor.web, "window.__aqeAudibleCapture?.status()", lambda s: s and s["totalFrames"] >= s["sampleRate"] * 3.2, timeout=6)
        capture = finish_audible_capture(editor)
        verdict = analyze_audible_capture(
            capture,
            contract=[
                {"kind": "segment", "source": AUDIBLE_SOURCE_NAME, "startMs": 200, "endMs": 600,
                 "startPositionToleranceMs": 90, "endPositionToleranceMs": 130},
                {"kind": "silence", "minMs": 0, "maxMs": 700},
                {"kind": "segment", "source": AUDIBLE_SOURCE_NAME, "startMs": 0, "endMs": 800,
                 "startPositionToleranceMs": 90, "endPositionToleranceMs": 130},
                {"kind": "silence", "minMs": 800, "maxMs": 2500},
            ],
            manifest_path=AUDIBLE_MANIFEST, source_file_name=AUDIBLE_SOURCE_NAME,
            options={"durationToleranceMs": 190, "maxTransitionMs": 250},
        )
        assert verdict["pass"], json.dumps(verdict, indent=2)
    finally:
        _stop_real_audio_playback(editor)
        editor.set_note(None)
        parent.close()


def _click_visible_control(editor, command):
    selector = _button_selector(command)
    run_js(editor.web, f"document.querySelector({json.dumps(selector)})?.scrollIntoView({{block: 'center'}})")
    wait_for_js_condition(editor.web, f"""
        (() => {{
            const node = document.querySelector({json.dumps(selector)});
            if (!node || node.disabled) return false;
            const rect = node.getBoundingClientRect();
            const hit = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
            return hit === node || node.contains(hit);
        }})()
    """, timeout=5)
    _trusted_click_selector(editor, selector)
