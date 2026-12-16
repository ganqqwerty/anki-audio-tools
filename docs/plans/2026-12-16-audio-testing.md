# Audio testing implementation plan

16 December 2026 · [Testing review](../reviews/2026-12-15-audio-testing.md) · [Architecture review](../reviews/2026-12-15-code-and-architecture.md)

## Acceptance criteria

The release tests must answer three questions independently on Apple Silicon, Intel Mac and Windows x64.

1. Which combinations of container and codec can Anki discover, analyze, play, modify and reopen? A successful FFmpeg exit alone cannot answer this.
2. Does the sound follow a real pointer gesture and stay correct across unlimited repeat, view changes, edits and cancellation? A moving cursor alone cannot answer this.
3. Do pitch changes occur where the graph draws them, and does the moving cursor reach those points when the WebView emits them? Separate pitch error, graph geometry, playback synchronization and physical device delay.

Use disposable profiles and synthetic media. Keep the existing fast state and layout suites. Add a small serial suite that uses trusted Qt events inside real Anki. Make every claimed audio result depend on captured samples and an independent reference. A missing tool, missing capture, unexpected skip or unsupported required codec must fail that release job. A documented unsupported codec must exercise the recovery path.

## Stage 1 — Prove the instruments work

- First reproduce the learner handoff failure. Save the failed segment sequence. Give the learner an independent interval far from the target selection. Check that the old target cannot return past the gap. Test ambiguous transitions and an actual extra burst separately. Do not relax global tolerances to fix one case.
- Test ordered, missing and discontinuous audio blocks. Add frame indices to the test worklet, retain capture backend, sample rate and the time origin, and report absent input separately from digital silence. Check that a known gap survives the capture. Keep transfer bounded. Use Node directly for the analyzer on Windows so a POSIX executable shim is unnecessary.
- Record a short synthetic PCM excerpt, timing, source identity, test seed and failure evidence on a failed comparison. Restrict saved media to test signals. Check for missing frames and stale source audio before trusting a success.
- Reproduce stale editor callbacks during teardown and the pause/resume clock error described in the review. Cover both with regression tests before patching. Inspect other failures as they occur and fix the cause at the layer that owns it.

## Stage 2 — File matrix

- Build each fixture from the checked-in ten-second time code or use an existing reference. Cover WAV PCM, MP3, FLAC, Ogg Vorbis under both extensions, Ogg Opus, WebM Opus, AAC-LC in ADTS and M4A. Keep the extension set in sync with the parser. Use libopus and libvorbis where available. Independently decode the beginning, middle and end before using any generated reference. Detect a valid container with a silent tail. Check actual codec, duration and channel count.
- Load a Unicode sound tag in the editor. Record graph duration, analyzer, browser readiness and failure reason. Click at four seconds and compare the first sustained content against the WAV time code. For AAC use the runner’s declared expectation. On an unsupported build require actual rejection and verify the existing conversion and undo workflow. Never silently accept either outcome.
- Use a trusted Volume Down click, force MP3, verify level change relative to each decoded input, unchanged source hash, stored note reference and decoded position after reopening. Exercise source preservation and explicit output policies separately. Test wrong extension, corrupt and missing media as distinct negative cases. Add high-rate and stereo controls. Keep lossless splice checks separate from lossy timing tolerances.
- Emit a machine-readable row for every case with platform, tool versions, container, codec, reference digest, measured position, gain and result. Keep editor, reviewer and native playback claims separate. For native Anki sound playback use a device loopback check as described below. WebView capture cannot certify the native speaker path.

## Stage 3 — Real input and unlimited repeat

- Verify that the intended element is visible and wins hit testing. Drive Qt press, several moves and release through the correct child widget. Verify trusted pointer events, held button and pointer identity. Derive target position from visible plot geometry. Use the known fixture duration as the time reference. Test stopped, playing, paused, reverse and rapid seeks, zoom and an out-of-bounds release. Record actual event times and decoded segments. Include a control that leaves audio at the wrong location.
- Start with the existing 70 ms seek tolerance. Measure the silent interval separately. Never call total drag time release latency. Require stable content after the jump, no return to the old region, and silence after stopping. Check WAV and compressed playback. Keep the synthetic drag tests for the larger command matrix.
- Run the real unlimited setting. Observe 12 passes with zero and nonzero gaps. Open and close a menu, change zoom and selection, and disable repeat while playing and during a gap. Trigger actions from observed pass number and phase. Require the test to prove it hit that phase. Check each decoded start, end and gap. Wait beyond two stale deadlines. Check post-edit gain as well as position and observe multiple new passes. Reuse existing speed, deletion, rapid edit, undo and learner workflows.
- Exercise generated action sequences against a simple independent state model. Include duplicate completion, stale timer, pause, cancellation, disabled repeat and replacement. Run a longer 100-pass case on a scheduled desktop. Keep memory bounded and report the first broken pass. Persist the seed and minimal event trace.
- When a real failure appears, save the smallest failing input. Replay with and without instrumentation to separate gesture problems from decoder or transport errors. Never turn a missed click into a codec failure.

## Stage 4 — Pitch and synchronization

- Generate a reference signal with known frequencies, unequal plateaus and unvoiced gaps. Use the synthesis schedule as ground truth. Check Praat and fallback frequency in cents and voicing away from transitions. Keep the language-specific speech cases. Compare static SVG landmarks to the time axis at full size and after a viewport change. Include a deliberately shifted path.
- Record visible cursor coordinates every animation frame in the WebView. Map the audio clock to the browser clock using output timestamps when available. Locate pitch transitions independently in captured PCM. Report signed error, median, worst error and drift. Include a negative control for both positive and negative 100 ms offsets. Do not silently use Python callback arrival time as an audio timestamp.
- Repeat under seek, repeat, zoom and redraw. Check a transformed timeline and undo. Keep source-time error separate from output latency. Report missing clock support explicitly. Calibrate thresholds from the analysis hop and display frame, then keep a fixed bound small enough to catch the injected offsets.

## Stage 5 — Platform and release gates

- Run focused cases with `python3 scripts/dev.py test-e2e` after each step, then `python3 scripts/dev.py check` and `python3 scripts/dev.py test-e2e-parallel`. Inspect failures, rerun a minimal reproduction and repeat the affected gates. Keep existing architecture Rule 36 and real capture requirements.
- Add an interactive desktop workflow for each runtime target in `runtime_release.lock.json`. Check the actual OS and process architecture, use Anki 25.09 with its own Qt, install the managed runtime and build the current bundles. Run the same corpus on each. Keep Windows fractional scaling, Mac Retina, locale, Qt versions and AAC capability visible in results. Record a missing runner as unverified. Use a trusted branch for self-hosted runs.
- Run the small suite before release and schedule longer sequences. Upload per-target results and bounded failure evidence even when a check fails. Compare the matrix with the previous release. Require review of any capability change.
- Physical calibration is a separate manual gate. On each target play the original and edited reference from the reviewer and native Anki Play button. Record synchronized screen and sound with a camera and microphone, or calibrated loopback plus screen timestamps. Check a known flash/chirp reference first. Measure at least five pitch transitions over wired output and repeat over Bluetooth. Subtract the reference recording offset, record device, refresh rate, median and worst lag. Document unsupported routes and retain the results with the release. Do not infer hardware accuracy from a CI worklet.

## Delivery record

Record automated results and open platform checks here after implementation.
