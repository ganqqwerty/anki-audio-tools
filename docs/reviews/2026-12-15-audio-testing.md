# Can we trust the player tests?

15 December 2026 · [Related architecture review](2026-12-15-code-and-architecture.md)

**I would trust the existing tests to catch many editing and playback regressions. I would still require a real mouse seek, a longer repeat test and a timed pitch check before claiming that the graph and sound stay together across platforms.** The strongest tests already decode audio from Anki’s WebView. The main gap is connecting that measurement to what a person did and saw.

| Question | What the committed tests establish | What could still go wrong |
| --- | --- | --- |
| Can Anki use this file? | Multiple real FFmpeg inputs. Audible selected playback for WAV, MP3 and Ogg Vorbis. Local M4A failure and explicit recovery. | The editor can draw and edit a file that Qt cannot play. A generated file may have the same problem. |
| Does a mouse seek change the sound? | Real samples after a synthetic paused reposition. Simulated playback after a synthetic seek while playing. | An overlay can intercept the click. A drag can lose its release. The player can emit the wrong syllable while the graph looks right. |
| Can I leave repeat on while working? | Two measured selection passes, repeat changes, some edits, and longer sequences checked against player state. | An old timer can fire during a later pass. Reopening a menu can restart playback. An edit can sound like the old source. |
| Does the pitch line match what I hear? | Synthetic speech contours, analyzer checks and rendered SVG shapes. | The shape can be right but shifted in time. The cursor can run ahead of sound under load. |

## File compatibility

### Measured in Anki on Apple Silicon

I ran a temporary probe in a disposable Anki profile against the working tree based on `bd6f6445`. The installed environment used aqt 25.9.4, Qt 6.9.1 and Qt WebEngine 6.8.2. The add-on used its managed macOS arm64 FFmpeg. Only this machine produced the numbers below. Windows x64 and Intel Mac remain unmeasured.

Each row used the same ten-second, 48 kHz [time-coded signal](../../e2e/fixtures/audio/addressable-timecode.manifest.json). I used the repository WAV, MP3, Ogg and M4A files and encoded the other five from the WAV. OGA was stereo. The others were mono. I opened a sound tag, requested a graph, clicked 40% of the plot with Qt, then clicked a visible Play button for ready sources. I used the [independent analyzer](../../settings_ui/tests/audible/analyze-capture.ts) with the WAV as reference. The table reports the decoded start of the content, not the delay before hearing it.

| File and codec | Graph duration | First source position for a 4,000 ms target | Volume Down to MP3, measured level change |
| --- | ---: | ---: | ---: |
| WAV, PCM 16-bit | 10,000 ms | 4,004 ms | −15.0 dB |
| MP3 | 10,000 ms | 4,060 ms | −15.5 dB |
| Ogg Vorbis, .ogg | 10,000 ms | 4,018 ms | −15.4 dB |
| Ogg Vorbis, .oga | 10,000 ms | 4,023 ms | −15.4 dB |
| Ogg Opus, .opus | 10,002 ms | 4,007 ms | −14.9 dB |
| WebM Opus | 10,008 ms | 4,006 ms | −14.9 dB |
| FLAC | 10,000 ms | 4,004 ms | −15.0 dB |
| M4A, AAC-LC | 10,000 ms | WebView rejected source | −15.4 dB |
| ADTS AAC-LC, .aac | 9,904 ms | WebView rejected source | −15.5 dB |

**Seven source files met the 70 ms start check. All nine produced a quieter MP3.** I decoded each output to completion and compared FFmpeg’s whole-file mean levels with the input. The configured step was 15 dB. All nine outputs reached the editor’s playing state after a trusted Volume Down click. I did not measure emitted PCM after those edits. The 60 ms MP3 difference deserves repeated measurements across seek locations and VBR files. The AAC duration differs from the source schedule by 96 ms. Compare decoded sample count, container timestamps and analysis duration before blaming the graph.

### What went wrong while testing

