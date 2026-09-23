**PLAN-0 — Code review and bug-fix plan**

**PLAN-1 — Baseline.** Reviewed commit `ba15efc64cf745df95a95b863de5eb9d4345708b` on 2026-09-23. This document describes eight bug groups and proposed fixes. It does not implement the fixes. Paragraph and step IDs are stable references for discussion.

**PLAN-2 — Scope.** The review covered editor playback and practice, recording, persistent Undo, automatic processing rules, Browser batch/export paths, presets, output encoding, and managed runtime installation. CodeGraph supplied structural context; its stale index was refreshed during the review. The findings below have specific triggers and code evidence. This was a focused review, not proof that every repository path is correct.

**PLAN-3 — Evidence.** Python probes exercised production functions with temporary files, a real SQLite history journal, and controlled worker queues. Three encoding/preset probes generated real audio with FFmpeg and exercised production Python APIs. The sample-rate probe also reached the real output encoder; the other two stopped at validation/planning. Frontend probes used the real click handlers and transport code with fake HTML media methods and timers. Those frontend probes prove wrong commands and state; they do not prove the exact emitted sound. The playback fixes need addressable-audio E2E tests before completion.

| ID | Priority | Finding | Evidence |
| --- | --- | --- | --- |
| BUG-1 | P1 | Target and learner playback do not fully transfer ownership | Two frontend integration probes |
| BUG-2 | P2 | Ordinary Undo leaves persistent history on the wrong branch | Python integration probe with SQLite |
| BUG-3 | P2 | Presets choose conflicting output extensions and codecs | Production output-contract probe with real WAV media |
| BUG-4 | P2 | MP3 conversion preserves an unsupported input sample rate | Real FFmpeg failure |
| BUG-5 | P2 | An already-compact step aborts the rest of a preset | Production preset probe with real compact MP3 media |
| BUG-6 | P2 | Same-source automatic rules invalidate each other | Production scheduler/executor with a serial test queue |
| BUG-7 | P2 | Interrupted automatic jobs can block future retries | Persist/save/reload probe |
| BUG-8 | P2 | Failed recording analysis leaves unpublished audio files | Two Python integration probes |

**PLAN-4 — Priority meaning.** Fix P1 before release because it can restart playback after the user switches to another audio source. P2 findings affect valid workflows and should enter the normal bug-fix queue. The order below puts playback control and recovery before less common input combinations.

**BUG-1 — Transfer playback ownership between target audio and “Play yours”**

**BUG-1.1 — Problem and locations.** A fresh learner start in [learner-recording-playback.ts:41](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/settings_ui/src/editor-inline/learner-recording-playback.ts:41) replaces the transport source without cancelling the active practice program. Its timer remains valid in [practice/runtime.ts:135](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/settings_ui/src/editor-inline/practice/runtime.ts:135). The play port in [editor-practice-controller.ts:50](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/settings_ui/src/editor-inline/editor-practice-controller.ts:50) then submits the old target interval to the new learner source. Completion matching at line 236 also lacks source/attempt matching.

**BUG-1.2 — Reproduction A.** Make an 800 ms learner take ready. Repeat target audio over 200–1000 ms with a 1000 ms gap. Finish the first pass and click “Play yours” during the gap. Learner playback starts at zero. After advancing the old gap timer, the probe observed another `audio.play()` call. The session still used `source.kind = "learner_recording"`, but its request had `cursorMs = 200`, `endMs = 1000`, and `source = "user"`. The old target program can restart the learner file with the wrong interval.

**BUG-1.3 — Reproduction B.** While learner audio plays, click the main Play button. It pauses the learner. Click it again; it resumes the learner, without selecting target audio. [playback-request-planning.ts:29](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/settings_ui/src/editor-inline/playback-request-planning.ts:29) treats an active or paused shared session as target playback regardless of source kind. [playback-actions.ts:123](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/settings_ui/src/editor-inline/playback-actions.ts:123) then pauses or resumes that session. Treat both symptoms as one ownership-handoff fix.

