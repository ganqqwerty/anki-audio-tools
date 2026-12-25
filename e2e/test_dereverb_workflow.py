"""Run every bundled speech de-reverb engine through real editor and Browser UI."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from tests.media_oracles import probe_audio

from e2e.browser_workflow_helpers import select_batch_value
from e2e.editor_note_helpers import (
    ADDON_NUMERIC_ID,
    _basic_audio_note,
    _button_selector,
    _configure_ffmpeg,
    _open_editor,
    _sound_filename,
    _wait_for_generated_mp3,
)
from e2e.helpers import (
    click_selector,
    generate_tone,
    run_js,
    wait_for_condition,
    wait_for_js_condition,
    wait_for_selector,
)
from e2e.test_browser_batch_operations_workflow import (
    _completed_batch,
    _generated_front_path,
    _runtime_tools,
)
from e2e.test_editor_processing_split_buttons_workflow import _split_menu_selector

ENGINES = ["nara_wpe", "cathar", "localvqe"]


def _choose_engine(web, test_id: str, engine: str) -> None:
    selector = f'[data-testid="{test_id}"]'
    wait_for_selector(web, selector, timeout=10)
    run_js(web, f"""(() => {{
      const select = document.querySelector({json.dumps(selector)});
      select.value = {json.dumps(engine)};
      select.dispatchEvent(new Event('change', {{ bubbles: true }}));
    }})()""")


@pytest.mark.parametrize("engine", ENGINES)
def test_editor_dereverb_preserves_source_and_supports_undo_redo(anki_mw, ffmpeg_config, engine):
    media_dir = Path(anki_mw.col.media.dir())
    source = media_dir / f"editor_dereverb_{engine}.wav"
    generate_tone(ffmpeg_config, source, duration_s=.8)
    before = hashlib.sha256(source.read_bytes()).digest()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config)
    editor, parent = _open_editor(anki_mw, note)
    try:
        click_selector(editor.web, _split_menu_selector("aqe:dereverb"), timeout=10)
        _choose_engine(editor.web, "aqe-split-0-dereverb-engine", engine)
        wait_for_js_condition(editor.web, """(() => {
          const menu = document.querySelector('[data-testid="aqe-split-0-dereverb-popover"]');
          if (!menu) return false;
          const rect = menu.getBoundingClientRect();
          return rect.height > 0 && rect.top >= 0 && rect.bottom <= innerHeight
            && rect.left >= 0 && rect.right <= innerWidth && menu.scrollWidth <= menu.clientWidth;
        })()""", timeout=10)
        click_selector(editor.web, '[data-testid="aqe-split-0-dereverb-run"]', timeout=10)
        generated = _wait_for_generated_mp3(note, media_dir, source.name)
        assert hashlib.sha256(source.read_bytes()).digest() == before
        assert (media_dir / generated).stat().st_size > 100
        assert anki_mw.addonManager.getConfig(ADDON_NUMERIC_ID)["dereverb_algorithm"] == "nara_wpe"
        click_selector(editor.web, _button_selector("aqe:undo"), timeout=10)
        wait_for_condition(lambda: _sound_filename(note.fields[0]) == source.name, timeout=10)
        click_selector(editor.web, _button_selector("aqe:redo"), timeout=10)
        wait_for_condition(lambda: _sound_filename(note.fields[0]) == generated, timeout=10)
        click_selector(editor.web, _split_menu_selector("aqe:dereverb"), timeout=10)
        click_selector(editor.web, '[data-testid="aqe-split-0-dereverb-save-default"]', timeout=10)
        wait_for_condition(lambda: anki_mw.addonManager.getConfig(ADDON_NUMERIC_ID)["dereverb_algorithm"] == engine, timeout=10)
    finally:
        editor.set_note(None)
        parent.close()


@pytest.mark.parametrize("engine", ENGINES)
def test_browser_batch_dereverb_produces_decodable_audio(anki_mw, ffmpeg_config, engine):
    media_dir = Path(anki_mw.col.media.dir())
    source = media_dir / f"batch_dereverb_{engine}.wav"
    generate_tone(ffmpeg_config, source, duration_s=.8)
    before = source.read_bytes()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config)
    _, ffprobe = _runtime_tools(ffmpeg_config)
    with _completed_batch(anki_mw, note, "dereverb", lambda dialog: select_batch_value(dialog, "batch-dereverb-engine", engine)):
        output = _generated_front_path(anki_mw, note, source.name)
        metadata = probe_audio(ffprobe, output)
        assert metadata.sample_rate > 0
        assert source.read_bytes() == before
