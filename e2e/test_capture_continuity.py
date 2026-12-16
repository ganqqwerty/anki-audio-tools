"""Check the capture adapter itself with controlled worklet messages."""

import pytest

from e2e.audible_audio_capture import (
    AUDIBLE_FIXTURE_DIR,
    AUDIBLE_SOURCE_NAME,
    enable_audible_worklet,
    install_audible_capture,
)
from e2e.helpers import wait_for_js
from e2e.test_editor_real_media_repeat_workflow import _open_real_media_editor

pytestmark = pytest.mark.shared_desktop


def test_worklet_distinguishes_silence_missing_input_and_frame_loss(anki_mw, ffmpeg_config):
    enable_audible_worklet(anki_mw)
    _, _, _, editor, parent, _ = _open_real_media_editor(
        anki_mw, ffmpeg_config, AUDIBLE_FIXTURE_DIR / AUDIBLE_SOURCE_NAME,
    )
    try:
        install_audible_capture(editor)
        result = wait_for_js(editor.web, """(() => {
          const probe = window.__aqeAudibleCapture;
          let sequence = probe.nextSequence;
          const send = (frame, channels, signal = 0) =>
            probe.node.port.onmessage({data:{frame, channels, sequence:sequence++, mono:new Float32Array(128).fill(signal)}});
          const base = probe.nextFrame ?? 0;
          send(base, 1);
          send(base + 128, 1);
          const silence = probe.status();
          send(base + 128, 1);
          send(base + 384, 1);
          const repeated = probe.status();
          send(base + 640, 1);
          const lost = probe.status();
          send(base + 768, 0);
          const missing = probe.status();
          send(base + 768, 1, 0.2);
          const noisy = probe.status();
          sequence++;
          send(base + 896, 1);
          const skipped = probe.status();
          probe.finish();
          return {silence, repeated, lost, missing, noisy, skipped};
        })()""")
        assert result["silence"]["droppedFrames"] == 0
        assert result["silence"]["missingInputFrames"] == 0
        assert result["repeated"]["droppedFrames"] == 0
        assert result["repeated"]["repeatedStamps"]
        assert not result["repeated"]["pendingStamp"]
        assert result["lost"]["droppedFrames"] == 128
        assert result["lost"]["missingInputFrames"] == 0
        assert result["missing"]["missingInputFrames"] == 128
        assert result["noisy"]["droppedFrames"] == 256
        assert result["skipped"]["sequenceErrors"] == 1
    finally:
        editor.set_note(None)
        parent.close()