**BUG-1.4 — Tests before implementation.** Extend `settings_ui/tests/editor-inline.learner-recording-playback.test.ts` through actual button clicks. Cover target playing, paused, and waiting; same-field and cross-field handoffs; repeat gaps and chorus waits; and both learner-playing and learner-paused states before main Play. Assert play-call count, source identity, requested interval, practice termination, cleared timers/countdowns, and the old target button label. Keep learner pause/resume behavior covered.

1. **BUG-1.F1:** Validate that the learner take is ready before cancelling current activity.
2. **BUG-1.F2:** Route a fresh learner start through a handoff that cancels the active practice program globally. A pending program can belong to another field. Use the existing public coordinator/transport interfaces to stop and quiesce playback before configuring the learner source.
3. **BUG-1.F3:** Clear the old program's waiting/playing UI state as well as its timer. During a repeat gap, transport can already be `ready` with no active transport owner; stopping transport alone cannot clear the old Pause label.
4. **BUG-1.F4:** Make main Play use target state, cursor, and selection when the current transport source is a learner recording. Only pause/resume a matching target session. Preserve the existing learner-specific pause/resume branches.
5. **BUG-1.F5:** Bind each practice pass and accepted completion to its intended source and transport attempt, alongside its program run ID. Bind the attempt after transport allocates it; keep attempt creation outside the pure practice reducer. Reject late requests or completions after a source change. Keep media-element access in the existing audio-element adapter.

**BUG-1.5 — E2E and acceptance.** Use distinct addressable target and learner audio fixtures. Capture real WebView PCM and check it with the independent oracle. After “Play yours”, the learner must play once from zero with no old repeat restart or target audio. After main Play, the target must play from its own cursor or selected interval under the existing playback rules. Test both field arrangements and waits longer than the original gap. Name emitted-audio tests with `audible`, `acoustic`, or `emitted_pcm`, following the [audio observability contract](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/docs/architecture/html-audio-observability.md).

**BUG-1.6 — Why coverage missed it.** Learner playback and practice tests cover the domains separately. Existing learner helpers default the repeat gap to zero, and the main-source handoff test starts from a ready learner session. The two review probes asserted the current bad behavior; they must become regression tests asserting correct behavior. Temporary review artifacts are `/private/tmp/aqe-review-frontend/review.test.ts` and `vitest.config.mts`; they are not committed tests.

**BUG-2 — Keep ordinary Undo and persistent Undo on the same branch**

**BUG-2.1 — Problem and locations.** [restore_history_entry() at editor_history.py:200](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/editor_history.py:200) changes the note and in-memory stacks without changing the persistent operation's undone status. After the editor loses its memory history, [persistent_undo_chain.py:35](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/persistent_undo_chain.py:35) correctly stops at that now-inapplicable newest row. It cannot reach older valid edits.

**BUG-2.2 — Reproduction.** Create standard edits A → B → C. Use ordinary Undo once, returning to B. Close and reopen the editor, then try Undo again. The SQLite probe returned an empty persistent menu and left B unchanged. The active B → C row blocked A → B. Undo followed by a new edit can leave the same stale branch behind.

**BUG-2.3 — Tests before implementation.** Extend `tests/test_editor_persistent_undo_integration.py` with ordinary Undo → session reset → persistent Undo; Undo → Redo → reset; Undo → new edit → Undo → reset; and a multi-step history jump followed by reset. Assert both field filenames and journal row status. Retain the test that stops at an unrelated stale newest row.

1. **BUG-2.F1:** Return the operation ID from `record_standard_persistent_undo()`. Carry that optional ID on the matching in-memory `UndoEntry`, through its push/pop and history-jump paths.
2. **BUG-2.F2:** Mark that exact operation undone when ordinary Undo succeeds. Carry the ID to the opposite stack, and reactivate the same operation after a successful Redo. Leave non-persistent history entries supported.
3. **BUG-2.F3:** Handle a history jump as one planned state change: validate all entries and update their journal status in a transaction before committing the corresponding field/session change. If the journal update fails, restore any popped entries and show the existing history error. Do not leave a half-applied jump.
4. **BUG-2.F4:** Preserve branch safety. Do not skip arbitrary mismatching journal rows to make the menu appear populated. An unrelated manual source change must still stop persistent Undo.

