"""Audio lifetime and edits across real Browse row changes."""

import wave
from pathlib import Path
from uuid import uuid4

import pytest
from PyQt6.QtTest import QTest
from tests.media_oracles import db_ratio, decode_mono_f32, rms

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
from e2e.browser_inline_helpers import (
    browse,
    click_card,
    make_note,
    make_pair,
    select_audio,
    wait_audio,
)
from e2e.conftest import runtime_addon_import_path
from e2e.editor_note_helpers import _sound_filename
from e2e.editor_region_loop_helpers import _set_repeat
from e2e.helpers import wait_for_condition, wait_for_js_condition
from e2e.race_helpers import DelayedRenderer, generated_aqe_files
from e2e.test_editor_convert_workflow import _wait_for_generated_audio
from e2e.test_editor_real_media_repeat_workflow import (
    _install_real_audio_probe,
    _real_audio_probe_js,
    _wait_for_real_audio_ready,
)

pytestmark = [pytest.mark.shared_desktop, pytest.mark.trusted_input]


@pytest.mark.parametrize("during_gap", [False, True], ids=["playing", "gap"])
def test_audible_card_switch_cancels_infinite_repeat(anki_mw, ffmpeg_config, during_gap):
    enable_audible_worklet(anki_mw)
    _, other = make_pair(anki_mw, ffmpeg_config, repeat_pause_seconds=0.5)
    path = Path(anki_mw.col.media.dir()) / f"{uuid4().hex}.wav"
    with wave.open(str(AUDIBLE_FIXTURE_DIR / AUDIBLE_SOURCE_NAME)) as src, wave.open(str(path), "wb") as out:
        out.setparams(src.getparams())
        out.writeframes(src.readframes(round(src.getframerate() * 0.65)))
    first = make_note(anki_mw, path.name)
    with browse(anki_mw, first, other) as browser:
        select_audio(browser, first, 650)
        editor = browser.editor
        _wait_for_real_audio_ready(editor)
        _set_repeat(editor, True)
        _install_real_audio_probe(editor)
        wait_for_js_condition(editor.web, """!!(window.oldClock =
            document.querySelector('[data-testid="aqe-audio-clock-0"]'))""")
        install_audible_capture(editor, max_duration_ms=8500, retain_old_sources=True)
        click_command(editor, "aqe:play")
        switch = wait_for_js_condition(
            editor.web, _real_audio_probe_js(),
            lambda s: s and s["playCalls"] == 2 and s["paused"] == during_gap
            and (during_gap or 230 <= s["currentTimeMs"] <= 340), timeout=5,
        )
        select_audio(browser, other, 1650)
        QTest.qWait(2100)
        capture = finish_audible_capture(editor)
        assert capture["totalFrames"] < capture["maxFrames"]
        segment = {"kind": "segment", "source": AUDIBLE_SOURCE_NAME,
                   "startMs": 0, "endMs": 650, "startPositionToleranceMs": 70,
                   "endPositionToleranceMs": 90}
        # Allow time for Qt to save the old note and stop its player.
        # Even at the latest click, a full second pass must fail the playing case.
        last = segment if during_gap else {
            **segment, "endMs": switch["currentTimeMs"], "endPositionToleranceMs": 180,
            "minDurationMs": switch["currentTimeMs"] - 90, "maxDurationMs": switch["currentTimeMs"] + 180,
        }
        verdict = analyze_audible_capture(
            capture, contract=[segment, {"kind": "silence", "minMs": 400, "maxMs": 650},
                               last, {"kind": "silence", "minMs": 1800, "maxMs": 6500}],
            manifest_path=AUDIBLE_MANIFEST, source_file_name=AUDIBLE_SOURCE_NAME,
            options={"durationToleranceMs": 90, "maxTransitionMs": 40, "maxLeadingSilenceMs": 350},
        )
        assert verdict["pass"], verdict["failures"]
        wait_for_js_condition(editor.web, """window.oldClock.paused &&
           window.__aqeRealAudioProbe.playCalls === 2 &&
           document.querySelector('[data-testid="aqe-audio-clock-0"]').paused""")


def test_completed_volume_edit_survives_immediate_switch(anki_mw, ffmpeg_config):
    first, second = make_pair(anki_mw, ffmpeg_config, volume_step_db=6, output_format="wav")
    root = Path(anki_mw.col.media.dir())
    source = _sound_filename(first["Front"])
    original = (root / source).read_bytes()
    with browse(anki_mw, first, second) as browser:
        select_audio(browser, first, 750)
        click_command(browser.editor, "aqe:volume-down")
        name = _wait_for_generated_audio(browser.editor.note, root, source, suffix=".wav")
        click_card(browser, second.card_ids()[0])
        wait_audio(browser, second, 1650)
        saved = anki_mw.col.get_note(first.id)
        assert _sound_filename(saved["Front"]) == name
        select_audio(browser, saved, 750)
        assert (root / source).read_bytes() == original
        before, after = (rms(decode_mono_f32(Path(ffmpeg_config.ffmpeg_path), root / f)) for f in (source, name))
        assert db_ratio(before, after) == pytest.approx(-6, abs=0.3)
    assert anki_mw.col.get_note(second.id)["Front"] == second["Front"]


def test_switch_during_render_discards_stale_edit(anki_mw, ffmpeg_config, monkeypatch):
    first, second = make_pair(anki_mw, ffmpeg_config)
    root = Path(anki_mw.col.media.dir())
    before = set(generated_aqe_files(root))
    delayed = DelayedRenderer()
    monkeypatch.setattr(runtime_addon_import_path(".editor_dependencies", "render_audio"), delayed.render_audio)
    with browse(anki_mw, first, second) as browser:
        select_audio(browser, first, 750)
        try:
            click_command(browser.editor, "aqe:volume-down")
            delayed.wait_started()
            select_audio(browser, second, 1650)
        finally:
            delayed.allow_completion()
        delayed.wait_completed()
        wait_for_condition(lambda: not delayed.calls[0]["output_path"].parent.exists())
        wait_audio(browser, second, 1650)
        select_audio(browser, first, 750)
    for note in (first, second):
        assert anki_mw.col.get_note(note.id)["Front"] == note["Front"]
    assert set(generated_aqe_files(root)) == before
