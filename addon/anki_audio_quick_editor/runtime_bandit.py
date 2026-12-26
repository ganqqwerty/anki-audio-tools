"""On-demand model for Dialogue and the ONNX library shared with Sherpa."""

from __future__ import annotations

import logging
from pathlib import Path

from .runtime_install_io import download_verified_file
from .runtime_lookup import managed_tool_path
from .runtime_manifest import RuntimeInstallError, RuntimePack, sha256_file
from .runtime_paths import user_files_dir
from .runtime_platform import current_platform_key

logger = logging.getLogger(__name__)
BANDIT_MODEL = RuntimePack(
    name="bandit_v2_speech.onnx",
    url="https://huggingface.co/rostrumstudios/bandit-v2/resolve/"
        "45ebc82c605dd67b730a357ff0917cf1add6e2a6/bandit_v2_speech.onnx",
    size=80_780_627,
    sha256="33a0c717281c33d582a6d958da12c7e50aa2a91281f0e8e525784b236bf509fb",
)


def _model_path(addon_dir: Path) -> Path:
    return user_files_dir(addon_dir) / "models" / BANDIT_MODEL.name


def bandit_model_ready(addon_dir: Path) -> bool:
    """Check the model offline for the developer runtime preflight."""
    path = _model_path(addon_dir)
    return path.is_file() and path.stat().st_size == BANDIT_MODEL.size and sha256_file(path) == BANDIT_MODEL.sha256


def ensure_bandit_model(addon_dir: Path) -> Path:
    """Fetch the immutable multilingual speech graph only when needed."""
    path = _model_path(addon_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Checking Dialogue model at %s", path)
    download_verified_file(BANDIT_MODEL, path, _log_progress, lambda: None)
    return path


def _log_progress(_percent: int, _step: str, detail: str) -> None:
    logger.debug("Dialogue model: %s", detail)


def find_onnx_library(addon_dir: Path) -> Path:
    """Use the CPU runtime supplied with the managed or development Sherpa tools."""
    target = current_platform_key()
    if target is None:
        raise RuntimeInstallError("Dialogue requires a supported macOS or Windows runtime.")
    filename = "onnxruntime.dll" if target.startswith("windows") else "libonnxruntime.1.24.4.dylib"
    sherpa = managed_tool_path(addon_dir, "sherpa-spleeter")
    if sherpa and sherpa.with_name(filename).is_file():
        return sherpa.with_name(filename)
    bundled = addon_dir / "bin" / target / filename
    if bundled.is_file():
        return bundled
    raise RuntimeInstallError("ONNX Runtime is missing. Repair the managed runtime in Settings.")