**BUG-2.4 — E2E and acceptance.** Make two real editor edits, Undo once, close/reopen the editor, and Undo again. The original audio reference must return, and original/generated files must remain available. Repeat with Redo and with a new edit after Undo. Persistent history must follow the same branch as the visible field.

**BUG-3 — Use one format policy for each preset intermediate**

**BUG-3.1 — Problem and locations.** [audio_processing_preset_runner.py:163](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/audio_processing_preset_runner.py:163) keeps the global output-format setting for ordinary transforms, while `_step_output_name()` at line 254 follows the current intermediate file's extension. The actual renderer receives conflicting filename and codec decisions. This shared path affects Editor, Browser, and automatic presets.

**BUG-3.2 — Reproduction.** Run a Faster 1.25× preset on a 44.1 kHz WAV with `AudioProcessingConfig(output_format="mp3")`. The production render path rejected the request before encoding: `Final ffmpeg output extension '.wav' does not match ffmpeg audio codec 'libmp3lame'.` An explicit Convert to WAV followed by Faster has the same conflict when the global Convert default is MP3.

**BUG-3.3 — Tests before implementation.** Add cases to `tests/test_audio_processing_preset_runner.py` for WAV → Faster with global MP3, MP3 → Faster with global WAV, and Convert WAV → Faster with global MP3. Assert the effective step config as well as the final name. Add real-render coverage that checks the codec with ffprobe; arbitrary fake output bytes cannot detect this mismatch.

1. **BUG-3.F1:** For ordinary format-preserving preset transforms, derive a step-local config with `output_format="source"`. Keep the existing rule that their filename follows the current intermediate.
2. **BUG-3.F2:** Preserve explicit Convert targets and Reduce Size's MP3 contract. Do not fix the mismatch by naming every intermediate after the global Convert default; that would undo an earlier explicit Convert.
3. **BUG-3.F3:** Apply the policy in the shared runner so all adapters behave alike. Check denoise and pause-removal steps against the same naming/encoding contract without duplicating UI-specific fixes.

**BUG-3.4 — E2E and acceptance.** Extend `e2e/test_processing_presets.py` with non-default Convert settings and real WAV/MP3 media. Editor and Browser presets must complete, agree on codec and extension, preserve the original source, and keep the existing preset-level Undo behavior. The [button behavior rules](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md:76) describe the persisted output format as the Convert default.

**BUG-4 — Choose sample rates supported by the output encoder**

**BUG-4.1 — Problem and locations.** [_sample_args() at audio_output_policy.py:244](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/audio_output_policy.py:244) copies the source sample rate into every target codec. `_codec_args()` at line 219 also uses it for MP3. A valid source rate is not necessarily a valid encoder rate.

**BUG-4.2 — Reproduction.** Generate a 96 kHz PCM WAV and call `render_converted_audio(source, config, "mp3", output)`. The real command forwarded `-ar 96000`, and FFmpeg failed with `Specified sample rate 96000 is not supported by the libmp3lame encoder`. The original file is valid; this is an output-policy error.

**BUG-4.3 — Tests before implementation.** Extend `tests/test_audio_output_policy.py` with source rates 44.1, 48, and 96 kHz for MP3 output, plus 96 kHz WAV/FLAC output. Add real conversions from 96 kHz WAV and FLAC to MP3. Inspect codec, sample rate, non-empty output, and duration with ffprobe. Existing fixtures default to 48 kHz and miss this source/target combination.

1. **BUG-4.F1:** Make the shared sample-argument helper aware of the selected encoder. Preserve rates that it supports. For unsupported MP3 input rates, choose a deterministic supported rate, such as 48 kHz for 96 kHz input, or deliberately let FFmpeg negotiate by omitting the incompatible explicit rate.
2. **BUG-4.F2:** Use that helper through `resolve_output_policy_from_metadata()` so Convert, presets, and ordinary render paths agree. Preserve high rates when the chosen WAV/FLAC codec supports them.
3. **BUG-4.F3:** Record the selected output rate in existing render diagnostics. Keep a focused supported-rate matrix for the bundled encoder. Check channel-count compatibility separately before extending the fix or claiming that case is covered.

