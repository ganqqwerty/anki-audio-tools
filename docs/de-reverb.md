# Speech de-reverb

DR-1. De-reverb reduces room reflections in speech. It runs locally in the editor, Browser batch jobs, processing presets, and trigger operations. The editor uses the same source replacement, Undo/Redo, graph refresh, and post-edit playback flow as other audio modifications. Quick settings stay local to the field until the user saves them as defaults.

| Engine | Processing bandwidth | Controls | Default |
|---|---|---|---|
| NARA-WPE | Original sample rate | Prediction taps, delay, iterations, mix | 10 taps, 3-frame delay, 3 iterations, 50% mix |
| Cathar | Original sample rate | Strength, mix | Strength 1, 50% mix |
| LocalVQE | 16 kHz internally | Mix | 50% mix |

DR-2. NARA-WPE is the default. The 50% mix keeps part of the original voice. Higher processing levels can change voice quality. LocalVQE restores the file's sample rate after processing, but its processed part has no frequencies above 8 kHz. The original part of the mix can retain these frequencies. Stereo channels run independently. The pipeline decodes working audio as PCM16, keeps the channel count and sample count, and encodes the result using the shared output policy. Clips shorter than 32 ms pass through unchanged.

DR-3. Config version 3 adds the De-reverb toolbar button once when upgrading older installations. Later starts preserve the user's choice to hide it. Settings use the flat keys `dereverb_algorithm`, `dereverb_mix`, `dereverb_taps`, `dereverb_delay`, `dereverb_iterations`, and `dereverb_cathar_strength`. Mix ranges from 0 to 1; taps from 2 to 30; delay and iterations from 1 to 10; Cathar strength from 0 to 5. Presets and batch requests accept these keys as operation parameters. The editor bridge sends them under `overrides.dereverb`. Missing overrides preserve saved values. The typed Python config groups them in `DereverbSettings`.

DR-4. `audio_dereverb.py` owns decode, processing, and encoding. `audio_dereverb_engines.py` invokes the native tools and handles LocalVQE resampling and its 256-sample streaming delay. `audio_dereverb_dsp.py` supplies the WPE STFT/overlap-add and dry/wet mixing. `audio_dereverb_pcm.py` reads and writes the working WAV files. The tool loader restores the macOS execute bit after Anki ZIP extraction. Native failures, incomplete output, and non-finite samples fail the operation before destination replacement. The pipeline never overwrites the source.

## Release payload

DR-5. The add-on archive includes Cathar and LocalVQE executables for macOS Apple Silicon, macOS Intel, and Windows x64, plus the LocalVQE model. NARA-WPE ships as pinned Python source and uses the already locked NumPy wheels for each platform. The de-reverb assets live under `vendor/dereverb/`; their hashes, sizes, and provenance live in `assets.lock.json`. Upstream licenses ship beside the assets. Existing FFmpeg and other managed tools continue to use `runtime_release.lock.json`.

DR-6. `scripts/release_dereverb.py` checks all platform files and model hashes before packaging, then checks the archive bytes and macOS executable permissions. The `Release native validation` workflow also runs all three engines from the extracted release archive on each supported host. The `De-reverb native engines` CI workflow tests the committed binaries on all three native hosts, using packaged NumPy wheels and verified FFmpeg. Its optional `rebuild_localvqe` input builds the pinned C source with no BLAS or separate thread-library dependency. When replacing those binaries, download the tested CI artifacts, update their lock hashes, and run the normal workflow again against the committed payload.

## Verification

DR-7. `scripts/verify_dereverb_native.py` checks real speech at full mix, stereo 44.1 kHz audio, non-aligned lengths, and very short 48 kHz clips. Unit tests cover invalid settings, local overrides, source preservation on failure, zero mix, truncated output, and release corruption. Frontend tests cover engine-specific controls, default promotion, and editor/batch parameter parity. `e2e/test_dereverb_workflow.py` exercises all engines in the editor and Browser, including Undo/Redo and saved defaults. The addressable-audio tests capture actual WebView PCM when de-reverb interrupts repeat playback; see [HTML audio observability](architecture/html-audio-observability.md).
