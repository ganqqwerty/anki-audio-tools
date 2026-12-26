"""Run Bandit on local speech and silence through the real Anki add-on."""
from __future__ import annotations

import math
import wave
from array import array
from pathlib import Path

from tests.media_oracles import decode_mono_f32

from e2e.editor_note_helpers import (
    ADDON_NUMERIC_ID,
    _basic_audio_note,
    _button_selector,
    _configure_ffmpeg,
    _open_editor,
    _sound_filename,
    _wait_for_generated_mp3,
    _wait_for_status_flow,
)
from e2e.helpers import click_selector, wait_for_condition
from e2e.test_browser_batch_operations_workflow import (
    _completed_batch,
    _generated_front_path,
    _runtime_tools,
)


def _write_wav(path, pcm):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        out.writeframes(pcm)


def _speech_mix(ffmpeg, path):
    clip = Path(__file__).parent / "fixtures" / "audio" / "forvo_Vertrag.ogg"
    speech = decode_mono_f32(ffmpeg, clip)
    background = (0.06 * math.sin(i * 2 * math.pi * 440 / 48000) for i in range(len(speech)))
    pcm = array("h", (round(24000 * (s + b)) for s, b in zip(speech, background, strict=True)))
    _write_wav(path, pcm.tobytes())
    return speech


def _assert_speech_recovered(ffmpeg, path, speech):
    result = decode_mono_f32(ffmpeg, path)
    assert len(result) == len(speech)
    # Compare to the known clean recording. Silence and leaving the mix
    # untouched both fail this normalized correlation check.
    similarity = math.sumprod(result, speech) / math.sqrt(math.sumprod(result, result) * math.sumprod(speech, speech))
    assert similarity > 0.94


def test_editor_dialogue_removes_tone_preserves_speech_and_supports_history(anki_mw, ffmpeg_config):
    ffmpeg, _ = _runtime_tools(ffmpeg_config)
    media = Path(anki_mw.col.media.dir())
    source = media / "dialogue_editor.wav"
    speech = _speech_mix(ffmpeg, source)
    original = source.read_bytes()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config, denoise_algorithm="voice_only")
    editor, parent = _open_editor(anki_mw, note)
    try:
        for action in ("menu", "preset-dialogue", "run"):
            click_selector(editor.web, f'[data-testid="aqe-split-0-denoise-standard-{action}"]', timeout=10)
        generated = _wait_for_generated_mp3(note, media, source.name)
        _assert_speech_recovered(ffmpeg, media / generated, speech)
        assert source.read_bytes() == original
        assert anki_mw.addonManager.getConfig(ADDON_NUMERIC_ID)["denoise_algorithm"] == "voice_only"
        click_selector(editor.web, _button_selector("aqe:undo"), timeout=10)
        wait_for_condition(lambda: _sound_filename(note.fields[0]) == source.name, timeout=10)
        click_selector(editor.web, _button_selector("aqe:redo"), timeout=10)
        wait_for_condition(lambda: _sound_filename(note.fields[0]) == generated, timeout=10)
    finally:
        editor.set_note(None)
        parent.close()


def test_editor_dialogue_warns_and_leaves_silence_unchanged(anki_mw, ffmpeg_config):
    media = Path(anki_mw.col.media.dir())
    source = media / "dialogue_silence.wav"
    _write_wav(source, bytes(48000))
    note = _basic_audio_note(anki_mw, source.name)
    original = note.fields[0]
    _configure_ffmpeg(anki_mw, ffmpeg_config, denoise_algorithm="dialogue")
    editor, parent = _open_editor(anki_mw, note)
    try:
        click_selector(editor.web, _button_selector("aqe:denoise-standard"), timeout=10)
        _wait_for_status_flow(
            editor,
            lambda status: status["kind"] == "warning" and "too little speech" in status["text"],
            timeout=30,
        )
        assert note.fields[0] == original
        assert not list(media.glob("dialogue_silence__aqe_*"))
    finally:
        editor.set_note(None)
        parent.close()


def test_browser_batch_dialogue_preserves_source_and_recovers_speech(anki_mw, ffmpeg_config):
    ffmpeg, _ = _runtime_tools(ffmpeg_config)
    source = Path(anki_mw.col.media.dir()) / "dialogue_batch.wav"
    speech = _speech_mix(ffmpeg, source)
    original = source.read_bytes()
    note = _basic_audio_note(anki_mw, source.name)
    _configure_ffmpeg(anki_mw, ffmpeg_config)
    with _completed_batch(
        anki_mw, note, "denoise",
        lambda dialog: click_selector(dialog._webview, '[data-testid="batch-denoise-algorithm-dialogue"]'),
    ):
        output = _generated_front_path(anki_mw, note, source.name)
        _assert_speech_recovered(ffmpeg, output, speech)
        assert source.read_bytes() == original