**BUG-4.4 — E2E and acceptance.** Convert high-rate media through the Editor or Browser. The resulting reference must point to playable MP3 with a supported rate and approximately the original duration. The original source must remain unchanged. If the E2E test claims audible correctness, add the required PCM capture and oracle rather than relying on the file extension.

**BUG-5 — Continue a preset after an already-compact size-reduction step**

**BUG-5.1 — Problem and locations.** [audio_processing_preset_runner.py:179](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/audio_processing_preset_runner.py:179) lets `AudioAlreadyCompactError` escape from the Reduce Size adapter. The outer loop aborts and its failure cleanup removes earlier owned intermediates. Convert already has a step-level no-op path, but Reduce Size does not.

**BUG-5.2 — Reproduction.** Run `[Reduce Size normal, Faster 1.25]` on a 16 kbps, 16 kHz mono MP3. The production preset probe inspected the real file and raised `AudioAlreadyCompactError: Audio is already compact for normal size reduction.` Its adapter trace contained only `reduce_size`; Faster never ran. The [preset specification at line 171](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/docs/superpowers/specs/2026-05-29-processing-presets-design.md:171) explicitly requires later steps to continue after this no-op.

**BUG-5.3 — Tests before implementation.** Add compact → Faster, compact → Graph, transform → compact no-op → transform, and compact-only presets to `tests/test_audio_processing_preset_runner.py`. Check skipped-step reporting, current-intermediate ownership, temporary-directory cleanup, and the final `changed` flag. Add a genuine renderer failure to confirm that unexpected failures still abort.

1. **BUG-5.F1:** Catch only `AudioAlreadyCompactError` at the Reduce Size step boundary.
2. **BUG-5.F2:** Remove that step's unused output directory and return a skipped `ProcessingPresetStepResult` with no output path/name. Let the existing outer loop retain the current input and continue.
3. **BUG-5.F3:** Keep earlier successful intermediates alive across the no-op. A compact-only preset with no graph should report no change and should not create an unnecessary note update or Undo entry.

**BUG-5.4 — E2E and acceptance.** Use a real compact MP3 in both Editor and Browser preset workflows. A later Faster or Graph step must still complete. The log must identify Reduce Size as skipped. Genuine rendering errors must still leave the note unchanged.

**BUG-6 — Sequence automatic rules that share a source field**

**BUG-6.1 — Problem and locations.** [trigger_scheduler.py:64](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/trigger_scheduler.py:64) creates all matching jobs from the same original field snapshot. [trigger_executor.py:39](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/trigger_executor.py:39) later reloads the note for each job. After a first rule replaces the source, the next rule processes the new source, but [trigger_result_application.py:30](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/trigger_result_application.py:30) compares it against the old scheduled filename and rejects the result. Current-token stale completion also remains `running` because completion skips its terminal update at line 69.

**BUG-6.2 — Reproduction.** Configure two enabled rules for the same note type, event, and Audio field: Convert to FLAC, then Graph to a separate Graph field. Schedule them before draining the worker queue. The production scheduler/executor probe reported two jobs; Convert finished as `written`; Graph finished as `skipped: stale trigger completion`; the Graph field stayed empty; persisted states were `clean=succeeded` and `graph=running`. Rendering was stubbed, but scheduling, source checks, note application, and completion were real. Anki's installed collection executor has one worker, matching this serial queue.

**BUG-6.3 — Chosen behavior.** The proposed contract is to run matching rules for one note in configuration order, allowing a later rule to use the output committed by an earlier rule in that same event. The code currently accepts these combinations, but the review found no written order guarantee. Document this choice: Graph → Convert intentionally differs from Convert → Graph. A processing preset remains the right tool when the user needs one atomic multi-step transformation.

**BUG-6.4 — Tests before implementation.** Extend `tests/test_trigger_runner.py` and `tests/test_trigger_completion_guards.py` with a deferred serial task manager. Cover Convert → Graph, Graph → Convert, two transforms on the same field, different source fields, a failed middle rule, source edits outside the sequence, overlapping events, and a later text-only edit. Do not use an immediately executing task manager for the sequencing regression.

