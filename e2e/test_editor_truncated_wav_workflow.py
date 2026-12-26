"""An incomplete WAV must not replace a note's audio with a partial render."""

import wave
from pathlib import Path

import pytest

from e2e.audio_gestures import click_command
from e2e.editor_note_helpers import _basic_audio_note, _configure_ffmpeg, _open_editor
from e2e.helpers import generate_tone, wait_for_js_condition


@pytest.mark.trusted_input
@pytest.mark.allow_error_log(
    r"^1000000002\.editor_processing: boundary failed: editor\.worker\.render operation=editor\.render ",
    r"^1000000002\.editor_frontend\.status: editor status displayed error: AQE-AUDIO-001:",
)
def test_volume_down_rejects_truncated_wav_without_replacing_audio(anki_mw, ffmpeg_config) -> None:
    media_dir = Path(anki_mw.col.media.dir())
    source = media_dir / "editor_truncated_volume.wav"
    generate_tone(ffmpeg_config, source, duration_s=1.0)
    damaged = source.read_bytes()[:-10_001]
    source.write_bytes(damaged)
    with wave.open(str(source), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getnframes() == wav.getframerate()
        assert len(wav.readframes(wav.getnframes())) == wav.getnframes() * wav.getsampwidth() - 10_001

    note = _basic_audio_note(anki_mw, source.name)
    original_field = note.fields[0]
    _configure_ffmpeg(anki_mw, ffmpeg_config)
    editor, parent = _open_editor(anki_mw, note)
    try:
        click_command(editor, "aqe:volume-down")
        wait_for_js_condition(
            editor.web,
            """
            (() => {
              const status = document.querySelector('[data-testid="aqe-status-0"]');
              return status?.getClientRects().length && getComputedStyle(status).visibility === "visible"
                && status.dataset.kind === "error" && status.textContent.includes("AQE-AUDIO-001:");
            })()
            """,
            timeout=10,
        )
        assert note.fields[0] == original_field
        assert source.read_bytes() == damaged
        assert not list(media_dir.glob(f"{source.stem}__aqe_*"))
    finally:
        editor.set_note(None)
        parent.close()
