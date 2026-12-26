"""Verify non-destructive click repair in real editor and Browser jobs."""

from __future__ import annotations

import math
import os
import wave
from array import array
from pathlib import Path

import pytest

from e2e.browser_workflow_helpers import select_batch_value
from e2e.conftest import import_runtime_addon_module
from e2e.editor_note_helpers import (
    ADDON_NUMERIC_ID,
    _basic_audio_note,
    _button_selector,
    _configure_ffmpeg,
    _open_editor,
    _processing_status_js,
    _sound_filename,
    _wait_for_generated_mp3,
)
from e2e.helpers import click_selector, wait_for_condition, wait_for_js_condition
from e2e.test_browser_batch_operations_workflow import (
    _completed_batch,
    _generated_front_path,
)
from e2e.test_dereverb_workflow import _choose_engine
from e2e.test_editor_processing_split_buttons_workflow import _split_menu_selector

# This optional plug-in requires a separate license. Exercise it on equipped hosts.
ENGINES = ["speech", "decrackle", "declicker"]
if os.environ.get("AQE_TEST_RX") == "1":
    ENGINES.append("izotope")


def _clicked_tone(path: Path, channels: int = 1) -> array:
    tone = array("h", (round(2200 * math.sin(math.tau * 173 * n / 48000)) for n in range(24017)))
    # A hard cut creates another click on both channels. Fade just the edges.
    for i in range(240):
        tone[i] = round(tone[i] * i / 240)
        tone[-1-i] = round(tone[-1-i] * i / 240)
    samples = tone[:]
    samples[12000] += 24000
    if channels == 2:
        samples = array("h", (s for frame in zip(samples, tone, strict=True) for s in frame))
    with wave.open(str(path), "wb") as target:
        target.setparams((channels, 2, 48000, 0, "NONE", "not compressed"))
        target.writeframes(samples.tobytes())
    return tone


def _check_repair(path: Path, tone: array, channels: int = 1) -> None:
    with wave.open(str(path), "rb") as stream:
        assert stream.getnchannels() == channels
        assert stream.getframerate() == 48000
        assert stream.getnframes() == len(tone)
        samples = array("h", stream.readframes(len(tone)))
    left = samples[::channels]
    assert abs(left[12000] - tone[12000]) < 12000
    # Bound error away from the click, including the last partial processing block.
    for start in (100, len(tone) - 1100):
        assert max(abs(left[i] - tone[i]) for i in range(start, start + 1000)) < 240
    if channels == 2:
        assert max(abs(x - y) for x, y in zip(samples[1::2], tone, strict=True)) < 240


@pytest.mark.parametrize("engine", ENGINES)
def test_editor_declick_repairs_tick_and_undo_restores_original(anki_mw, ffmpeg_config, engine):
    source = Path(anki_mw.col.media.dir()) / f"editor_declick_{engine}.wav"
    tone = _clicked_tone(source)
    before = source.read_bytes()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config)
    editor, parent = _open_editor(anki_mw, note)
    try:
        click_selector(editor.web, _split_menu_selector("aqe:declick"), timeout=10)
        _choose_engine(editor.web, "aqe-split-0-declick-engine", engine)
        wait_for_js_condition(editor.web, """(() => {
          const menu = document.querySelector('[data-testid="aqe-split-0-declick-popover"]');
          if (!menu) return false;
          const rect = menu.getBoundingClientRect();
          return rect.height > 0 && rect.top >= 0 && rect.bottom <= innerHeight
            && rect.left >= 0 && rect.right <= innerWidth && menu.scrollWidth <= menu.clientWidth;
        })()""", timeout=10)
        if engine == "speech":
            click_selector(editor.web, '[data-testid="aqe-split-0-declick-preset-strong"]', timeout=10)
        click_selector(editor.web, '[data-testid="aqe-split-0-declick-run"]', timeout=10)
        generated = _wait_for_generated_mp3(note, source.parent, source.name)
        _check_repair(source.parent / generated, tone)
        assert source.read_bytes() == before
        config = anki_mw.addonManager.getConfig(ADDON_NUMERIC_ID)
        assert config["declick_algorithm"] == "speech"
        assert config["declick_sensitivity"] == 50
        click_selector(editor.web, _button_selector("aqe:undo"), timeout=10)
        wait_for_condition(lambda: _sound_filename(note.fields[0]) == source.name, timeout=10)
        click_selector(editor.web, _button_selector("aqe:redo"), timeout=10)
        wait_for_condition(lambda: _sound_filename(note.fields[0]) == generated, timeout=10)
        click_selector(editor.web, _split_menu_selector("aqe:declick"), timeout=10)
        click_selector(editor.web, '[data-testid="aqe-split-0-declick-save-default"]', timeout=10)
        expected = 80 if engine == "speech" else 50
        wait_for_condition(
            lambda: anki_mw.addonManager.getConfig(ADDON_NUMERIC_ID)["declick_sensitivity"] == expected
            and anki_mw.addonManager.getConfig(ADDON_NUMERIC_ID)["declick_algorithm"] == engine,
            timeout=10,
        )
    finally:
        editor.set_note(None)
        parent.close()


