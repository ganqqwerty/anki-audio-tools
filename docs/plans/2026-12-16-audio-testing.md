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

## How to run the desktop gate

Use [Anki desktop audio](../../.github/workflows/audio-desktop.yml) from the trusted default branch before release. Select the long run for 100 passes per gap. The nightly schedule also selects 100. The workflow does not publish a release. A queued or missing platform job leaves that platform unverified.

| Runtime target | Runner labels in addition to `self-hosted`, `anki-25.09`, `audio-desktop` | Desktop check |
| --- | --- | --- |
| macos-arm64 | macOS, ARM64 | Run native Anki on Retina. Check the reported pixel ratio. |
| macos-x86_64 | macOS, X64 | Use Intel hardware. Check standard and Retina displays when available. |
| windows-x86_64 | Windows, X64 | Use a signed-in interactive runner. Test at 100% and again at 125% or 150%. |

Give each runner a dedicated desktop account. Install Anki 25.09 and the Python development tools from [Development](../../DEVELOPMENT.md) into Anki’s Python during provisioning. Check the interpreter with `python scripts/dev.py info`. Use `ANKI_PYTHON` if discovery selects the wrong environment. Keep the session unlocked, with an active audio device and a single primary display. Run one desktop suite per machine at a time. The tests create their own temporary Anki profile.

The workflow installs Node dependencies and the locked runtime. Set `AQE_WEBVIEW_AAC` in the runner environment to the reviewed baseline. It defaults to `unsupported`. For a known AAC-capable build use `supported`. An unexpected change fails the job. Investigate it before changing the baseline. The current switch assumes the same capability for ADTS and M4A. If these diverge, split the expectations by container.

For a local run, use `python3 scripts/dev.py check` followed by `python3 scripts/dev.py test-e2e-parallel`. Use `python` on Windows. To replay a failure, set `DEV_E2E_RANDOM_SEED` to the recorded seed and rerun the parallel command. To run only the long repeat test, set `AQE_AUDIO_SOAK=1` and `DEV_IDLE_TIMEOUT_SECS=900`, then run `python3 scripts/dev.py test-e2e e2e/test_editor_audible_repeat_stress.py`. Copy results to a separate folder before switching between the short and long cases. Both lengths write the same filenames. Also set the 900-second idle limit when combining the long run with the full parallel suite. The quiet desktop process can go over five minutes without printing a line.

Set `AQE_AUDIO_TARGET` to the target in the table and run `python3 scripts/check_audio_results.py` with the matching soak setting. The checker requires 19 measurement files. It checks the platform, Anki version, runtime lock hash, CI run ID, pass counts, gains, pointer traces, codec behavior and pitch observations. Use a fresh output folder for local validation because local runs share the same run ID. Also require a successful test command. Some cases only report through pytest, including the splice, output-policy, rapid-seek and undo checks.

Download the `audio-<target>` artifact from each job within 14 days. Compare the same file names against the prior release. Review changes to analyzer choice, readiness, seek errors, gaps, gain and pitch errors alongside Qt version, screen scale, locale and runtime identity. Keep a release copy of each report. On an audio mismatch, match the hashed JSON file to its mono float32 little-endian excerpt. Use `sampleRate` and `excerptStartFrame` to locate it within the full trace. The excerpt covers up to ten seconds near the first failed segment.

## How to read the measurements

