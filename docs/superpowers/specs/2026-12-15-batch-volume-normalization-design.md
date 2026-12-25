# Normalize volume across selected Anki notes

**Status** Draft for review · 15 December 2026

## Goal

A learner selects cards from several sources. One speaker sounds faint and another sounds loud. The learner wants to review them without touching the volume control between cards.

Add **Normalize volume** to Browser batch operations. Measure each clip separately and apply one constant gain to the whole clip. This keeps the difference between soft and loud syllables within a recording. A fixed target lets the learner process new cards later and get comparable results.

## Proposed scope

- By default, normalize every supported `[sound:...]` marker in every field of the selected notes. Users can limit the run to any subset of fields that contain sound markers. Process each note once even when several selected cards share it.
- Use the current audio, including any previous edits. Save a new file in the configured output format and update the tag on the note. Keep the original file.
- Leave Volume + and Volume − available for manual adjustments. They apply the same step to each clip, so the original loudness gap remains.
- Keep [export normalization](2026-06-22-audio-export-volume-normalization-design.md) unchanged. It affects exported copies only.
- Defer a reference recording, custom targets, presets, automatic processing on import, and an editor button.

## Browser workflow

1. Select cards, open the batch dialog, and choose **Normalize volume**.
2. Scan the selected notes. Show a checkbox for each field that contains a sound marker on at least one selected note. Group fields by note type so users can choose identically named fields independently. Check every box when opening a new run.
3. Offer **Select all** and **Clear all** so users can quickly pick just a few fields. Disable Start when no boxes are checked. If the scan finds no markers, show “No sound markers found in the selected notes.”
4. Show “Normalize every supported clip in the checked fields. This affects all cards that use those fields. Original files stay available.” Show the −16 LUFS target and output format. Hide the single source field, volume step, and target field controls.
5. Use the existing progress and Cancel controls. Finish the current note and stop before the next one when canceled. Keep completed edits in a single Anki undo step.
6. Report written, skipped, and failed notes. Log each clip’s field, filename, gain and any limiting factor, or the reason for skipping or failing. A run with no changes adds no undo step.

For example, **Word** contains one clip, **Examples** contains two, and **Translation** contains only text. The dialog lists Word and Examples with both checked. The default run processes three clips. Checking only Examples processes both example clips and leaves Word untouched.

## Loudness policy

LUFS measures perceived loudness over a clip. dBTP measures true peak, including possible peaks between samples. Use the export target of −16 LUFS and reserve 1.5 dB of peak headroom **before encoding**. Propose a maximum boost of 12 dB to limit how much we raise background noise. These limits can leave some clips quieter than the target.

Measure the audio in its intended output channel layout. Read integrated loudness and true peak from FFmpeg analysis. Apply only constant gain during rendering. Do not compress, trim, add silence to the output, or run the export loudness filter on the result.

```text
requested gain = −16 − measured LUFS
peak allowance = −1.5 − measured dBTP
applied gain   = min(requested gain, peak allowance, +12) dB
```

| Clip | LUFS | dBTP | Gain | Expected result before encoding |
| --- | ---: | ---: | ---: | --- |
| Quiet speaker | −24 | −12 | +8 dB | −16 LUFS |
| Loud speaker | −11 | −1 | −5 dB | −16 LUFS |
| Sharp consonant | −23 | −3 | +1.5 dB | −21.5 LUFS, peak limited |
| Very faint speaker | −36 | −20 | +12 dB | −24 LUFS, boost limited |
| Already close | −16.3 | −5 | 0 dB | Skip and keep the existing file |

- Skip when the absolute applied gain is below 0.5 dB and the input peak meets the ceiling. Report the limiting reason when a limit prevents a useful change. Always correct a peak above the ceiling, even for a small cut.
- For clips shorter than 400 ms, pad the analysis signal with trailing silence to 400 ms. Use the original duration for rendering. Treat this as an estimate and check short words by ear before release.
- Skip silence or a valid analysis with no finite loudness reading. Never turn an undefined reading into maximum gain. Fail the note if FFmpeg fails, returns malformed data, or lacks a usable peak for measurable audio.
- Lossy encoding can move peaks. Check decoded files in the test suite. If a codec causes clipping, adjust headroom before release. The pre-encode ceiling does not guarantee a precise decoded peak.