- A Qt click on Play without checking visibility yielded zero play calls after graph positioning. Once I scrolled the control into view, checked the hit target and adjusted capture timing, the seven ready files played. These changes do not isolate one cause. Require a trusted event on the intended control before attributing failure to a codec.
- With a synthetic Volume Down click and no prior trusted Play gesture, both AAC inputs produced decodable MP3s but logged `audio_play_rejected` on autoplay. The trusted control path succeeded. Keep both tests if keyboard or bridge commands can also trigger autoplay. Record the promise rejection name before assigning a cause.
- The first Opus and WebM fixtures used FFmpeg’s experimental native Opus encoder, as in [the current rendering test](../../tests/test_audio_rendering_real_ffmpeg.py#L23). On this signal both fell silent from 3.799 seconds through the end. Independent decoding confirmed the silence. Re-encoding with libopus at 128 kb/s restored the target audio. This is a finding about these generated samples. Validate every fixture at several known offsets. A ten-second file can contain six seconds of unintended silence.
- One early probe closed the editor immediately after the generated file appeared. A pending analysis callback reached [the busy indicator](../../addon/anki_audio_quick_editor/editor_frontend/busy.py#L33) after `editor.web` became null. Add a close-during-analysis test. Waiting for the editor to settle avoided the exception in later runs.

### The release matrix I would build

Treat [the nine recognized suffixes](../../addon/anki_audio_quick_editor/sound_refs.py#L15) as entry points. [Source preservation](../../addon/anki_audio_quick_editor/audio_output_policy.py#L229) can change the codec inside a container. [Explicit outputs](../../addon/anki_audio_quick_editor/audio_formats.py#L11) are MP3, M4A, WAV and FLAC. For example, a successful M4A export can still leave this editor unable to play the result.

Use one row per **OS, architecture, Anki build, Qt WebEngine build, runtime pack, container and codec**. Record each stage separately as passed, expected rejection, unexpected failure or untested. The [current CI matrix](../../.github/workflows/quality.yml#L79) runs real Anki on macOS. Add the same small interactive suite on Windows x64 and Intel Mac. A native runtime test alone cannot certify the WebView.

| Stage | Pass condition |
| --- | --- |
| Discover and read | The correct sound tag survives escaping, Unicode, multiple tags and filenames containing spaces, percent signs and hashes. Verify media serving and seeking near the end. |
| Analyze | Record which analyzer ran, duration against decoded frames, expected pitch landmarks and correct behavior for unvoiced audio. |
| Play | Test editor, reviewer controls and Anki’s native playback separately. Check emitted samples, seek, repeat, pause and stop. Use a separate capture path for native playback. |
| Modify and reopen | Test source preservation plus one forced MP3 edit for every input. Probe actual output codec, level, duration and reference. Reopen and play the result. Cover all explicit outputs on a reference input. |
| Apply elsewhere | Exercise a trim, speed change and batch operation on representative lossy and lossless files. Confirm the original hash, unrelated fields, undo, redo and a reopened collection. |
| Recover | Distinguish missing media, corrupt bytes, unsupported codec and denied playback. Verify silence on failure, no unintended writes and explicit recovery where offered. |

Borrow [FFmpeg FATE’s regression sample practice](https://ffmpeg.org/developer.html#Regression-tests). Keep small, fixed, independently verified files and expected results alongside generated cases. Include VBR and CBR MP3, AAC with priming, M4A with ALAC, Ogg with both codecs, 24-bit WAV, 44.1 and 96 kHz, very short speech, asymmetric stereo, wrong suffixes, truncated files and real user examples with permission. Pin hashes and encoder versions. Avoid generating every reference with the decoder under test.

For edit accuracy, adapt [Ardour’s region-read tests](https://raw.githubusercontent.com/Ardour/ardour/master/libs/ardour/test/audio_region_read_test.cc). Use a known sample sequence for lossless cuts and check both sides of each splice, including cuts at the first and last sample. For lossy files, check decoded landmarks, gain and retained intervals with measured tolerances. For a speed factor of 1.25, a source event at five seconds should move to four seconds. Verify the graph and reopened audio at that point.

## Mouse gestures and the sound after a seek

### Live drag experiment

**All six drag trials passed on this Mac.** With real playback running, I used Qt to press at 10% of the graph, move through 20%, 35%, 55% and 70%, then release. The WebView received six trusted pointer events per run. I checked that a move had the button held. The original audio ended near 435 ms. I measured the next sustained source segment against the 7,000 ms target.

| Signal | First source position after release, three runs | Interruption between sustained segments |
| --- | --- | --- |
| WAV | 7,006 / 7,006 / 7,001 ms | 140 / 140 / 130 ms |
| MP3 | 7,057 / 7,062 / 7,062 ms | 190 / 190 / 190 ms |

The interruption includes time spent dragging. It is **not** release-to-sound latency. The MP3 started roughly 60 ms late in source time on this fixture. That falls inside the existing 70 ms selection threshold but could matter for a short consonant. Compare CBR, VBR and a delay-calibrated reference before attributing it to the player.

In the first exploratory run Qt combined several movements. A fixed 600 ms opening segment also failed because the gesture landed earlier. I then spaced the movements 35 ms apart and checked the two sustained segments independently. I required a start within 70 ms of the target, at least 600 ms of resumed content and at most 250 ms between segments. These provisional checks ignore fragments under 100 ms when counting sustained segments. They cannot rule out a short stale burst. This was a temporary experiment, not a new permanent regression test.

[The test for dragging during playback](../../e2e/test_editor_playback_resume_behavior.py#L130) installs the HTML audio test driver. Its [drag helper](../../e2e/editor_graph_helpers.py#L160) sends a synthetic down and up at one coordinate. The [selection helper](../../e2e/editor_region_loop_helpers.py#L46) sends movement directly to the window. Both bypass normal hit testing. By contrast, [the paused reposition test](../../e2e/test_editor_audible_playback_workflow.py#L361) captures real WebView audio, but it still synthesizes the graph gesture. The [trusted button helper](../../e2e/helpers.py#L229) already uses Qt. Extend it to the plot.

**The first permanent test I would add** starts a ten-second time-coded clip. At about one second, press on the visible cursor, move through several points and release at seven seconds. Keep recording through the gesture and for another second. Seek backwards to two seconds. Repeat with a compressed file. A steady tone cannot identify where playback resumed.

1. Use [Qt Test mouse events](https://doc.qt.io/qt-6.12/qtest.html) on the actual WebEngine child widget. Check that the point is visible and hits the intended control. Verify trusted down, move and up, held buttons and pointer ID. Release outside the graph in a separate case.
2. Choose a target from visible axis ticks or an independently measured screenshot. Record viewport, scaling and the clicked pixel. Using the player’s own time-to-pixel helper for both input and expectation can hide the same error in both directions.
3. Locate the jump in captured samples. Check the first stable source position, continuity after it and the last old-source frame. Report release-to-new-audio latency **separately** from position error. A correct seek that takes half a second still feels broken. Check for stale audio, overlap and unintended restart after stop.
4. Start with the existing WAV selection test’s 70 ms start tolerance as a provisional comparison. Measure several runs per codec and device before setting a release limit. Include the duration represented by half a pixel. For a ten-second plot 500 pixels wide, rounding alone can cost 10 ms.
5. Cover stopped click then Play, drag while playing, paused drag then resume, Shift-drag, edge resize, release outside, and two fast seeks in opposite directions. Repeat the highest-risk cases zoomed, scrolled and at fractional Windows scaling. Keep synthetic tests for the large state matrix.

## Infinite repeat under real use

The [repeat reducer](../../settings_ui/src/editor-inline/practice/repeat.ts) represents unlimited repeat with a null count. A test can leave that mode enabled and observe a finite number of passes. Setting a finite repeat count would exercise a different exit path.

The [audible repeat case](../../e2e/test_editor_audible_playback_workflow.py#L138) disables repeat during pass two. The [real Ogg case](../../e2e/test_editor_real_media_repeat_workflow.py#L82) counts play calls. [Mixed edit stress](../../e2e/test_editor_real_media_transform_stress_workflow.py#L274) checks at least three further restarts. [The audio interaction tests](../../e2e/test_editor_audible_playback_interactions_workflow.py#L112) cover volume down and three dereverb engines. These are useful but different claims. The latter test checks the new filename and the position of emitted audio against the original recording. A stale file played from zero could have the right timing. Also check the expected gain or a feature unique to the edit.

### Schedule actions at vulnerable times

Borrow the action scheduling pattern from [Media3 player tests](https://developer.android.com/reference/androidx/media3/test/utils/ActionSchedule.Builder). Trigger actions from observed events. Record the actual phase when each action lands and fail an invalid setup if it misses its intended phase. Use timeouts only to catch hangs.

| Action | When to try it | What to verify from samples and state |
| --- | --- | --- |
| Open and close the Play menu, hover, zoom, scroll, resize | Mid-pass and in the repeat gap | Proposed rule for view-only actions — uninterrupted source progression, unchanged next pass, no second player or extra gap |
| Change the region or drag the cursor | During play, near the end, in a gap | Check the documented current-pass behavior and which region owns the next pass. No later return to the discarded region |
| Volume down, speed up, keep selection, undo and redo | During play and just before an old gap expires | Stop old audio, verify output content, then observe several new passes. Check reset position and preserved repeat settings against [the edit rules](../../EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md#L161) |
| Fire two edits quickly, reject an edit, switch note or field | While processing or during deferred autoplay | Only the latest valid source may start. Failed edits must not schedule playback. A disposed note must stay silent |
| Disable repeat | Mid-pass and in a gap separately | Let a running pass finish. In the gap, cancel the pending restart. Capture past two old restart deadlines |
| Start recording or Play Yours | During a pass and in a gap | Verify the correct source alone and no later return of the old target. Use different time codes for target and learner |

For operations whose behavior is unclear, write down the intended outcome first. A view change, a new selection and a transfer to the recorder have different effects even though none edits the original file.

**Small release test.** Use a short selection and observe 12 passes in unlimited mode. Run once with no gap and once with a 200 ms gap. In one run, open and dismiss a menu on pass three, zoom on five, change selection on seven, then disable repeat during a gap. In a separate run, apply an edit near the end of pass three, wait past the old deadline and verify three new passes. Count decoded segments, check every start and end, measure gaps and look for increasing drift. These counts are proposed starting points.

**Longer nightly test.** Run 100 passes with a reproducible action sequence. Keep a rolling PCM buffer and save a short window around the first failure. Track active audio elements, timers and repeated callbacks. Reuse the [practice transition tests](../../settings_ui/tests/practice-program-transition-matrix.test.ts) for thousands of cheap event sequences. Follow [stateful testing practice](https://hypothesis.readthedocs.io/en/latest/stateful.html) to reduce a failure to the shortest sequence that still fails, then replay that sequence in Qt. Include delayed play promises and callbacks from an earlier attempt.

## Does the drawn pitch match the sound?

There are three independent measurements. A correct contour does not guarantee that the player is pointing at the correct syllable.

| Measurement | Test signal and method | Useful failure report |
| --- | --- | --- |
| Pitch accuracy | Generate a voiced vowel with a known fundamental frequency, changing harmonics and unvoiced gaps. Compare the extracted frequency with the reference at the same times. Test Praat and the fallback separately. | Pitch error in cents, octave errors, missed voiced frames, false voicing in gaps |
| Static placement | Use unequal pitch plateaus, a sweep, a pause and one sharp drop at known sample indices. Find the drop and gaps in the displayed path relative to the time axis. Repeat after zoom, trim, speed change and undo. | Signed time error per landmark, pixel error, viewport and graph duration |
| Moving cursor versus sound | Capture timestamped PCM and the displayed cursor during play, a seek, repeat and a change of zoom. Locate the same pitch landmarks in both. | Median lead or lag, 95th percentile absolute error, worst sustained error and drift across passes |

[The existing language tests](../../e2e/test_editor_language_contours.py#L15) already check Japanese pitch drops and Mandarin and Vietnamese contours. The [SVG helper](../../e2e/editor_language_helpers.py#L27) reads path coordinates, assumes plot margins of 44 and 10 units, then compares median heights in time windows. A shifted line can still pass if the windows stay on the same side of the drop. Keep these tests. Add the following independent checks.

**Measure frequency and time separately.** Use the known synthesis schedule as ground truth. Follow [mir_eval’s melody metrics](https://mir-eval.readthedocs.io/stable/api/melody.html) for voiced frames and pitch accuracy. Report the fraction within 50 cents as a starting metric. This is a pitch tolerance, never a time tolerance. Compare on the original time axis before any alignment. If shifting the estimate restores accuracy, report the shift as a bug candidate. Include natural speech with reviewed landmarks after synthetic cases pass.

**Use the same clock for cursor and audio.** The current [worklet](../../addon/anki_audio_quick_editor/test_support/audio_probe_worklet.js) sends mono samples and skips blocks with no input frames. [Python’s capture helper](../../e2e/audible_audio_capture.py#L147) concatenates chunks. This loses the distinction between missing blocks and elapsed silence. Send the first frame index and frame count with each block. Mark absent data separately. Verify the capture path with a known silent interval and a deliberately dropped block.

Record cursor coordinates and visible tick marks at each animation frame with `performance.now()`. Where available, use [Web Audio output timestamps](https://webaudio.github.io/web-audio-api/#dom-audiocontext-getoutputtimestamp) to relate audio frames to that clock. Record which capture backend ran. Without reliable clock mapping, report static accuracy and relative drift separately. Never compare a sample index directly to the time a Python callback arrived.

For each frame, compute **displayed source time minus decoded source time**. Positive values mean the cursor leads. Reconstruct displayed time from the current viewport, including scrolling. Decode source position independently from the signal. During a repeat, match by pass and source before subtracting. Avoid a continuous high-frequency time code on a pitch fixture unless a control confirms it leaves fundamental-frequency detection unchanged.

**Calibrate before choosing a threshold.** Add known faults of +100 ms and −100 ms to the cursor only, move a pitch path horizontally and shift the audio by one syllable. Require the test to detect each fault with the right sign. Report differences below one display frame or one analysis hop with appropriate uncertainty. Run unloaded and under redraw pressure. The [previous review](2026-12-15-code-and-architecture.md) found a simulated stall where the projected clock ran 600 ms ahead.

**Check the physical endpoint separately.** An animation callback measures intended drawing. A worklet measures a routed audio stream. Neither establishes what a person sees and hears at the speakers. For release calibration, record a visible flash and a synchronized chirp with an external camera and microphone. Measure a reference recording first. Test wired and Bluetooth output separately. [Audio loopback measurement](https://developer.android.com/ndk/guides/audio/audio-latency) helps characterize the device path. Keep hardware variation out of the deterministic software gate.

## Test the measuring tools too

The [learner handoff failure](2026-12-15-code-and-architecture.md) repeated in isolation. A 10 ms fragment, a 10 ms transition and a 790 ms learner segment confused the expected sequence. Keep the failure open until the captured samples establish whether that fragment is real. Save a short PCM excerpt before the temporary directory disappears, the fixture digest, seed, event log and screenshot. Use only synthetic test media in CI artifacts.

Give the analyzer paired good and bad recordings. Include a true 10 ms stale burst, a harmless ambiguous boundary, a repeated syllable, two overlapping sources, swapped channels and a missing capture block. Require the faulty examples to fail for the right reason. The current mono mix can hide channel errors. Add a stereo fixture whose left and right channels carry different markers.

The [architecture rule](../../tests/test_architecture/test_rule36_e2e_real_audio_policy.py) checks names and helper calls. A test named as a drag can still use a fake player. Tag the few release-critical scenarios explicitly and verify that each records its input path, actual capture backend, enough valid samples and a passing audio comparison. Keep an explicit negative control that moves the UI cursor but leaves audio at zero.


## Recommended order

1. Add permanent trusted drag and codec tests after adding fixture validation, hit checks and capture diagnostics. Run the same inputs on Windows x64 next. Publish per-stage results for all three release targets.
2. Add the menu, zoom and edit sequences in unlimited repeat mode. Keep a short recording across the old timer deadline. Use distinct source markers so the wrong player cannot pass.
3. Add frame timestamps to the probe, then test the static pitch path and the moving cursor against a calibrated signal.

This review used temporary tests through the project’s serial Anki runner. I removed the probes after measuring the results. I did not repeat the full suite, run the proposed long repeat scenarios or measure physical pitch synchronization. The earlier [full-suite results](2026-12-15-code-and-architecture.md#verification) still include one unresolved learner handoff failure.