def test_default_editor_declick_reduces_two_wet_clicks_in_real_speech(anki_mw, ffmpeg_config):
    fixture = Path(__file__).parents[1] / "tests/fixtures/audio/qubodup-wet-clicks.wav"
    source = Path(anki_mw.col.media.dir()) / fixture.name
    source.write_bytes(fixture.read_bytes())
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config)
    editor, parent = _open_editor(anki_mw, note)
    try:
        click_selector(editor.web, _button_selector("aqe:declick"), timeout=10)
        generated = _wait_for_generated_mp3(note, source.parent, source.name)
        with wave.open(str(source), "rb") as original, wave.open(str(source.parent / generated), "rb") as edited:
            assert original.getframerate() == edited.getframerate() == 48000
            before = array("h", original.readframes(original.getnframes()))
            after = array("h", edited.readframes(edited.getnframes()))
        assert source.read_bytes() == fixture.read_bytes()
        assert len(before) == len(after)
        assert after[12000:16000] == before[12000:16000]
        for time in (0.1795, 0.515):
            center = round(time * 48000)
            window = range(center - 120, center + 120)
            original_energy = sum((before[i] - before[i - 1]) ** 2 for i in window)
            edited_energy = sum((after[i] - after[i - 1]) ** 2 for i in window)
            assert 0 < edited_energy < 0.5 * original_energy
    finally:
        editor.set_note(None)
        parent.close()


@pytest.mark.parametrize("engine", ENGINES)
def test_browser_declick_preserves_stereo_and_timing(anki_mw, ffmpeg_config, engine):
    source = Path(anki_mw.col.media.dir()) / f"batch_declick_{engine}.wav"
    tone = _clicked_tone(source, channels=2)
    before = source.read_bytes()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config)
    with _completed_batch(anki_mw, note, "declick", lambda dialog: select_batch_value(dialog, "batch-declick-engine", engine)):
        _check_repair(_generated_front_path(anki_mw, note, source.name), tone, channels=2)
        assert source.read_bytes() == before


@pytest.mark.allow_error_log(
    r"^(?:1000000002\.editor_transform_failure_support: mouth de-click failed:|"
    r"1000000002\.editor_special_transform_worker: boundary failed: editor\.worker\.mouth de-click failed|"
    r"1000000002\.editor_frontend\.status: editor status displayed error: AQE-AUDIO-001:)"
)
def test_unavailable_rx_keeps_note_and_media(anki_mw, ffmpeg_config, monkeypatch):
    source = Path(anki_mw.col.media.dir()) / "declick_rx_failure.wav"
    _clicked_tone(source)
    before = source.read_bytes()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config, declick_algorithm="izotope")
    renderer = import_runtime_addon_module(".audio_declick")
    monkeypatch.setattr(renderer, "activate_vendor", lambda: None)
    editor, parent = _open_editor(anki_mw, note)
    try:
        click_selector(editor.web, _button_selector("aqe:declick"), timeout=10)
        wait_for_js_condition(
            editor.web, _processing_status_js(),
            lambda state: state and state["kind"] == "error" and "iZotope" in state["text"],
            timeout=10,
        )
        assert _sound_filename(note.fields[0]) == source.name
        assert source.read_bytes() == before
        assert not list(source.parent.glob("declick_rx_failure__aqe_*"))
    finally:
        editor.set_note(None)
        parent.close()