## Data safety

Inspect every marker in the checked fields. Skip unsupported markers and keep looking for supported clips in the same field. Leave fields without markers alone. Preserve all surrounding HTML, marker order, skipped tags, and unchecked fields. Use the actual filenames returned by the media writer. Never overwrite a shared source, even when it appears in both checked and unchecked fields.

We propose saving all changes to a note together. If any selected clip is missing, corrupt, or fails to render or write, leave every field on that note unchanged, report the failure, and continue with the next note. A skipped clip does not block other edits. Count a note as written if at least one tag changed and skipped if nothing changed and no error occurred. Clean temporary files on every path. Keep generated media needed for undo and redo.

## Tests to write first

### Gain and real audio

- Cover all table rows, the 0.5 dB boundary in both directions, a peak above the ceiling, silence, invalid readings, and failed analysis. Check that order and batch size do not affect gain.
- Create two copies of the same speech sample at different levels, at least 8 LU apart, with enough headroom. Decode both outputs and measure them independently with an EBU R128 meter. Require each within 1 LU of −16 LUFS and the pair within 1 LU of each other. Check the actual files, not just the requested filter.
- Test high peaks, very quiet audio, mixed mono and stereo, WAV and lossy output. Check limited gains against the formula, check for clipping, and verify that relative levels within each clip stay intact. Repeat a run on stable, in-tolerance output and expect no new media.
- Test a 200 ms word, a 400 ms word, long pauses, and digital silence. Verify that analysis padding never reaches the output. Allow for codec delay when comparing duration. Listen to short words and noisy speech before accepting the boost cap and padding policy.

### Browser and integration

- Test the operation contract, localized label, field selection, hidden controls, switching back to manual volume, and a stale or invalid request.
- Verify that all fields with markers start checked, including a field where only the last selected note has audio. Hide text-only fields. Test Select all, Clear all, no markers, and an empty selection.
- In real Anki, run the Word and Examples scenario above with both the default and a subset. Include two note types with the same field name, sibling cards, repeated filenames, an unsupported marker before valid audio, and media shared with an unchecked field or unselected note. Verify one save per changed note, exact HTML, original file hashes, and the loudness of every saved clip.
- Fail the last clip in the second checked field. Verify that both fields retain their original values and the next note succeeds. Check that undo and redo restore all changed fields together.
- Mix valid, silent, already matched, missing, unsupported, and corrupt inputs. Check counts and reasons. Inject a write failure and verify the field and temporary files.
- Cancel after one completed edit. Verify remaining notes, undo, and redo. Repeat with an all-skipped run and check that the prior undo entry stays intact.
- Run existing manual volume and ZIP and combined MP3 export tests to guard their behavior.

## Implementation order

1. Add the failing cases above. Start with the gain table and real FFmpeg fixtures. Confirm that the managed runtime supports the analysis on each release platform.
2. Define `normalize_volume` in [shared operations](../../../addon/anki_audio_quick_editor/audio_operations.py). Keep measurement parsing and gain calculation independent of Anki. Enumerate all selected markers before the usual single-field lookup. Collect replacements by marker position and save the changed fields together. Route each clip through a dedicated renderer in [batch processing](../../../addon/anki_audio_quick_editor/batch_operation_processing.py). Reuse existing codec, temporary file, and error handling helpers.
3. Update [communication contracts](../../../contracts/communication.schema.json) to carry explicit note type and field pairs for normalization. Follow the [export field selection pattern](../../../addon/anki_audio_quick_editor/browser_audio_export_state.py). Reject empty or unknown selections in Python. Never expand an invalid request to all fields. Regenerate bindings. Add the localized operation to the [Browser UI](../../../settings_ui/src/batch/). Log progress and outcomes through the existing frontend and Python loggers. Keep the export checkbox independent.
4. Update the [operation parity guide](../../../EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md) and user help. Run `python3 scripts/dev.py check` and `python3 scripts/dev.py test-e2e-parallel`. Review the listening results before release.

## Decisions to review

- Should the first release use the fixed export target, or should learners choose a reference clip?
- Do the short-word samples sound consistent with longer phrases? If padding makes them too loud, skip those clips with a clear reason until we have a better estimate.
