"""Build the pinned, portable LocalVQE CPU CLI for the current release target."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "scripts/dereverb_cli/localvqe/src"
DESTINATION = ROOT / "addon/anki_audio_quick_editor/vendor/dereverb"


def build(target: str, compiler: str) -> Path:
    """Build without optional BLAS or thread-library runtime dependencies."""
    windows = target == "windows-x86_64"
    output = DESTINATION / target / ("localvqe.exe" if windows else "localvqe")
    output.parent.mkdir(parents=True, exist_ok=True)
    sources = ["lv_tensor", "gguf", "wav", "npy", "model", "graph", "api", "cli"]
    command = [compiler, "-O3", "-std=c11", "-DLV_SINGLE_THREAD", "-I", str(SOURCE)]
    if windows:
        command += ["-static", "-static-libgcc"]
    else:
        minimum = "11.0" if target == "macos-arm64" else "10.13"
        command += [f"-mmacosx-version-min={minimum}"]
    command += [str(SOURCE / f"{name}.c") for name in sources]
    command += ["-lm", "-o", str(output)]
    environment = dict(os.environ)
    if windows:
        environment["PATH"] = str(Path(compiler).parent) + os.pathsep + environment.get("PATH", "")
    subprocess.run(command, check=True, env=environment)
    output.chmod(0o755)
    subprocess.run([str(output), "--help"], check=True)
    return output


def main() -> None:
    """Build only the host's architecture; CI supplies the other native hosts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", default=shutil.which("cc") or "gcc")
    args = parser.parse_args()
    if platform.system() == "Windows":
        target = "windows-x86_64"
    elif platform.system() == "Darwin":
        target = "macos-arm64" if platform.machine() == "arm64" else "macos-x86_64"
    else:
        raise SystemExit("Build on a supported native macOS or Windows host")
    print(build(target, args.compiler))


if __name__ == "__main__":
    main()
