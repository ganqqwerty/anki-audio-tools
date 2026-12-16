"""Exercise output policy with the runtime and Python loaded by Anki."""

from dataclasses import replace
from pathlib import Path

import pytest
from tests.media_oracles import db_ratio, rms

from e2e.audio_corpus import CODECS, build_reference, digest, verify_media
from e2e.conftest import import_runtime_addon_module


@pytest.mark.parametrize(("ext", "policy"), [
    *((ext, "source") for ext in CODECS),
    *(("wav", target) for target in ("mp3", "wav", "flac", "m4a")),
    ("misnamed", "mp3"),
])
def test_edit_preserves_source_or_uses_explicit_codec(ffmpeg_config, tmp_path, ext, policy):
    ffmpeg = Path(ffmpeg_config.ffmpeg_path)
    actual = "wav" if ext == "misnamed" else ext
    source = build_reference(tmp_path, ffmpeg, actual)
    if ext == "misnamed":
        source = source.rename(source.with_suffix(".mp3"))
    original = digest(source)
    before = verify_media(source, ffmpeg, CODECS[actual])
    processor = import_runtime_addon_module(".audio_processor")
    state = import_runtime_addon_module(".audio_state").AudioEditState(source.name, volume_db=-6)
    result = processor.render_audio(source, state, replace(ffmpeg_config, output_format=policy))
    target = ext if policy == "source" else policy
    try:
        assert result.output_path.suffix == f".{target}"
        codec = "opus" if target == "oga" else CODECS[target]
        after = verify_media(result.output_path, ffmpeg, codec)
        assert abs(db_ratio(rms(before), rms(after)) + 6) < 1.2
        assert digest(source) == original
    finally:
        if result.output_path != source:
            result.output_path.unlink(missing_ok=True)


@pytest.mark.parametrize("broken", ["missing", "corrupt"])
def test_invalid_input_leaves_no_generated_audio(tmp_path, ffmpeg_config, broken):
    source = tmp_path / "input.wav"
    if broken == "corrupt":
        source.write_bytes(b"RIFF truncated audio")
    output = tmp_path / "output.mp3"
    processor = import_runtime_addon_module(".audio_processor")
    state = import_runtime_addon_module(".audio_state").AudioEditState(source.name, volume_db=-6)
    with pytest.raises(import_runtime_addon_module(".errors").AudioProcessingError):
        processor.render_audio(source, state, ffmpeg_config, output_path=output)
    assert not output.exists()
