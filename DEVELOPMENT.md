# Development Setup & Dependencies

## The Two-Python Setup

This repo uses two Python environments:

| Environment | Purpose |
|-------------|---------|
| System `python3` | Runs `scripts/dev.py` |
| Anki bundled Python | Runs pytest, ruff, mypy, import-linter, and other tooling |

Always go through `python3 scripts/dev.py ...`. The task runner discovers Anki's Python automatically and can be overridden with `ANKI_PYTHON` in `.env`.

## First-Time Setup

```bash
python3 scripts/dev.py setup
python3 scripts/dev.py runtime-install
python3 scripts/dev.py test-e2e
```

`setup`:

- installs Python dev dependencies into Anki's Python
- creates the add-on symlink in `addons21/1000000002`
- runs `npm ci` in `settings_ui/` when `package-lock.json` is present, otherwise `npm install`
- on Windows, discovers npm from `PATH` first and then from the installed Node.js directory if `npm.cmd` is not already exported on `PATH`
- fails loudly when neither npm nor an existing `settings_ui/node_modules` tree is available, instead of silently leaving frontend commands unusable

`runtime-install` downloads, verifies, extracts, and repairs the current
platform's managed native runtime through the same core installer used by the
in-app runtime dialog. It stages the ignored thin runtime manifest from
`runtime_release.lock.json`, then installs into `user_files/runtime/`.

The developer command also provisions the optional Dialogue model for offline E2E runs. The add-on itself fetches it on the first Dialogue job. The pinned revision, size and SHA-256 live in `runtime_bandit.py`. The cache is `user_files/models/bandit_v2_speech.onnx`. A failed or corrupt download cannot become the active model. Keep the [model attribution](addon/anki_audio_quick_editor/bin/THIRD_PARTY_NOTICES.md) in the thin release.