- The [fixture matrix](../../e2e/audio_corpus.py) uses checked-in references plus generated variants. [Output tests](../../e2e/test_audio_output_matrix.py) check real encoders. Preserving the .oga extension currently produces Opus from a Vorbis input. The result table reports input codec and direct editor playback separately from MP3 replay.
- The [gesture tests](../../e2e/test_editor_audible_gestures.py) use Qt input and record trusted browser events. Forward and reverse playback start near 7 and 2 seconds. The pause test compares the last source position before silence with the first one after resume. A source jump over 70 ms fails. The silent interval in the drag tests includes time spent dragging. It does not measure latency from release to speaker output.
- The [repeat tests](../../e2e/test_editor_audible_repeat_stress.py) record the actual pass and pause state at each click. They keep the view-only run separate from selection replacement, learner handoff and the volume edit. The [state model](../../settings_ui/tests/repeat-sequences.test.ts) explores 7,380 sequences per gap in order of increasing length. It covers paths up to four actions. Real WebView tests cover the longer interactions.
- The [clock probe](../../e2e/audible_audio_capture.py) checks block order, sample frame and channel presence. A single repeated timestamp can occur in silence. Accept that case only when messages stay consecutive, the surrounding blocks are silent and the next timestamp restores exact sample time. Reject incomplete input. The [continuity test](../../e2e/test_capture_continuity.py) injects these cases. The harness drains [Qt deferred deletion events](https://doc.qt.io/qt-6/qcoreapplication.html#processEvents) before shutdown.
- The [pitch measurement](../../e2e/pitch_measurement.py) uses a 40 ms window every 10 ms. It requires a cursor observation within 50 ms of each audio edge. Static graph tolerance is 50 ms. For moving playback the signed median must stay within 45 ms and every error within 80 ms. The tests shift the cursor by 100 ms in each direction to check that the bounds reject a bad display. These are initial engineering limits. Keep per-device results before tightening them.
- Positive error means the cursor shows a later point than the expected source edge. `errorsMs` uses the Web Audio rendering clock. `outputErrorsMs` uses the browser’s estimated output clock when it supplies a nearby timestamp. An empty or shorter list means the output estimate was unavailable for some edges. The release check scores rendering time. Native playback and physical output need the calibration above.

## Delivery record

### Local evidence on 16 December 2026

This machine ran Anki 25.9.4 on macOS arm64 with Qt 6.9.1, WebEngine 6.8.2 and managed FFmpeg 8.1.1. The primary display reported 2× scale at 120 Hz. These measurements come from the long run with seed `581527701`. Use them as examples of what the gate measures. They do not describe every file with the same suffix.

All nine inputs opened and produced a graph. Volume Down generated an MP3 for each, kept the original hash and saved the new reference in Anki. All nine reopened and played the edited time code. The direct playback column shows the first sustained source position after a click at 4,000 ms. The gain column compares the original decoded file with the edited MP3.

| Input | Analyzer | Graph duration in ms | Direct playback in ms | Gain in dB |
| --- | --- | ---: | ---: | ---: |
| WAV PCM 16-bit | Praat | 10,000 | 3,999 | −15.00 |
| MP3 | Praat | 10,000 | 4,068 | −15.45 |
| FLAC | Praat | 10,000 | 4,003 | −14.99 |
| OGG Vorbis | FFmpeg PCM | 10,000 | 4,017 | −15.44 |
| OGA Vorbis stereo | FFmpeg PCM | 10,000 | 4,017 | −15.45 |
| Ogg Opus (.opus) | FFmpeg PCM | 10,006 | 4,000 | −14.99 |
| WebM Opus | FFmpeg PCM | 10,008 | 4,001 | −14.99 |
| ADTS AAC | FFmpeg PCM | 9,904 | Rejected | −15.44 |
| M4A AAC | FFmpeg PCM | 10,000 | Rejected | −15.43 |

MP3 was close to the start tolerance. Keep the 68 ms observation visible when comparing builds. It measures source position, so it cannot tell us how long a user waited after releasing the mouse. AAC graph duration also deserves attention. It differs by 96 ms from the original WAV timeline and passed the separate 150 ms duration limit.

| Pitch case | Edges | Signed median in ms | Worst absolute error in ms | Last error minus first in ms |
| --- | ---: | ---: | ---: | ---: |
| Playback with zoom | 4 | −7.7 | 16.6 | −12.1 |
| Seek | 3 | −19.2 | 21.8 | +15.0 |
| Two passes | 8 | +2.8 | 32.2 | −47.4 |

The static path crossed all four known pitch changes within 1 ms on this screen. The graph also passed the speed change and undo checks. After a trusted Volume Down click in the third repeat gap, the three new passes measured −14.99, −15.00 and −14.97 dB against the first pass. The gain measurement would expose a return to the old source even if its timestamps matched.

### Fixes and rollback

The work started after `bd6f6445` on `codex/de-reverb`. Inspect the individual commits before reverting them. Keep unrelated in-progress edits separate. To undo the whole series on a clean branch, revert only the commits in this series, newest first. Avoid a hard reset.

| Commit | What changed |
| --- | --- |
| `a47e552c` | Initial plan and review files |
| `e4a76fad` | Ignore analysis requests after the editor loses its WebView |
| `2d398578` | Resume from measured media time when the visual clock runs ahead |
| `40f53b6d` | Record capture timing and distinguish the learner clip from the target |
| `447dceb2` | Add the editor file matrix and real pointer seeks |
| `476a7b03` | Keep the moving cursor visible during redraw and test graph alignment |
| `fb4173d4` | Check unlimited repeat, its state model and post-edit sound |
| `19d38610` | Exercise output policies, rapid seeks and platform AAC expectations |
| `282fb8ac` | Check the actual pass and pause state at click time |
| `20c21d40` | Check block sequence and release deferred Qt objects at test shutdown |
| `f6ea4844` | Check desktop results, record encoder and container details, and test pause without a seek |
| `406dd08f` | Check a disputed reverse-seek interval against raw PCM before reporting a jump |
| `03063d6c` | Distinguish sustained overlap from unrelated edge windows and allow longer quiet runs |

### Verification and limits

The first full run caught a duplicate timestamp during silence and a native PyQt crash after 115 tests had passed. The process reported live WebEngine pages during shutdown. The same test order exited cleanly after the harness drained deferred deletions. The crash occurred in PyQt cleanup. The clean rerun alone cannot prove that all native shutdown races have gone away.

On the next run the analyzer reported a 10 ms jump during a reverse seek. The saved recording matched the requested position. Replaying the same recording failed before the correction and passed after it. A control that replaced the beginning with 80 ms from a different position still failed. The correction requires matching source positions on both sides and normalized correlation of at least 0.999 for the intervening samples. It keeps the overlap evidence.

The full `python3 scripts/dev.py check` passed with 85.45% Python coverage. The architecture check found zero violations across 199 modules. The focused 12-pass runs passed for both gaps. The long run uses the same unlimited setting and explicitly stops it after observing 100 passes.

A longer run revealed a second measurement issue. A 40 ms analysis window can contain parts of two passes at a clean cut. The old overlap check added up detections from opposite ends of a pass. It now requires three detections within a single analysis window. The tests cover isolated edge matches, nearby overlap evidence and a mix of two different source positions. A single weak 10 ms match next to a verified loop edge can count as a transition. The tests keep confident bursts and unrelated positions visible. Loosely spaced low-level interference could still escape this check.

The final 100-pass runs used a 4,000–4,500 ms selection. The table shows ranges across all passes, including the last one. Neither run restarted after the user action. The test also checks the browser event and actual pass number when the click lands.

| Gap setting | Decoded starts in ms | Decoded ends in ms | Observed gaps | Repeat disabled | Final silence |
| --- | ---: | ---: | --- | --- | ---: |
| 0 ms | 3,999–4,013 | 4,497–4,531 | No separate silence segment between passes | During pass 100 | 1,680 ms |
| 200 ms | 3,996–4,006 | 4,504–4,538 | All 99 measured 180–200 ms, median 190 ms | In the gap after pass 100 | 1,780 ms |

The largest measured end overshoot was about 38 ms. This passed the test. The player does not guarantee a sample-exact stop at the selection edge. Watch for audible spill into the next syllable on short selections.

### Final desktop run

The full parallel suite passed **298 tests with zero failures, errors or skips**. The shared desktop group took 7 minutes 48 seconds. The release checker accepted all 19 measurements for macos-arm64. After the last change to overlap detection, the frontend validation suite passed again. The test runner used the following command on this Mac.

```sh
DEV_IDLE_TIMEOUT_SECS=900 DEV_E2E_RANDOM_SEED=581527701 AQE_AUDIO_SOAK=1 python3 scripts/dev.py test-e2e-parallel
AQE_AUDIO_TARGET=macos-arm64 AQE_AUDIO_SOAK=1 python3 scripts/check_audio_results.py
```

| Real pointer action | First decoded position after forward seek to 7,000 ms | First decoded position after reverse seek to 2,000 ms |
| --- | ---: | ---: |
| Playing WAV | 7,009 ms | 1,988 ms |
| Paused WAV, then resume | 6,997 ms | 1,988 ms |
| Playing MP3 | 7,060 ms | 2,052 ms |

With no intervening seek, WAV resumed about 6 ms before the last decoded position. That difference is smaller than the 10 ms trace interval.

**Still unverified** — Intel Mac, Windows x64, the AAC-capable branch and physical output on all platforms. The workflow needs provisioned runners. This local run did not dispatch a remote workflow. It also did not measure the native reviewer output or device latency. The matrix covers the listed encodings and policies. Additional variants such as ALAC in M4A, unusual sample formats and other encoders need their own fixtures before making broader support claims.