1. **BUG-6.F1:** Dispatch one ordered note-level sequence for the selected rules. Read a fresh note before each step and derive that step's job identity from the current approved input.
2. **BUG-6.F2:** Track the original source and exact source replacements committed by this sequence. Accept a changed input only when it matches that owned history. Preserve source and target-HTML conflict checks. Replacing the expected filename with any current filename would hide real conflicts.
3. **BUG-6.F3:** Retain generation checks before work and before note mutation. Stop or supersede remaining work when a newer event takes ownership; old completion must not alter the newer job's state.
4. **BUG-6.F4:** At sequence completion, set the handled-source marker to the last committed source for successful/handled participating rules, separately per source field. Require a matching current token and fingerprint. Preserve each rule's actual output filename. Leave failed, unrun, and superseded rules retryable rather than marking them handled.
5. **BUG-6.F5:** Give a rejected current-token job a terminal status. Token-guarded failure/cancellation can release it while remaining a no-op for an already superseded token. Share this completion rule with BUG-7.

**BUG-6.5 — E2E and acceptance.** Through Settings, create the two rules and add/edit a real note once. Both outputs must appear in the chosen order. A later text-only edit must not rerun completed transforms. Check partial failure and overlapping edits without weakening the existing stale-result protection. Log sequence, rule, and generation identities through the package logger.

**BUG-7 — Recover interrupted automatic processing jobs**

**BUG-7.1 — Problem and locations.** [trigger_state.py:103](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/trigger_state.py:103) treats every saved `running` entry as live when filename and fingerprint match. The JSON survives a process restart; the worker does not. No startup or profile hook reconciles these entries. Users can edit the note again without the rule ever retrying that source.

**BUG-7.2 — Reproduction.** Create a state store, mark `voice.mp3` running, save it, and reload it as a new process would. The executed probe printed `status=running`, `retry unchanged source=False`, and `retry different source=True`. This proves the blocking state decision. A real restart during processing remains an E2E regression to add.

**BUG-7.3 — Tests before implementation.** Extend `tests/test_trigger_state.py` and scheduler tests with a saved running entry but no live worker; a real live duplicate; dispatch failure; terminal callback failure; a superseded callback; and a current-token stale completion. Verify restart recovery does not reset another active job. Also exercise interruption after note application but before completion persistence.

1. **BUG-7.F1:** Track live generation tokens in a process-local registry keyed by collection state path and rule/source key. Reserve before dispatch and release in `finally` after completion or dispatch failure. Pass liveness into the pure scheduling decision. Persisted status alone must not prove a worker exists.
2. **BUG-7.F2:** Treat orphaned running entries as interrupted and eligible for controlled recovery on the next relevant event. Do not reset `running` inside generic `load()`: active workers also load the store. Preserve successful handled entries.
3. **BUG-7.F3:** Keep all state changes token-guarded. Terminal stale results should release the current token while leaving a newer token untouched. This also repairs the stuck completion state exposed by BUG-6.
4. **BUG-7.F4:** Handle the apply/completion crash window. Persist the intended owned output identity before applying a result. On recovery, reconcile as completed if the note already references that exact output; otherwise retry an unchanged input or treat an independently changed source as a new event. Do not blindly apply the transform twice.
5. **BUG-7.F5:** Publish sidecar updates with a temporary sibling file and atomic replacement so worker reads cannot see a partially written JSON document. Keep writes serialized and preserve backward compatibility with older state entries that lack recovery metadata.

**BUG-7.4 — E2E and acceptance.** Use an isolated Anki test profile. Delay a trigger job, terminate that test process, reopen the profile, and cause the matching event again. The job must recover once, become terminal, and preserve original media. A duplicate event while a live worker exists must still schedule no duplicate job. Log recovery and generation identity without silently erasing the successful-state history.

**BUG-8 — Clean up unpublished recordings on every terminal path**