Dialogue reuses the NumPy wheel and the managed Sherpa ONNX Runtime library. It needs no Python ONNX wheel. When updating Sherpa, verify the library filenames and v24 C API slots against the [ONNX Runtime header](https://github.com/microsoft/onnxruntime/blob/v1.24.4/include/onnxruntime/core/session/onnxruntime_c_api.h) and exercise real inference on all three release targets.

`test-e2e` fails fast when the managed runtime or vendored Python wheels are
missing or corrupt. It does not silently skip dependency-backed tests and does
not auto-download runtime assets; run `runtime-install` first.

## Zsh Completion

The development runner supports `argcomplete` for zsh/oh-my-zsh command completion.
Install the Python package for the system `python3` that launches `scripts/dev.py`,
then register the executable command in `~/.zshrc` after `compinit` is loaded:

```zsh
python3 -m pip install --user argcomplete
eval "$($(python3 -m site --user-base)/bin/register-python-argcomplete --shell zsh scripts/dev.py)"
```

The registration is tied to the exact command name. Run the task runner as
`scripts/dev.py <command>` from the repository root to use this completion.

## E2E Add-on Config Isolation

The local development install is a symlink from Anki's `addons21/1000000002` to `addon/anki_audio_quick_editor/`. Anki stores per-add-on user config in `meta.json` inside the add-on folder, and `meta.json` is intentionally git-ignored.

The real Anki development add-on follows the symlink target. If you are working from a feature worktree, run:

```bash
python3 scripts/dev.py link-addon
```

This repoints `~/Library/Application Support/Anki2/addons21/1000000002` at the current worktree's `addon/anki_audio_quick_editor/` and refuses to overwrite a real directory. Repoint it again when you switch worktrees so manual testing does not accidentally exercise old code. `python3 scripts/dev.py info` and frontend builds warn when the live Anki symlink target differs from the current worktree.

For manual testing against the real Anki profile, use:

```bash
python3 scripts/dev.py run-anki
```

This builds the committed webview bundles, repoints the development add-on symlink to the current worktree, and launches the installed Anki app. If Anki is already running, quit and rerun the command so add-ons reload from the new symlink target.

## Runtime Package Name

Anki imports add-ons by installed folder name. In local development and AnkiWeb installs, that name is numeric, such as `1000000002`, even though this source tree keeps the friendly package path `addon/anki_audio_quick_editor/`.

Runtime code that lazily imports sibling modules must use package-relative imports such as `import_module(".audio_processor", package=__package__)`. Do not add production `sys.path` hacks or a canonical `sys.modules["anki_audio_quick_editor"]` alias; those can create duplicate module state under real Anki. Unit tests may keep importing `anki_audio_quick_editor` directly because they exercise the source package. E2E tests should import runtime add-on modules through `e2e.conftest.import_runtime_addon_module(...)`.

E2E tests must copy the add-on into their temporary `ANKI_BASE` instead of symlinking back to the repo. Otherwise, test-only config writes can leak into the real development add-on. The most visible symptom is manual Anki clicks behaving differently from defaults because test settings were written into `addon/anki_audio_quick_editor/meta.json`.

If that happens, remove `addon/anki_audio_quick_editor/meta.json` or use the settings dialog to reset defaults. The E2E fixture should keep excluding `meta.json`, logs, caches, and artifact directories from the copied add-on tree, and should keep the temporary copy installed under `1000000002` so numeric-package runtime bugs are visible.

## Runtime Dependencies

Anki add-ons cannot rely on `pip install` at user runtime. Audio Quick Editor uses the Python/Qt runtime bundled with Anki and downloads a locked native runtime payload for supported release platforms. The managed runtime matrix is macOS arm64, macOS x86_64, and Windows x86_64.

Public release archives are thin. They include `bin/runtime_manifest.json`, but they do not embed `ffmpeg`, `ffprobe`, DeepFilterNet's `deep-filter`, `rnnoise-cli`, Sherpa's `sherpa-spleeter`, `silero-vad`, DPDFNet Lite, or shared Spleeter/Silero model files. They do embed compressed platform wheels under `vendor/wheels/` for Python runtime dependencies with native extensions. On first load, startup schedules a background managed-runtime install into `user_files/runtime/<runtime_manifest_id>/<platform>/`, extracts the current platform's vendored Python wheels into `user_files/python_vendor/<platform>/`, and records runtime state in `user_files/runtime_state.json`.

Runtime discovery checks the configured ffmpeg path where supported, the managed downloaded runtime, package `bin/` as a source-tree development fallback, and `PATH` as a compatibility fallback for `ffmpeg`, `ffprobe`, and `deep-filter`. The settings diagnostics report whether each tool came from config, the managed runtime, the development fallback, or `PATH`.

For local development, provision the current host's managed runtime with:

```bash
python3 scripts/dev.py runtime-install
```

The command reuses `runtime_manager.ensure_runtime(...)`, the same download and
verification core used by the Qt installer dialog. The dev command is headless:
it prints progress to the task runner and exits nonzero unless the final
runtime status is `ready`.

`release_assets.lock.json` remains the source of truth for the runtime matrix, source URLs, diagnostic arguments, and SHA-256 values. Keep runtime payloads available under the same staged source layout used by release scripts: non-FFmpeg runtime payloads under `addon/anki_audio_quick_editor/bin/<target>/` and `addon/anki_audio_quick_editor/bin/models/`, with cached `ffmpeg` and `ffprobe` under `.release-assets/bin/<target>/`. Runtime pack releases are built separately from add-on releases and recorded in `runtime_release.lock.json`. Thin add-on releases consume that metadata and write its immutable `runtime-vN` URLs into `bin/runtime_manifest.json`.

`addon/anki_audio_quick_editor/vendor/wheels.lock.json` is the source of truth for vendored Python runtime wheels. It pins exact filenames, download URLs, sizes, SHA-256 digests, and wheel platform tags. Recreate the wheel directory with `python3 scripts/dev.py vendor-wheels download --prune`, then verify it with `python3 scripts/dev.py vendor-wheels verify`. `scripts/release.py` runs the verifier before staging and validates the final archive against the same lock.

Release asset workflow:

```bash
python3 scripts/dev.py release-assets fetch-deepfilter --target all
python3 scripts/dev.py release-assets fetch-ffmpeg --target all
python3 scripts/dev.py release-assets fetch-sherpa-spleeter --target all
python3 scripts/dev.py release-assets fetch-spleeter-models
python3 scripts/dev.py release-assets fetch-silero-vad --target all
python3 scripts/dev.py release-assets fetch-silero-vad-model
python3 scripts/dev.py release-assets build-rnnoise --target macos-arm64
python3 scripts/dev.py release-assets build-rnnoise --target macos-x86_64
python3 scripts/dev.py release-assets build-rnnoise --target windows-x86_64
scripts/dpdfnet_cli/build_macos.sh macos-arm64
scripts/dpdfnet_cli/build_macos.sh macos-x86_64
pwsh -File scripts/dpdfnet_cli/build_windows.ps1 -Target windows-x86_64
python3 scripts/dev.py release-assets verify --target all
python3 scripts/dev.py release-assets verify --target current --diagnostics
python3 scripts/dev.py release-assets lock-checksums
```

DPDFNet Lite artifacts are prepared through the manual GitHub Actions workflows
`Build macOS DPDFNet` and `Build Windows DPDFNet`, or locally on a matching
native host. The scripts build the vendored TFLite CLI source in
`scripts/dpdfnet_cli/lite_src/`, bundle the locked `dpdfnet4.tflite` model,
smoke-test `enhance`, and upload platform artifacts. After downloading an
artifact, copy it into `addon/anki_audio_quick_editor/bin/<target>/dpdfnet` or
`addon/anki_audio_quick_editor/bin/windows-x86_64/dpdfnet.exe`, refresh the
lock with `python3 scripts/dev.py release-assets lock-checksums`, and keep
`dpdfnet` embedded-only in that target's release/runtime matrix.

On a Windows host, the equivalent local build command is:

```powershell
.\scripts\dpdfnet_cli\build_windows.ps1 -Target windows-x86_64
```

FFmpeg and FFprobe are fetched from locked third-party static release archives into `.release-assets/bin/<target>/`: Martin Riedl's macOS builds and Gyan Doshi's Windows essentials build. The lock records both the provider archive SHA-256 and the extracted executable SHA-256. RNNoise is still built locally from source; Windows RNNoise can be cross-built from macOS when `x86_64-w64-mingw32-gcc` is available. The default maintainer workflow for non-FFmpeg assets is regenerate externally, copy the verified artifact into `addon/anki_audio_quick_editor/bin/`, refresh checksums, and commit. A release is not approved until native acceptance has run on each supported platform.

`python3 scripts/dev.py release-assets verify` is intentionally file-focused:
it fails on missing or checksum-mismatched runtime payloads, but does not run
host-specific runtime probes unless you add `--diagnostics`. Use
`release-smoke`, native acceptance, or explicit `--diagnostics` runs when you
need executable behavior checks on the current host.

Sherpa Spleeter and Silero VAD are fetched from locked `sherpa-onnx` native archives. Packaging renames the upstream `sherpa-onnx-offline-source-separation` executable to `sherpa-spleeter` and `sherpa-onnx-vad` to `silero-vad`, stages the target-specific ONNX Runtime libraries beside them once per runtime pack path, and reads the committed shared Spleeter 2-stems fp16 model files plus `silero_vad.onnx` from `addon/anki_audio_quick_editor/bin/models/`.

## Release Workflow

Use this section as the canonical release checklist. Keep `runtime-vN` tags
immutable; if a runtime release was published, do not overwrite its assets.

Build and publish runtime packs only when native tools or model files change:

```bash
python3 scripts/dev.py release-assets verify --target all
python3 scripts/dev.py release-assets verify --target current --diagnostics
python3 scripts/dev.py release-runtime build --runtime-version 1.0 --target all
python3 scripts/dev.py release-runtime upload --metadata runtime_release.lock.json
python3 scripts/dev.py release-runtime verify --metadata runtime_release.lock.json
```

This builds runtime packs named `aqe-runtime-<runtime-version>-<target>.zip`,
records their whole-archive and inner-file SHA-256 values in
`runtime_release.lock.json`, uploads them to the immutable `runtime-vN` GitHub
Release tag, and verifies the uploaded archives by downloading and unpacking
them.

If remote runtime verification is too quiet for the dev runner timeout, use
`python3 scripts/dev.py --idle-timeout 900 release-runtime verify --metadata runtime_release.lock.json`
or run `python3 scripts/release_runtime_cli.py verify --metadata runtime_release.lock.json`
directly.

For a public thin add-on release:

1. Bump `pyproject.toml`, `addon/anki_audio_quick_editor/_version.py`,
   and `addon/anki_audio_quick_editor/manifest.json`.
2. Run `python3 scripts/dev.py vendor-wheels verify`,
   `python3 scripts/dev.py check`, `python3 scripts/dev.py test-e2e`, and
   `python3 scripts/release_runtime_cli.py verify --metadata runtime_release.lock.json`.
3. Commit the version bump.
4. Build the committed version:

```bash
python3 scripts/release.py --target all --verify-runtime-urls
python3 scripts/dev.py release-smoke dist/anki-audio-quick-editor-<version>.ankiaddon
```

5. Run native acceptance on each supported platform before publishing. In
   addition to managed runtime tools, verify the packaged Python wheels extract
   and import under Anki's bundled CPython 3.13:

```python
import parselmouth
import numpy
import pedalboard
print(pedalboard.__file__)
print(parselmouth.__file__)
print(numpy.__version__)
```

On Windows x86_64, `parselmouth.__file__` must point inside
`user_files/python_vendor/windows-x86_64/.../site-packages/`, NumPy must be the
bundled version, and editor Graph/Pitch Hum should use `praat-parselmouth`
without showing the ffmpeg/PCM fallback warning.

**RELEASE-RC4-1:** The `Release native validation` GitHub Actions workflow builds
one thin archive and tests that same archive on macOS arm64, macOS Intel, and
Windows x86_64. It checks add-on bootstrap, wheel extraction, a 220 Hz Praat
pitch analysis, each runtime tool's diagnostic command, WAV encoding and Bandit speech extraction.
It uploads the archive and JSON reports with its SHA-256. Run the same native
check locally with Anki's Python:

```bash
"$HOME/Library/Application Support/AnkiProgramFiles/.venv/bin/python" \
  scripts/release_native_acceptance.py \
  dist/anki-audio-quick-editor-<version>.ankiaddon dist/native-local.json
```

**RELEASE-RC4-2:** These native checks complement the real-Anki E2E suite. The
GitHub runners use CPython 3.13 and do not open Anki's editor, so they do not
replace the native Graph/Pitch Hum UI check above.

`scripts/release.py` verifies that all three add-on version sources match and
that the vendored Python wheels match `wheels.lock.json` before building the
archive. Archive validation also checks the packaged lock file and wheel bytes.

`--verify-runtime-urls` downloads each URL from `runtime_release.lock.json` and
verifies both the runtime pack SHA-256 and every inner file. It must run only
after the referenced `runtime-vN` GitHub Release assets exist. Platform-limited
`--target current` or single-target builds are for testing/private distribution,
not public AnkiWeb release.

Before publishing, inspect packaged `bin/runtime_manifest.json`: runtime pack
URLs must point at `runtime-vN`, not the add-on tag, and pack names must use the
runtime version. Publish the GitHub add-on release with only the
`.ankiaddon` asset; do not upload runtime zips to add-on releases. Upload the
same smoke-tested `.ankiaddon` to AnkiWeb and record its SHA-256.

Run `release-smoke` with Anki's Python 3.13 runtime when validating a built archive. The smoke script imports the packaged add-on, so system Python versions older than Anki's runtime can fail on supported runtime APIs such as `datetime.UTC`.

Use `--embed-runtime` for local/offline validation builds that intentionally include runtime payloads in the `.ankiaddon`. The legacy `--no-bundle-ffmpeg` option is only valid with `--embed-runtime`; public thin releases always put `ffmpeg` and `ffprobe` in the runtime packs.

Pause-shortening runs retain provenance under `<addon_dir>/aqe_artifacts/<run_id>/`, including the original working WAV, detector analysis input, optional denoised analysis WAV, raw detector metadata, detected and removed interval JSON, cut-only timeline JSON, filter script, final output copy, and `manifest.json`. The directory is intentionally unbounded for now, so clean it manually during local testing if it grows large.

RNNoise denoising uses ffmpeg to convert arbitrary source audio to raw 48 kHz mono signed 16-bit PCM, runs RNNoise over that raw stream, then uses ffmpeg to encode the result as MP3.

Mouth De-click uses the locked Pedalboard 0.9.26 wheel and the existing NumPy wheel to host a purchased RX plug-in. Anki runs the host in a separate Python process with the extracted vendor directory on its import path. The release includes the host and the built-in filter notices in `declick-LICENSE.txt`. Users supply RX. See [setup](README.md#connect-izotope-rx) and [test instructions](TESTING.md).

Prosody visualization and Pitch Hum use bundled `praat-parselmouth 0.4.7` wheels for Anki's CPython 3.13 runtime on macOS arm64, macOS x86_64, and Windows x86_64. The bundled transitive NumPy wheel is `numpy 2.4.6`. Update these wheels by changing `addon/anki_audio_quick_editor/vendor/wheels.lock.json`, running `python3 scripts/dev.py vendor-wheels download --prune`, and committing both the lock and wheel files. The graph analyzer still has a required ffmpeg/PCM fallback for unsupported platforms or failed Praat analysis; PitchTier and direct Pitch Hum require Parselmouth.

Local ffmpeg setup remains useful for development and e2e baselines:

- Installed with Homebrew: `ffmpeg 8.1.1`
- Binaries: `/opt/homebrew/bin/ffmpeg` and `/opt/homebrew/bin/ffprobe`

When adding another external executable dependency, keep normal e2e coverage on the real binary where it is available, and use fake or mock executables only for exceptional cases that are hard to force with the real tool: missing binary, permission errors, bad arguments, malformed output, nonzero exits, or timeout-style behavior. Document the expected binary name, discovery order, supported override config, and the exact fake-binary scenarios covered by tests.

## Dev Dependencies

Python dev dependencies live in two places and must stay in sync:

1. `scripts/dev_tasks/setup.py` -> `DEV_DEPS`
2. `pyproject.toml` -> `[dependency-groups].dev`

Qodana is an external CLI dependency, not a Python package. It is configured by
`qodana.yaml`, runs in native mode with `qodana-python-community`, and is part of
`python3 scripts/dev.py check` through `python3 scripts/dev.py qodana`.

## Frontend Dependencies

The settings dialog, inline editor UI, and Browser batch UI use Svelte 5 and Vite from `settings_ui/package.json`. Rebuild ignored generated bundles after editing `.svelte` or `.ts` files:

```bash
python3 scripts/dev.py build
```

`python3 scripts/dev.py test-svelte`, `python3 scripts/dev.py test-e2e`, and
`python3 scripts/dev.py test-e2e-parallel` also run the frontend bundle build
before their tests. Keep that dependency in `scripts/dev.py` so test callers do
not need to remember it.

`test-e2e` is the canonical serial Anki runtime gate. `test-e2e-parallel` is an
opt-in local feedback command that shards e2e files across isolated pytest
subprocesses, each with its own temporary Anki base. It defaults to up to three
workers and can be adjusted with `DEV_E2E_JOBS`, for example:

```bash
DEV_E2E_JOBS=2 python3 scripts/dev.py test-e2e-parallel
```

Both e2e commands preflight the managed runtime and vendored Python wheels
before rebuilding the frontend or collecting tests. Missing runtime tools,
models, archives, or wheels are command failures, not pytest skips.

Do not treat `settings_ui/src/` as the runtime artifact. During Anki and e2e runs, the add-on reads `addon/anki_audio_quick_editor/templates/settings/settings_bundle.{js,css}`, `addon/anki_audio_quick_editor/templates/editor/editor_bundle.{js,css}`, and `addon/anki_audio_quick_editor/templates/batch/batch_bundle.{js,css}`. Build output changes after `check`, `test-svelte`, or `test-e2e` are expected when source changed, but those generated files are ignored by git.

Settings and Browser batch WebView commands use the shared `bridge:{ command, payload }` JSON envelope. Add new settings or batch bridge commands through `settings_ui/src/lib/bridge.ts` or `settings_ui/src/batch/bridge.ts`, decode them with `webview_bridge.py`, and keep payload shapes contract-backed when they cross the Python/TypeScript boundary.

`quicktype` is pinned as a settings UI dev dependency and installed from `settings_ui/package-lock.json`. It is used only for development-time JSON contract generation and is not bundled into the Anki add-on runtime.

Frontend quality checks run through:

```bash
python3 scripts/dev.py test-svelte
```

That command requires `settings_ui/node_modules`, rebuilds the ignored generated bundles, then runs `npm run validate`, which chains `svelte-check`, ESLint, `tsc --noEmit`, and Vitest coverage thresholds.

When Node.js is present but `npm` is not exported on `PATH`, the dev runner still executes frontend package scripts through a repo-local fallback runner. Fresh dependency installs still require a real npm CLI, so `python3 scripts/dev.py setup` now reports that case explicitly on Windows instead of pretending setup completed successfully.

Generate and verify communication contracts with:

```bash
python3 scripts/dev.py contracts-generate
python3 scripts/dev.py contracts-check
```

`python3 scripts/dev.py check` generates contracts before checking them, and the frontend bundle build also generates contracts first. Generated contract files are ignored by git.

## Type And Exception Policy

- Python runtime modules are checked with `disallow_untyped_defs` and `disallow_incomplete_defs`; annotate new function parameters and returns instead of relying on unchecked signatures.
- Python `Any` should stay at dynamic Anki/Qt seams, generated contract helpers, or intentionally JSON-like payload edges. Prefer concrete dataclasses, protocols, or generated contract DTOs for owned data.
- Svelte and TypeScript source must not use explicit `any`. Use `unknown` at external/bridge boundaries, then narrow before use.
- Broad `except Exception` handlers are allowed only at documented boundaries: Anki/Qt callbacks, background worker edges, per-note batch isolation, diagnostics/external-tool probes, and best-effort reveal/refresh paths. Additions require the allowlist in `tests/test_architecture/test_rule21_broad_exception_allowlist.py` with a reason.

DR-RELEASE-1. Speech de-reverb binaries and the LocalVQE model ship inside the add-on even in a thin release. They use a separate immutable file lock under `vendor/dereverb/assets.lock.json`. Release builds verify all three platform payloads and their licenses. See [Speech de-reverb](docs/de-reverb.md#release-payload) for rebuilding and native validation.
