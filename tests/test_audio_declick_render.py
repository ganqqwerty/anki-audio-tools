"""Mouth De-click render safety and automatic RX discovery."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from anki_audio_quick_editor import audio_declick as render
from anki_audio_quick_editor import audio_declick_rx as rx
from anki_audio_quick_editor.audio_declick_settings import DeclickSettings
from anki_audio_quick_editor.audio_state import AudioProcessingConfig
from anki_audio_quick_editor.errors import AudioProcessingError

_RX_CONTROLS = {"sensitivity", "output_clicks_only", "global_bypass"}


def test_find_rx_matches_only_mouth_and_prefers_latest_vst3_on_ties():
    vst = "C:/Program Files/Common Files/VST3/iZotope/RX 11 Mouth De-click.vst3"
    au = "/Library/Audio/Plug-Ins/Components/iZRX11MouthDe-clickAUHook.component"
    old = "RX 9 Mouth De-click.vst3"
    assert rx.choose_plugin([old, au, vst]) == vst
    assert rx.choose_plugin([au, old]) == au
    assert rx.choose_plugin([old, "RX 12 Mouth De-click.vst3"]) == "RX 12 Mouth De-click.vst3"
    assert rx.choose_plugin(["RX 11 De-click.vst3", "MouthClick.component", "Other Mouth De-click.vst3"]) is None


def test_refuses_overwriting_original(tmp_path):
    path = tmp_path / "voice.wav"
    with pytest.raises(AudioProcessingError, match="separate"):
        render.render_declick_audio(path, AudioProcessingConfig(), path)


@pytest.mark.parametrize("code", [2, 1, -11, 0])
def test_rx_failure_never_falls_back_or_replaces_destination(tmp_path, monkeypatch, code):
    source, target = tmp_path / "voice.wav", tmp_path / "other.wav"
    source.write_bytes(b"original")
    target.write_bytes(b"keep")
    config = AudioProcessingConfig(declick=DeclickSettings(algorithm="izotope"))
    monkeypatch.setattr(render, "find_ffmpeg", lambda _: Path("ffmpeg"))
    monkeypatch.setattr(render, "probe_audio_metadata", lambda *_: SimpleNamespace(sample_rate=48000, channels=1))
    monkeypatch.setattr(render, "resolve_output_policy_from_metadata", lambda *a, **kw: SimpleNamespace(extension=".wav"))
    monkeypatch.setattr(render, "activate_vendor", lambda: tmp_path)
    commands = []

    def run(command, *_args, **_kwargs):
        commands.append(command)
        if command[0] == "ffmpeg":
            Path(command[-1]).write_bytes(bytes(256))
            return SimpleNamespace(returncode=0)
        return SimpleNamespace(returncode=code, stderr="plug-in stopped")

    monkeypatch.setattr(render, "run_external_command", run)
    # Even a successful process exit must supply the expected number of frames.
    with pytest.raises(AudioProcessingError, match="iZotope" if code else "incomplete audio"):
        render.render_declick_audio(source, config, target)
    assert len(commands) == 2
    assert source.read_bytes() == b"original"
    assert target.read_bytes() == b"keep"
    assert set(tmp_path.iterdir()) == {source, target}


@pytest.mark.parametrize("broken", [False, True])
def test_rx_reports_missing_or_broken_host(tmp_path, monkeypatch, broken):
    def activate():
        if broken:
            raise render.VendorActivationError("missing wheel")

    monkeypatch.setattr(render, "activate_vendor", activate)
    with pytest.raises(AudioProcessingError, match="iZotope"):
        render._run_rx(tmp_path / "in", tmp_path / "out", 48000, 1, DeclickSettings(algorithm="izotope"))


@pytest.mark.parametrize(("rate", "channels"), [(None, 1), (7999, 2), (192001, 1), (44100, 6)])
def test_unsupported_audio_fails_before_decoding(tmp_path, monkeypatch, rate, channels):
    monkeypatch.setattr(render, "find_ffmpeg", lambda _: Path("ffmpeg"))
    info = SimpleNamespace(sample_rate=rate, channels=channels)
    monkeypatch.setattr(render, "probe_audio_metadata", lambda *_: info)
    with pytest.raises(AudioProcessingError, match="mono or stereo"):
        render.render_declick_audio(tmp_path / "in.wav", AudioProcessingConfig())


@pytest.mark.parametrize("byte_count", [0, 4, 7])
def test_rejects_empty_or_partial_stereo_frames(tmp_path, byte_count):
    source = tmp_path / "input.f32le"
    source.write_bytes(bytes(byte_count))
    with pytest.raises(AudioProcessingError, match="complete audio frames"):
        render._filter(source, tmp_path / "out", 48000, 2, DeclickSettings())


def test_ffmpeg_failure_reports_the_decoder_error(monkeypatch):
    failure = SimpleNamespace(returncode=1, stderr="Bad input data", stdout="")
    monkeypatch.setattr(render, "run_external_command", lambda *a, **kw: failure)
    with pytest.raises(AudioProcessingError, match="Bad input data"):
        render._run_ffmpeg(("ffmpeg",), None)


def test_unreadable_decoded_audio_keeps_destination(tmp_path, monkeypatch):
    target = tmp_path / "out.wav"
    target.write_bytes(b"keep")
    monkeypatch.setattr(render, "find_ffmpeg", lambda _: Path("ffmpeg"))
    info = SimpleNamespace(sample_rate=48000, channels=1)
    monkeypatch.setattr(render, "probe_audio_metadata", lambda *_: info)
    monkeypatch.setattr(render, "resolve_output_policy_from_metadata", lambda *a, **kw: None)
    monkeypatch.setattr(render, "_run_ffmpeg", lambda *_: None)
    with pytest.raises(AudioProcessingError, match="Mouth De-click failed"):
        render.render_declick_audio(tmp_path / "voice.wav", AudioProcessingConfig(), target)
    assert target.read_bytes() == b"keep"


def test_rx_rejects_incompatible_controls_before_rendering():
    import numpy as np

    plugin = SimpleNamespace(parameters={"sensitivity"})
    with pytest.raises(ValueError, match="Incompatible RX"):
        rx.apply_rx(plugin, np.zeros((2, 200)), 48000, 50, 100)


def test_rx_primes_the_host_and_blends_after_latency_compensation():
    import numpy as np

    class Effect:
        parameters = _RX_CONTROLS
        primed = False

        def __call__(self, audio, rate):
            assert audio.shape[0] == 1
            assert rate == 48000
            if not self.primed:
                assert not audio.any()
                self.primed = True
            return audio / 2

    plugin = Effect()
    dry = np.full((1, 4000), 0.5, dtype=np.float32)
    wet = rx.apply_rx(plugin, dry, 48000, 72, 40)
    assert plugin.sensitivity == 7.2
    assert not plugin.output_clicks_only
    assert not plugin.global_bypass
    np.testing.assert_allclose(wet, dry * 0.8)


@pytest.mark.parametrize("damage", ["empty", "silent", "nan"])
def test_rx_rejects_bad_output(damage):
    import numpy as np

    class Broken:
        parameters = _RX_CONTROLS
        def __call__(self, audio, rate):
            if damage == "empty":
                return audio[:, :0]
            return audio * (np.nan if damage == "nan" else 0)

    with pytest.raises(ValueError, match="RX"):
        rx.apply_rx(Broken(), np.full((2, 4000), 0.25, dtype=np.float32), 48000, 50, 100)


@pytest.mark.parametrize("available", [True, False])
def test_worker_finds_only_rx_and_keeps_channels_in_order(tmp_path, monkeypatch, available):
    import numpy as np

    class FakePlugin:
        parameters = _RX_CONTROLS
        name = "RX 11 Mouth De-click"

        def __call__(self, audio, rate):
            return audio * .5

    paths = ["RX 11 De-click.vst3"]
    if available:
        paths.append("RX 11 Mouth De-click.vst3")

    def load(path):
        assert path == "RX 11 Mouth De-click.vst3"
        return FakePlugin()

    host = SimpleNamespace(
        VST3Plugin=SimpleNamespace(installed_plugins=paths),
        AudioUnitPlugin=SimpleNamespace(installed_plugins=[]),
        load_plugin=load,
    )
    monkeypatch.setattr(rx, "import_module", lambda _: host)
    monkeypatch.setattr(rx, "sys", SimpleNamespace(platform="win32" if available else "darwin"))
    source, output = tmp_path / "source", tmp_path / "target"
    samples = np.array([.5, -.4, .3, -.2], dtype="<f4")
    samples.tofile(source)
    result = rx._main(str(source), str(output), "44100", "2", "50", "100")
    if available:
        assert result == 0
        np.testing.assert_allclose(np.fromfile(output, dtype="<f4"), samples / 2)
    else:
        assert result == 2
        assert not output.exists()


@pytest.mark.allow_managed_runtime
def test_declick_rejects_short_read_before_replacing_output(tmp_path):
    fixture = Path(__file__).parent / "fixtures" / "audio" / "qubodup-wet-clicks.wav"
    source, target = tmp_path / "damaged.wav", tmp_path / "output.wav"
    source.write_bytes(fixture.read_bytes()[:-1001])
    target.write_bytes(b"previous output")
    with pytest.raises(AudioProcessingError):
        render.render_declick_audio(source, AudioProcessingConfig(), target)
    assert target.read_bytes() == b"previous output"


@pytest.mark.allow_managed_runtime
@pytest.mark.parametrize("format_name", ["wav", "flac"])
def test_real_render_uses_source_rate_and_requested_format(tmp_path, format_name):
    import wave
    from array import array

    source = tmp_path / "original.wav"
    with wave.open(str(source), "wb") as clip:
        clip.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
        clip.writeframes(array("h", [0] * 2205 + [16000] + [0] * 2205))
    original = source.read_bytes()
    config = AudioProcessingConfig(ffmpeg_path="", output_format=format_name)
    target = tmp_path / "output.wav" if format_name == "wav" else None
    commands = []
    result = render.render_declick_audio(source, config, target, commands.append)
    try:
        assert result.output_path.suffix == f".{format_name}"
        assert result.duration_ms == 100
        assert render.probe_audio_metadata(result.output_path, config).sample_rate == 44100
        assert len(commands) == 2
        assert commands[-1] == result.command
        assert not Path(commands[0][-1]).exists()
        assert source.read_bytes() == original
        if target is not None:
            with wave.open(str(target), "rb") as clip:
                assert clip.getnframes() == 4411
                assert max(array("h", clip.readframes(4411))) == 0
    finally:
        result.output_path.unlink()


def test_failed_probe_removes_partial_file_and_keeps_destination(tmp_path, monkeypatch):
    config = AudioProcessingConfig()
    source, target = tmp_path / "a.f32le", tmp_path / "b.wav"
    target.write_bytes(b"keep")
    policy = SimpleNamespace(codec_args=("-c:a", "pcm_s16le"))
    monkeypatch.setattr(render, "run_external_command", lambda *a, **kw: SimpleNamespace(returncode=0))

    def failed(*_args):
        raise AudioProcessingError("probe failed")

    monkeypatch.setattr(render, "probe_duration_ms", failed)
    with pytest.raises(AudioProcessingError, match="probe failed"):
        render._encode(source, (), policy, Path("ffmpeg"), config, target, None)
    assert target.read_bytes() == b"keep"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("bad_result", [[], [[float("nan")]]])
def test_bad_samples_never_reach_encoder(tmp_path, monkeypatch, bad_result):
    source = tmp_path / "input.f32le"
    source.write_bytes(bytes(4))
    monkeypatch.setattr(render, "process_declick", lambda *_: bad_result)
    with pytest.raises(AudioProcessingError, match="invalid audio"):
        render._filter(source, tmp_path / "out", 48000, 1, DeclickSettings())