**BUG-8.1 — Problem and locations.** [recorder/service.py:196](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/recorder/service.py:196) takes only the next state from fail/cancel transitions. It discards the `cleanup_unpublished` effect emitted for finalizing/analyzing states in [recorder/model.py:300](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/recorder/model.py:300). The native controller is already disposed. The analysis error callback at [editor_recording.py:286](/Users/iuriikatkov/IdeaProjects/anki-audio-tools/addon/anki_audio_quick_editor/editor_recording.py:286) does not pass the finalized file to its failure handler, and that handler returns immediately for a stale attempt.

**BUG-8.2 — Reproduction.** Finalize a valid recording, then make analysis raise. The probe observed `status=failed`, no published take, and the generated WAV still present. In a second probe, cancel before the failing analysis settles; it observed `status=idle`, no take, and the same orphan file. Repeated failures accumulate unused audio in Anki media.

**BUG-8.3 — Tests before implementation.** Extend `tests/test_editor_recording.py` with ordinary analysis failure, cancel → late failure, cancel → late success, new attempt → old failure, and successful publication. Assert file existence as well as recorder state and busy flags. Existing failure coverage checks state only; the late-cleanup test covers a successful worker only.

1. **BUG-8.F1:** Retain the prior attempt/media ownership when applying a terminal transition. Honor `cleanup_unpublished` through one cleanup helper, using the existing service/adapter boundary.
2. **BUG-8.F2:** Capture finalized media and attempt identity in both worker terminal callbacks. A stale callback must still clean its own unpublished file, while remaining unable to fail or update the newer recording.
3. **BUG-8.F3:** Delete only media owned by the abandoned attempt. Preserve a published take and the original target audio. Apply the same rule to synchronous finalization/persistence failures.
4. **BUG-8.F4:** Make cleanup idempotent. If an analyzer still holds the file open, arrange cleanup when that worker settles on success or failure. Log a cleanup failure instead of silently losing the path and ownership information.

**BUG-8.4 — E2E and acceptance.** Record a valid WAV in an isolated Anki profile, force analysis failure, and verify that no unpublished recording remains. Repeat with cancellation while analysis runs and with a replacement attempt. The published replacement and original target must remain intact. These tests make lifecycle/file claims; add PCM capture only if they also assert emitted-audio behavior.

**VERIFY-1 — Checks performed during this review.** The following existing tests passed through the repository runner, in three scoped invocations. Their success shows that the reported edge cases need additional coverage; it does not invalidate the reproductions.

```sh
python3 scripts/dev.py test tests/test_trigger_state.py tests/test_trigger_runner.py tests/test_trigger_completion_guards.py
python3 scripts/dev.py test tests/test_editor_persistent_undo_integration.py tests/test_editor_recording.py
python3 scripts/dev.py test tests/test_audio_processing_preset_runner.py tests/test_audio_output_policy.py
```

**VERIFY-2 — Review limits.** The review also ran the isolated probes described above. No runtime implementation or tracked regression tests were changed. Full `check`, frontend validation, and real Anki E2E were not run for this review. The two unrelated untracked architecture archive directories that existed at the start were left untouched.

**EXEC-1 — Work order.** Implement BUG-1 first. BUG-2 and BUG-8 can run independently. Handle BUG-3 and BUG-5 together because they share the preset runner; BUG-4 can use a separate output-policy change. Implement BUG-6 and BUG-7 together because they share job identity, dispatch, and completion. Keep each fix tied to its regression and avoid unrelated refactors.

**EXEC-2 — Per-fix process.** First add the failing regression described in its bug section. Implement the smallest change that makes it pass. Run the relevant repository-runner tests and inspect generated media/state, then add the stated E2E scenarios. For playback, follow the addressable-audio contract and verify real PCM. Do not treat fake-media play calls as acoustic validation.

**EXEC-3 — Final gates.** After integrating the fixes, run `python3 scripts/dev.py check`, then `python3 scripts/dev.py test-e2e-parallel`. Use the serial `test-e2e` path when needed to diagnose failures or satisfy the release workflow. Run the Anki API compatibility gate for hook/adapter changes and regenerate/check communication contracts if their schema changes. A fix is not complete until the required QC and E2E gates pass.

