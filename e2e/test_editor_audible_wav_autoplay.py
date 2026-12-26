"""First edit and playback retry in a fresh Anki WebView."""

from pathlib import Path

import pytest
from tests.media_oracles import db_ratio, decode_mono_f32, window_rms

from e2e.audible_audio_capture import (
    AUDIBLE_FIXTURE_DIR,
    AUDIBLE_MANIFEST,
    AUDIBLE_SOURCE_NAME,
    analyze_audible_capture,
    enable_audible_worklet,
    finish_audible_capture,
    install_audible_capture,
)
from e2e.audio_gestures import click_command
from e2e.editor_note_helpers import _button_selector, _sound_filename, _wait_for_status
from e2e.editor_processing_workflow_helpers import expected_final_status
from e2e.helpers import click_selector, wait_for_js, wait_for_js_condition
from e2e.test_editor_convert_workflow import _wait_for_generated_audio
from e2e.test_editor_real_media_repeat_workflow import (
    _install_real_audio_probe,
    _open_real_media_editor,
    _real_audio_probe_js,
    _stop_real_audio_playback,
)

pytestmark = [pytest.mark.shared_desktop, pytest.mark.trusted_input]
EDIT = "aqe:volume-down"
WARNING = """(() => {
  const node = document.querySelector('[data-testid="aqe-playback-warning-0"]');
  return node && {hidden: node.hidden, text: node.textContent};
})()"""


def _check_blocked_autoplay(editor, generated: str) -> None:
    warning = wait_for_js_condition(editor.web, WARNING, lambda w: w and not w["hidden"], timeout=8)
    assert warning["text"] == "Automatic playback was blocked. Click Play to listen."
    _wait_for_status(editor, lambda s: s and s["statusOwner"] == "edit" and s["text"] == expected_final_status(EDIT))
    blocked = wait_for_js(editor.web, _real_audio_probe_js())
    assert blocked["state"]["sourceFilename"] == generated
    assert blocked["state"]["playbackState"] == "stopped"
    assert blocked["state"]["practiceProgramKind"] is None
    assert blocked["errorCode"] is None
    assert blocked["paused"]
    assert blocked["playCalls"] == 1
    assert any(event["type"] == "play-rejected" for event in blocked["events"])


@pytest.mark.parametrize("scripted", [False, True], ids=["first-trusted-edit", "blocked-then-play"])
def test_audible_first_wav_edit_plays_from_start(anki_mw, ffmpeg_config, scripted: bool) -> None:
    """Check the edited signal without priming the page with a previous Play click."""
    enable_audible_worklet(anki_mw)
    media, source, note, editor, parent, _ = _open_real_media_editor(
        anki_mw, ffmpeg_config, AUDIBLE_FIXTURE_DIR / AUDIBLE_SOURCE_NAME,
        config_overrides={"output_format": "wav", "volume_step_db": 15},
    )
    try:
        _install_real_audio_probe(editor)
        assert not wait_for_js(editor.web, "navigator.userActivation.hasBeenActive")
        if scripted:
            editor.web.setPlaybackRequiresGesture(True)
            click_selector(editor.web, _button_selector(EDIT))
            generated = _wait_for_generated_audio(note, media, source.name, suffix=".wav")
            _check_blocked_autoplay(editor, generated)

        # Resume the capture context on the first trusted gesture in either case.
        install_audible_capture(editor, max_duration_ms=4200)
        click_command(editor, "aqe:play" if scripted else EDIT)
        if not scripted:
            generated = _wait_for_generated_audio(note, media, source.name, suffix=".wav")
        playing = wait_for_js_condition(
            editor.web, _real_audio_probe_js(),
            lambda s: s and s["state"]["sourceFilename"] == generated
            and s["state"]["playbackState"] == "playing" and s["currentTimeMs"] >= 600,
            timeout=8,
        )
        capture = finish_audible_capture(editor)
        assert playing["playCalls"] == (2 if scripted else 1)
        assert playing["errorCode"] is None
        assert not playing["paused"]
        assert playing["backendPlaybackRequests"] == []
        assert playing["nativePlaybackRequests"] == []
        assert _sound_filename(note.fields[0]) == generated
        assert wait_for_js(editor.web, WARNING) == {"hidden": True, "text": ""}
        verdict = analyze_audible_capture(
            capture, manifest_path=AUDIBLE_MANIFEST, source_file_name=AUDIBLE_SOURCE_NAME,
            contract=[{"kind": "segment", "source": AUDIBLE_SOURCE_NAME, "startMs": 0, "endMs": 600,
                       "startPositionToleranceMs": 70, "endPositionToleranceMs": 160}],
            options={"durationToleranceMs": 160, "maxLeadingSilenceMs": 3000},
            # Keep onset windows short so leading silence cannot obscure the first PCM frames.
            oracle_options={"analysisWindowMs": 20, "traceIntervalMs": 5, "minConfidence": 0.65},
        )
        assert verdict["pass"], verdict["failures"]
        original = decode_mono_f32(Path(ffmpeg_config.ffmpeg_path), source)
        (level,) = (s["meanRms"] for s in verdict["segments"] if s["kind"] == "content")
        assert db_ratio(window_rms(original, start_s=0, end_s=0.6), level) == pytest.approx(-15, abs=1.5)
    finally:
        _stop_real_audio_playback(editor)
        editor.set_note(None)
        parent.close()
