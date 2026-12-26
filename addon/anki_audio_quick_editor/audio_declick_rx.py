"""Isolated host for the user's iZotope RX Mouth De-click plug-in.

Run this as a script with packaged wheels on PYTHONPATH. A plug-in can
crash or block in native code, so keep it out of Anki's Qt process.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray


def choose_plugin(paths: Iterable[str]) -> str | None:
    """Prefer the latest RX version, then VST3 over the Audio Unit."""
    candidates = []
    for path in paths:
        match = re.fullmatch(
            r"(?:iZ(?:otope)?)?RX(\d+)MouthDe-click(?:AUHook\.component|\.vst3)",
            Path(path).name.replace(" ", ""), re.IGNORECASE,
        )
        if match:
            candidates.append((int(match[1]), path.lower().endswith(".vst3"), path))
    return max(candidates)[2] if candidates else None


def apply_rx(
    plugin: Any, dry: NDArray[np.float32], rate: int, sensitivity: int, strength: int,
) -> NDArray[np.float32]:
    """Render through RX with host delay compensation and a dry/wet mix."""
    import numpy as np

    if not {"sensitivity", "output_clicks_only", "global_bypass"}.issubset(plugin.parameters):
        raise ValueError("Incompatible RX Mouth De-click controls.")
    plugin.output_clicks_only = False
    plugin.global_bypass = False
    plugin.sensitivity = sensitivity / 10
    # RX 11 AU updates its reported latency only after the first render at
    # a new sample rate. Prime it with silence before compensating the delay.
    pad = rate // 8
    plugin(np.zeros((len(dry), pad), dtype=np.float32), rate)
    samples = np.pad(dry, ((0, 0), (pad, pad)))
    result = plugin(samples, rate)
    if result.shape != samples.shape or not np.isfinite(result).all():
        raise ValueError("RX returned invalid audio.")
    wet = result[:, pad:pad + dry.shape[1]]
    if not wet.any() and dry.any():
        raise ValueError("RX returned silent audio.")
    return np.asarray(dry + (wet - dry) * (strength / 100), dtype=np.float32)


def _main(source: str, target: str, rate: str, channels: str, sensitivity: str, strength: str) -> int:
    import numpy as np

    host = import_module("pedalboard")
    paths = list(host.VST3Plugin.installed_plugins)
    if sys.platform == "darwin":
        paths.extend(host.AudioUnitPlugin.installed_plugins)
    path = choose_plugin(paths)
    if path is None:
        return 2
    plugin = host.load_plugin(path)
    print(f"Using {plugin.name} ({Path(path).suffix})", flush=True)
    dry = np.fromfile(source, dtype="<f4").reshape(-1, int(channels)).T
    output = apply_rx(plugin, dry, int(rate), int(sensitivity), int(strength))
    output.T.astype("<f4", copy=False).tofile(target)
    return 0


if __name__ == "__main__":
    sys.exit(_main(*sys.argv[1:]))