**EXEC-4 — Documentation and delivery.** Document the chosen automatic-rule ordering and recovery policy. If implementation changes hooks, schema, or architecture, use the repository's `doc-maintain` workflow and regenerate the architecture archive before updating those descriptions. In each commit, explain why the change matters and its user impact. Record the checks actually run, and explicitly identify any missing full QC or E2E validation.

## Implementation record

**IMPL-1:** The implementation covers BUG-1 through BUG-8. Fresh learner playback cancels practice timers and quiesces the transport. Target Play ignores learner pause/resume state. Practice requests also verify their bound source identity.

**IMPL-2:** Undo entries carry their persistent operation IDs. Ordinary Undo, Redo, and history jumps commit journal changes before consuming memory entries. A journal failure leaves both stacks and the field unchanged. Persistent multi-step Undo now updates its rows in one transaction.

**IMPL-3:** Ordinary preset transforms preserve their input format. MP3 output chooses a supported sample rate. Reduce Size reports an already-compact step as skipped and continues the preset while retaining its current intermediate.

**IMPL-4:** Trigger rules run as one ordered collection task. The sequence accepts only applied predecessor outputs as new inputs. Completion normalizes handled-source names in the same sidecar transaction, preserving each rule's output filename. A live-token registry prevents duplicate active work. Atomic sidecar writes and intended-field checkpoints support recovery of abandoned jobs and already-applied outputs.

**IMPL-5:** RecorderService owns terminal cleanup. Failed and cancelled analysis removes unpublished output; late callbacks retry cleanup. Published paths and the original target remain protected. Tests cover ordinary failure, late success/failure, and cleanup after the editor releases a published take.

**IMPL-6:** Added focused Python regressions for history/journal agreement, partial trigger failure, separate source fields, superseded generations, checkpoint recovery, codec policy, and preset no-op steps. Added real-Anki regressions for history across reopening, ordered trigger rules, high-rate conversion, and preset format/no-op behavior. The learner-handoff E2E captures WebView PCM and checks it with the independent addressable-audio oracle.

**IMPL-7 — QC result:** `python3 scripts/dev.py --verbose check` passed. It ran 1,769 Python tests, 763 frontend tests, and 114 real Anki API checks, plus the configured static, architecture, security, dependency, and quality gates. Python branch coverage reached 85.67% against the 80% requirement. A later fresh-process trigger-reservation regression passed separately. Final test edits also passed lint and whitespace checks.

**IMPL-8 — Coverage limits:** Restart coverage uses a fresh Python process to prove that persisted running jobs lose process-local reservations, plus scheduler tests for checkpoint recovery. It does not terminate and reopen the complete Anki application during a live transform. Recording failure and late-callback cleanup use integration tests with owned files and controlled callbacks. These tests do not reproduce Windows file-handle timing on this macOS host.

**IMPL-9 — E2E result:** The final serial full-suite run completed with 247 passing tests and one failure. All new regression tests passed. The remaining failure was `test_undo_restores_previous_generated_reference`, which timed out waiting for a visualizer track after processing, before reaching Undo. It passed in the preceding full-suite run. The full E2E gate therefore remains unclean. Parallel runs also had startup timeouts and stalled workers, so validation used the serial fallback. Logs are saved at `/tmp/aqe-e2e-accepted.log` and `/tmp/aqe-check-verbose.log` on this host.

**IMPL-10 — Test corrections:** The ordered-trigger E2E now waits for its final FLAC output before checking saved state. The existing transform stress test now accepts at least three repeats, matching its polling predicate for unbounded repeat playback. Previously it failed if a fourth repeat started before the observation returned. All six stress scenarios passed after this correction; audio state and backend-routing assertions remain unchanged.

**IMPL-11 — Focused retry:** All three tests in `e2e/test_editor_undo_redo_workflow.py` passed in isolation after the final full-suite run. The previously failing test passed in 2.55 seconds. This supports an intermittent graph-readiness failure, but does not prove its cause or make the full-suite gate pass. The focused log is `/tmp/aqe-undo-focused-final.log`.
