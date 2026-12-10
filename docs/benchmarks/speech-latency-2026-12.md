# Speech latency: where TalkBack Lite's extra ~100 ms goes

Issue #13. Run on 2026-12-10 on the same emulator as #11 ([`emulator-2026-12.md`](emulator-2026-12.md)), keyboard navigation only (Tab / Shift+Tab in Settings). Raw data: [`emulator/raw/speech-latency/`](emulator/raw/speech-latency/).

## Summary

**On keyboard navigation, TalkBack Lite speaks every focus change twice, and the second request flushes the first.** That accounts for the whole gap to Valyria.

1. The app moves input focus and sends `TYPE_VIEW_FOCUSED`. TalkBack speaks its text right away (`EventTypeViewFocusedFeedbackRule`), for example "Network & internet, Mobile, Wi‑Fi, hotspot".
2. TalkBack then syncs accessibility focus to the same node (`InputFocusInterpreter` → `ACTION_ACCESSIBILITY_FOCUS`). The app answers with `TYPE_VIEW_ACCESSIBILITY_FOCUSED`, and about 25 ms after the first request TalkBack speaks the full description ("…, 4 of 26") with a queue flush.
3. The TTS engine drops the utterance it had started and synthesizes the new one. From the last request to audio takes 224 ms, against 126 ms when there is only one request.

Valyria starts speaking within a few ms of what a single, early request gives (E4 below), so it most likely speaks once. Its code is closed, so this is inferred from timing.

Median key-to-speech, keyboard, emulator (`input` return to TTS audio start, the #11 metric):

| Point, median ms from `input` returning | Lite (release, logging build) | Valyria | Lite, speak once (E4) | Part of the Valyria–Lite gap |
|---|---|---|---|---|
| TalkBack receives `TYPE_VIEW_FOCUSED` (before TalkBack: framework delivery) | 26 | not measurable (same OS path) | 28 | ~0 (same framework path; estimated) |
| 1st speech request | 60 | not measurable | 63 | — |
| Last speech request | 85 (2nd request, flush) | not measurable | 63 (only request) | **22** (waiting for the second request) |
| Last request → TTS audio start | 224 | not measurable | 126 | **98** (≈82 flush and restart, ≈16 longer text) |
| **Total: TTS audio start** | **314** (p90 403) | **201** (p90 289) | **189** (p90 262) | **113** |

- Lite is `lite-latlog` and `lite-latlog-b` together (the experiments' control). Medians of stages don't add up exactly to the total median: 85 + 224 = 309 for Lite, 63 + 126 = 189 for E4.
- The unmodified release build gives 305 / 387 ms, the same within noise.
- **Unexplained:** none measurable. The two causes account for 120 ms of a 113 ms gap; E4 comes out 6–12 ms faster than Valyria, which is within run-to-run noise (±10 ms between sessions).
- **No fixed delay sits on the focus-speech path inside TalkBack:** every step's minimum is 1–5 ms (below). The ~25 ms between the two requests is the framework round trip of the second event, not a timer.
- **This is keyboard-only.** Touch exploration sends no `TYPE_VIEW_FOCUSED`, so touch takes a single speech request and the cause above doesn't apply. Whether Lite is slower on touch is still open: #14.

Candidate changes, ranked:

| # | Change | Expected gain (median) | How known | Risk | Follow-up |
|---|---|---|---|---|---|
| C1 | Speak each keyboard focus change once (mute the synced accessibility-focus feedback, or skip the input-focus speech when focus will be synced) | −125 ms (E4: 314 → 189); −88 ms keeping the full description (E1: 314 → 226) | measured | Medium. E4 as built drops the list position and the focus earcon of the synced event; E1 can go silent when focus is not synced. Keyboard only. | #15 |
| C9 | Pre-synthesize on-screen items with the existing speech cache (today IME keys only) | up to ~100 ms, touch and keyboard | estimated | High: memory and CPU on the 1 GB phone, stale text | #16 |
| C2 | Turn off "list and grid position" speech (`pref_speak_container_element_positions`) | −26 ms (E2: 309 → 283) | measured | Loses "N of M"; a user preference, no code needed | Rejected as a code change: it's an existing setting (see Settings) |
| C3 | Turn off earcons (sound feedback) | none (E3: 298 vs 309, within noise) | measured | Loses the first audible cue, which comes ~80 ms after the key | Rejected: no gain |
| C4 | Turn off usage hints | none on speech start | code reading: hints wait `ProcessorAccessibilityHints.DELAY_HINT` = 400 ms after the item and are a separate utterance | — | Rejected: not on the path |
| C5 | Turn off audio ducking (`requestAudioFocus` per speech start) | < 5 ms | estimated: one binder call in `SpeechControllerImpl.handleSpeechStarting`, same as 8.1 | Media keeps full volume over speech | Rejected: too small |
| C6 | Skip the automatic image-caption check per accessibility-focus event | < 2 ms | estimated: the whole handling of that event is 5–7 ms (Performance `STAGE_INLINE_HANDLING`) | Loses automatic OCR of unlabelled images | Rejected: too small |
| C7 | Touch features (service double-tap, multi-finger, two-finger passthrough) | see Touch path | estimated | — | Measured in #14 |

## Method

### Emulator and builds

Same AVD and host as #11 (`bench1g`: 2 cores, guest capped at 1 GB with `kernel.parameters=mem=1024M`; see [`emulator-2026-12.md`](emulator-2026-12.md)), cold boot, headless, Google TTS.

| Label | App | Build |
|---|---|---|
| `valyria`, `valyria-b` | Valyria 2.22.11.17 | closed APK, same as #11 (`valyria` = session 1, `valyria-b` = session 2) |
| `lite-release` | TalkBack Lite | release build of `master` at `9a715ee` (unmodified) |
| `lite-latlog`, `lite-latlog-b` | TalkBack Lite | release build of `9a715ee` plus throwaway latency logging and Performance stats on by default (the control for the experiments; `-b` = session 2) |
| `exp-e1` … `exp-e4` | TalkBack Lite | `lite-latlog` plus one change each (see Experiments) |
| `lite-debug-perf` | TalkBack Lite | debug build of `9a715ee` (unmodified), Performance stats turned on with `perfprefs.sh` |

Throwaway code lived on local branches (`exp-13-*`) in a separate worktree and was not pushed. Release builds are signed with the same local key, so they were installed over each other with `adb install -r -g` and kept the finished tutorial.

**The issue planned a debug build; release builds were used instead.** The debug build is not usable on this 1 GB guest. Its PSS + swap is 145 MB against 35 MB for release; in run 2 the system stalled (20 of 25 keys got no speech, framework latency up to 3.9 s). The good runs are also ~55 ms slower per key than release (358 vs 305 ms). So the breakdown comes from release builds. TalkBack's own Performance stats were still collected, by turning them on by default in the logging build, plus the debug runs below.

### Sessions

Two emulator sessions, each running `bench.sh` with 3 runs of 25 keys per label (the #11 method: enable, rest, open Settings, Tab ×20 and Shift+Tab ×5, 2.5 s apart).

- Session 1: `valyria`, `lite-release`, `lite-latlog`. Before that, `lite-debug-perf` in the same boot.
- Session 2: `valyria-b`, `exp-e1`, `exp-e2`, `exp-e3`, `exp-e4`, `lite-latlog-b` (control at the end, to check for drift).

Valyria's session-1 run 1 was broken: 12 of 25 keys silent, the rest 0.5–2.4 s late. That is why Valyria was measured again in session 2. Valyria numbers in this report use its clean runs (`valyria` runs 2–3 and `valyria-b` runs 1–3): 201 / 289 ms over 115 keys. `valyria-b` alone gives 195 / 294 ms.

### Instruments

- **End to end:** unchanged from #11. TTS `AudioTrack` start (`event:started` of a `com.google.android.tts` player in `dumpsys audio`) minus the key timestamp, which is taken after `input` returns. `analyze.py` computes it.
- **TalkBack's Performance stats** (`utils/.../Performance.java`): cleared before the session and dumped after it with `dumpsys activity service <TalkBack> clear_perf_metrics` / `perf_metrics` (`bench.sh` with `PERF_SERVICE`). On the debug build the preference is set over `run-as` (`perfprefs.sh`). In the logging build its default is true.
- **Per-key timeline** (logging build): `Log.i("TBLAT", …)` lines with the uptime clock, at these points:
  - `onKeyEvent` in and out.
  - `onAccessibilityEvent` in (type, event time) and out.
  - `ACTION_ACCESSIBILITY_FOCUS` sent and returned (`FocusManagerInternal`).
  - `FailoverTextToSpeech.speak` in and out (utterance id, text, flush), and the TTS `onStart` / first audio callbacks.

  `bench.sh` saves them with `LOGCAT_TAGS="TBLAT:I"`. `breakdown.py` joins them with the key timestamps and `dumpsys audio`. Event times are uptime, mapped to the wall clock through each log line's uptime and epoch.
- **Perfetto:** not needed; the logs resolved every stage to a few ms.
- **Earcons:** a SoundPool player's `event:started` in `dumpsys audio` (the first sound after the key).

### Caveat checks

**1. Key timestamp offset.** `nav.sh` now also records the time before `input` runs (field 5). On this image, `input keyevent` takes 20–23 ms median from start to return (p90 38–57 ms) for Lite, and 21–27 ms for Valyria, so it is the same for both apps. The app emits `TYPE_VIEW_FOCUSED` a median 7–8 ms *before* `input` returns (14 ms after it starts). So the #11 timestamp is late by ~8 ms, and the real key-to-speech time is ~8–15 ms longer than reported, equally for all apps. TalkBack's `onKeyEvent` never saw these keys (no `key_in` line in any run): keys injected by `input` don't go through the accessibility key filter on this build. On a real keyboard they would, and that hop isn't measured here.

**2. Spoken text.** From the logging build, for the same Settings items (run 1 of `lite-latlog`; all runs are the same):

| Key | Lite, 1st request (`TYPE_VIEW_FOCUSED`) | Lite, 2nd request (`TYPE_VIEW_ACCESSIBILITY_FOCUSED`, flushes the 1st) |
|---|---|---|
| 3 | Google, Services & preferences | Google, Services & preferences, 2 of 26, In list, 26 items |
| 4 | Network & internet, Mobile, Wi‑Fi, hotspot | Network & internet, Mobile, Wi‑Fi, hotspot, 4 of 26 |
| 5 | Connected devices, Bluetooth, pairing | Connected devices, Bluetooth, pairing, 5 of 26 |
| 13 | Battery, 100% | Battery, 100%, 15 of 26 |
| 19 | Digital Wellbeing & parental controls, Screen time, app timers, bedtime schedules | …, 22 of 26 |

Valyria's text can't be logged: it logs no speech, its developer settings are not exported, and `uiautomator` suspends accessibility services. The TTS player's start-to-stop time is a weak proxy: about 2.2–2.5 s for every item whatever its length, so a fixed tail dominates it. The one short item separates them, though. For "Battery, 100%", Valyria plays for 2,173 ms; the Lite build that speaks it without the position (E4) plays for 2,182 ms, and the one with ", 15 of 26" (E1) for 2,431 ms. So Valyria most likely speaks the item without the list position, like Lite's first request.

How much text length costs: over all Lite keys, last request → audio start rises 1.5 ms per character (r = 0.47; 121 ms median under 40 characters, 246 ms over 70). The position suffix (~10 characters) is worth ~15 ms by that slope, and E2 measured −26 ms. Text explains ~16 ms of the gap; the flush explains the rest of the TTS part (E1 keeps the long text and still saves 82 ms there).

## Results

### End to end, all labels

`python3 analyze.py raw/speech-latency <labels>`, from `docs/benchmarks/emulator/`:

| App | Run | Key to speech, median (ms) | Keys with no speech |
|---|---|---|---|
| valyria | 1 | 593 (broken run, excluded) | 12/25 |
| valyria | 2 | 206 | 2/25 |
| valyria | 3 | 198 | 2/25 |
| valyria-b | 1 | 193 | 2/25 |
| valyria-b | 2 | 193 | 2/25 |
| valyria-b | 3 | 201 | 2/25 |
| lite-release | 1 | 317 | 1/25 |
| lite-release | 2 | 311 | 1/25 |
| lite-release | 3 | 296 | 1/25 |
| lite-latlog | 1 | 323 | 1/25 |
| lite-latlog | 2 | 310 | 1/25 |
| lite-latlog | 3 | 295 | 1/25 |
| lite-latlog-b | 1 | 329 | 1/25 |
| lite-latlog-b | 2 | 306 | 1/25 |
| lite-latlog-b | 3 | 322 | 1/25 |
| lite-debug-perf | 1 | 364 | 1/25 |
| lite-debug-perf | 2 | 107 (system stalled, excluded) | 20/25 |
| lite-debug-perf | 3 | 368 | 3/25 |

| App | Median (ms) | p90 (ms) |
|---|---|---|
| valyria (all 3 runs) | 206 | 760 |
| valyria-b | 195 | 294 |
| lite-release | 305 | 387 |
| lite-latlog | 309 | 386 |
| lite-latlog-b | 319 | 420 |
| lite-debug-perf (all 3 runs) | 358 | 1173 |

The re-run matches #11 (Valyria 202 / 269, Lite 302 / 422 ms).

### Per-stage breakdown (logging build, 6 runs, 144 keys)

`python3 breakdown.py raw/speech-latency lite-latlog lite-latlog-b`. Times are from `input` returning, median / p90:

| Point (ms from `input` returning) | lite-latlog | lite-latlog-b |
|---|---|---|
| App emits `TYPE_VIEW_FOCUSED` | −7 | −8 |
| TalkBack receives it | 26 / 37 | 27 / 38 |
| TalkBack sends `ACTION_ACCESSIBILITY_FOCUS` | +4 after receiving (min 1) | +4 |
| … and it returns | +1 (p90 4–6) | +1 |
| 1st speech request (`TYPE_VIEW_FOCUSED` text) | 62 / 90 | 58 / 91 |
| TalkBack receives `TYPE_VIEW_ACCESSIBILITY_FOCUSED` | 38 / 53 after the app emits it | 36 / 50 |
| 2nd speech request (full description, flush) | 87 / 133 | 83 / 130 |
| `tts.speak()` returns | +3 (p90 7) | +3 |
| TTS `AudioTrack` starts | 309 / 386 | 319 / 420 |
| Earcon starts | 86 / 123 | 81 / 123 |

Stage durations, median / p90 (ms):

| Stage | lite-latlog | lite-latlog-b |
|---|---|---|
| A. Before TalkBack (`input` return → `TYPE_VIEW_FOCUSED` received) | 26 / 37 | 27 / 38 |
| Framework delivery of `TYPE_VIEW_FOCUSED` (emitted → received) | 33 / 44 | 34 / 44 |
| B. Inside TalkBack, `TYPE_VIEW_FOCUSED` received → 1st request | 33 / 55 | 31 / 57 |
| 1st → 2nd request | 25 / 55 | 24 / 50 |
| C. Last request → TTS audio start | 213 / 297 | 235 / 315 |
| C'. 1st request → TTS audio start | 247 / 326 | 265 / 335 |

Speech requests per spoken key: 2 for 69 of 72 keys in each label (the first item, "Search Settings", only gets one).

### TalkBack Performance stats

Release logging build (`breakdown.py --perf raw/speech-latency lite-latlog`), per run: count, median / p90 in ms. Each stage is measured from when TalkBack received *that* event, so stages of different events don't add up.

| Label - stage | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| `TYPE_VIEW_FOCUSED` - `STAGE_FRAMEWORK` (event time → received) | 25, 36 / 44 | 25, 33 / 45 | 25, 31 / 44 |
| `TYPE_VIEW_FOCUSED` - `STAGE_INLINE_HANDLING` | 25, 30 / 52 | 25, 32 / 52 | 25, 31 / 52 |
| `TYPE_VIEW_FOCUSED` - `STAGE_FEEDBACK_COMPOSED` | 24, 32 / 57 | 24, 33 / 53 | 24, 33 / 54 |
| `TYPE_VIEW_FOCUSED` - `STAGE_FEEDBACK_QUEUED` | 24, 32 / 59 | 24, 33 / 54 | 24, 33 / 55 |
| `TYPE_VIEW_FOCUSED` - `STAGE_ACTION_PERFORMED` (focus action) | 23, 6 / 16 | 23, 5 / 13 | 23, 6 / 10 |
| `TYPE_VIEW_ACCESSIBILITY_FOCUSED` - `STAGE_FRAMEWORK` | 48, 44 / 68 | 48, 43 / 75 | 48, 44 / 83 |
| `TYPE_VIEW_ACCESSIBILITY_FOCUSED` - `STAGE_INLINE_HANDLING` | 24, 5 / 25 | 24, 6 / 27 | 24, 7 / 35 |
| `TYPE_VIEW_ACCESSIBILITY_FOCUSED` - `STAGE_FEEDBACK_QUEUED` | 24, 7 / 42 | 24, 7 / 40 | 24, 6 / 15 |
| `TYPE_VIEW_ACCESSIBILITY_FOCUSED` - `STAGE_FEEDBACK_HEARD` | 24, 207 / 265 | 24, 191 / 287 | 24, 188 / 273 |
| `TYPE_VIEW_ACCESSIBILITY_FOCUSED` - queued → heard | 24, 187 / 229 | 24, 171 / 282 | 24, 177 / 245 |

They agree with the logs: TalkBack's own work per event is 5–33 ms. "Heard" is TalkBack's TTS `onStart` / audio callback, 20–50 ms before the `AudioTrack` start that `dumpsys audio` shows. The class comment calls `STAGE_FEEDBACK_HEARD` inaccurate, and it is: it pairs the event with whichever utterance it queued first.

Debug build (`lite-debug-perf`), runs 1 and 3 (run 2 stalled): `TYPE_VIEW_FOCUSED` framework 39–41 ms, inline handling 40–45 ms, queued 42–47 ms; `TYPE_VIEW_ACCESSIBILITY_FOCUSED` framework 51–57 ms, queued → heard 216–219 ms. Same shape as release, every TalkBack stage ~10 ms slower.

### No fixed delay on the focus-speech path

Measured over the keys of `lite-latlog`, `exp-e1` and `exp-e4`:

| Step | Min | Median |
|---|---|---|
| `TYPE_VIEW_FOCUSED` received → focus action sent | 1 | 4 |
| `ACTION_ACCESSIBILITY_FOCUS` round trip | 1 or less | 1–2 |
| `TYPE_VIEW_FOCUSED` emitted → received (framework) | 5 | 33–35 |
| `TYPE_VIEW_ACCESSIBILITY_FOCUSED` emitted → received (framework) | ~22 | 33–38 |
| Speech request → `tts.speak()` returned | — | 3 |

Inside TalkBack nothing waits on a timer: every step can take 1–5 ms, and the 1st and 2nd requests are separated by the framework's delivery of the second event, not by a delay. This confirms the grep in the issue (`Feedback.delayMs()` = 0 for focus speech). The framework's delivery (~33 ms per event, no hard floor) is outside TalkBack and the same OS path serves Valyria.

## Code comparison: 16.2 vs 8.1

TalkBack 8.1 is `google/talkback` commit `f716fcd` (2020-02-11), the closest public base to Valyria (a 7.x clone). Path for a Tab press, step by step:

| Step | 8.1 | 16.2 |
|---|---|---|
| Key filter | `TalkBackService.onKeyEvent` → key listeners | `onKeyEvent` → `onKeyEventInternal`: Performance tracking, `Interpretation.Key` into the pipeline, then key listeners. Stops speech only for physical, non-virtual keys and (with `enableOnlyCtrlToStopSpeech`) only on Ctrl. Not reached by `input`-injected keys here. |
| Event entry | `onAccessibilityEvent` → `AccessibilityEventProcessor` (2 lines) | the same, plus per-event touch-interaction bookkeeping, `enforceDiagnosisModeLogging()` (a preference read) and the diagnostic overlay hook (returns early when off). Both register 16 event listeners. |
| Input focus → accessibility focus | `InputFocusInterpreter` → `AccessibilityFocusManager.onViewTargeted` → `targetedNode.refresh()` + `Feedback.focus` (`FOCUS_SYNCHRONIZATION`) | `InputFocusInterpreter` → `AccessibilityFocusInterpreter.onViewTargeted` → `Interpretation.InputFocus` → `Mappers` (`refresh()`, `FOCUS_SYNCHRONIZATION`) → `FocusManagerInternal` → `ACTION_ACCESSIBILITY_FOCUS`. Same two hops through the app. Measured: 4 ms + 1 ms. |
| Speech on `TYPE_VIEW_FOCUSED` | compositor JSON rule `"TYPE_VIEW_FOCUSED": {"ttsOutput": "%event_description"}` | `EventTypeViewFocusedFeedbackRule`: event text, except on TV and Wear, where it returns "" because accessibility focus is synced. |
| Speech on `TYPE_VIEW_ACCESSIBILITY_FOCUSED` | compositor JSON (rules evaluated by a parse tree) | Java feedback rules; `AccessibilityFocusInterpreter.interpret` also runs the automatic image-caption check (`ImageCaptioner.needAutomaticCaptioning`) per event. Measured handling: 5–7 ms. |
| Speech controller | `SpeechControllerImpl`: `handleSpeechStarting` (observers, `getActiveRecordingConfigurations`, `requestAudioFocus`) | the same code |
| TTS call | `FailoverTextToSpeech.speak`: `ensureQueueFlush()` (an empty `QUEUE_FLUSH`, only on API 23) then `SPEECH_FLUSH_ALL` for every utterance | `ensureQueueFlush()` (API 23 only, so not on Android 16), then `SPEECH_FLUSH_ALL` or `QUEUE_ADD` by `flushGlobalTtsQueue`. Adds `speakWithCacheOrTts`: the speech cache path, which only holds IME keys (`SpeechCacheController`), so Settings items always go to the TTS engine. |
| Latency instrumentation | `Performance` | `Performance` with more stages, `LatencyTracker`s, `PrimesController` (an empty stub in this drop) |

What 16.2 adds on this path is small per event (a few ms in total). The structural problem, speaking on both input focus and the synced accessibility focus, is in 8.1's rules too. Valyria's timing says it speaks once. Why can't be checked in closed code: 7.x may have deduplicated the two events, or not spoken on `TYPE_VIEW_FOCUSED`.

Gemini, image captioning, icon detection and `uiunderstanding`, per focus event:
- **Gemini** (`GeminiActor`) runs only on a user request (describe image).
- **Image captioning:** the automatic check above runs on every accessibility-focus event, but it only takes a screenshot for unlabelled images when a caption feature is on. No Settings item qualifies.
- **Icon detection** is an empty stand-in (`IconAnnotationsDetectorFactory` returns null).
- **`uiunderstanding`** has no code in this drop (only `build.gradle` and a manifest).

None runs per focus in this benchmark beyond the cheap check.

## Experiments

All four are the `lite-latlog` build plus one change, measured in session 2 against `lite-latlog` + `lite-latlog-b` (control: 314 / 403 ms over 144 keys). Branches `exp-13-e1` … `exp-13-e4`, local only.

### E1: no speech on `TYPE_VIEW_FOCUSED`

- Change: `EventTypeViewFocusedFeedbackRule.getTtsOutput` returns "" on phone too (the existing TV/Wear branch), one line.
- Result: **226 / 438 ms** (runs 264, 212, 209). One speech request per key. The request comes later, at 77 ms, because TalkBack now waits for `TYPE_VIEW_ACCESSIBILITY_FOCUSED`. But TTS starts 142 ms after it instead of 224, because nothing is flushed. Gain −88 ms median. The p90 is worse because run 1 was slow (first run after install).
- What the user hears: the full description with the position, once.

### E2: list and grid positions off

- Change: `pref_speak_container_element_positions_default` = false.
- Result: **283 / 387 ms** (runs 295, 282, 285). Still two requests; the second is ~10 characters shorter. Gain −26 ms.

### E3: earcons off

- Change: `pref_soundback_default` = false.
- Result: **298 / 380 ms** (runs 295, 301, 299). No earcon players in `dumpsys audio`. −16 ms against the control, but the control's own runs span 295–329 ms; no clear gain.

### E4: speak once, from input focus

- Change: in `Mappers`, the `FocusActionInfo` for `Interpretation.InputFocus` gets `setForceMuteFeedback(true)`, so the synced accessibility-focus event speaks nothing. One line.
- Result: **189 / 262 ms** (runs 181, 188, 190). One request at 63 ms, TTS audio 126 ms later. Gain −125 ms, on par with Valyria (201 / 289; 195 / 294 in the same session).
- What the user hears: the item's text without "N of M", like Valyria. The focus earcon is muted too: earcons in only 36 of 72 keys, those whose event had no source node.

## Touch path (code reading) and settings

The keyboard benchmark doesn't exercise touch. From TalkBack 16.2's code and AOSP's touch explorer (`services/accessibility/.../gestures/TouchExplorer.java`, `GestureManifold.java`, `MotionEventInjector.java`, read on `main`):

- **Common to both apps:** with touch exploration, the framework holds the first hover enter for `ViewConfiguration.getDoubleTapTimeout()` (300 ms by default) unless a gesture or a passthrough region decides earlier. That wait is the same for Valyria and Lite.
- **Service-handled double-tap** (`FLAG_SERVICE_HANDLES_DOUBLE_TAP`, on at runtime here; `SelectorController` requests it):
  - The framework reports gesture start at the first tap and sends the completed double-tap to TalkBack (`onGesture`) instead of clicking the focused node itself. TalkBack then sends `ACTION_CLICK` through its pipeline.
  - Cost per double-tap: one extra delivery to TalkBack and one action round trip. From the measured equivalents (event delivery ~33 ms, focus action 1–5 ms, handling 4 ms): **~5–40 ms per double-tap on the emulator**, nothing for single-finger exploration.
  - The double-tap window itself doesn't change.
- **Multi-finger gestures** (`FLAG_REQUEST_MULTI_FINGER_GESTURES`): adds 2-, 3- and 4-finger tap, tap-and-hold and swipe matchers. `GestureManifold` runs them on every motion event, single-finger touches included. They add no timeout before touch exploration: the 300 ms wait above is the same. Cost: matcher CPU in `system_server` per motion event, **estimated < 1 ms per touch**. A multi-finger matcher that starts a gesture cancels the pending hover enter, but only for multi-finger input.
- **Two-finger passthrough** (`FLAG_REQUEST_2_FINGER_PASSTHROUGH`): only for two-finger touches. The touch explorer waits until each finger has moved 2 × touch slop before passing the touch to the app (distance, not time; without the flag it decides after the first move beyond the double-tap slop). Cost: **0 for one finger; the start of a two-finger scroll is delayed by the time to cover 2 × slop, estimated 10–50 ms** depending on finger speed.
- **`MotionEventInjector`:** installed when a service can inject gestures (Lite can, Valyria can't). It sits in front of the touch explorer for every real touch, but only forwards the event with an extra policy flag. **Estimated < 0.1 ms per touch.** It generates events only for a service's `dispatchGesture`.
- On touch, `TYPE_VIEW_FOCUSED` normally isn't sent, so the double speech above doesn't happen. The keyboard gap therefore says nothing about touch. Measuring touch is #14.

Settings that change speech start without code (each measured or checked above):

| Setting (TalkBack settings) | Effect on speech start | How known |
|---|---|---|
| Speak list and grid position (`pref_speak_container_element_positions`) | −26 ms when off (shorter text) | measured, E2 |
| Sound feedback / earcons (`pref_soundback`) | none | measured, E3 |
| Usage hints (`pref_a11y_hints`) | none: hints come 400 ms after the item, as a separate utterance | code |
| Audio ducking (`pref_use_audio_focus`) | < 5 ms (one `requestAudioFocus` call) | code, estimated |
| Verbosity presets | through text length only: ~1.5 ms per character spoken before the first pause | measured slope |
| Speech rate | changes how long speech lasts, not when it starts (out of scope) | — |

## Reproducing

From `docs/benchmarks/emulator/`, with the #11 setup (AVD `bench1g`, emulator booted with `-no-window -no-snapshot`):

1. Build Lite (release, signed, so later builds install over it): `gradle assemblePhoneRelease` in WSL. Install with `adb install -g`. Enable it once and finish the tutorial with the keyboard: Tab to "Finish", Enter, Tab twice to the dialog's "Finish", Enter. After an uninstall, the first `settings put secure enabled_accessibility_services …` can be dropped; set it again if `dumpsys accessibility` shows no bound service.
2. End to end, any build: `ADB=<adb> OUT_DIR=out bash bench.sh <label> com.android.talkback com.android.talkback/com.google.android.marvin.talkback.TalkBackService 3`, then `python3 analyze.py out <label>`.
3. Performance stats: on a debug build run `ADB=<adb> bash perfprefs.sh` first (it also skips the tutorial). Then add `PERF_SERVICE=com.android.talkback/com.google.android.marvin.talkback.TalkBackService` to the `bench.sh` command, and read the results with `python3 breakdown.py --perf out <label>`. The debug build doesn't fit the 1 GB guest well (see Method).
4. Per-key breakdown: needs a build with `TBLAT` logging, at the points listed in Method (throwaway, not in the repo). Run `bench.sh` with `LOGCAT_TAGS="TBLAT:I"`, then `python3 breakdown.py out <label>` (stage table) or `--keys` (one line per key with its text).
5. This report's numbers: `python3 analyze.py raw/speech-latency valyria valyria-b lite-release lite-latlog lite-latlog-b exp-e1 exp-e2 exp-e3 exp-e4 lite-debug-perf` and `python3 breakdown.py raw/speech-latency valyria-b lite-latlog lite-latlog-b exp-e1 exp-e2 exp-e3 exp-e4`.

Raw files per run, in `raw/speech-latency/<label>/`:
- From #11: `rN.txt`, `rN_proc.txt`, `rN_gestures.txt` (now with the pre-`input` time in field 5).
- `rN_start_audio.txt` and `rN_audio_*.txt`: `dumpsys audio`, trimmed to its playback-event lines (those with `piid`), the only lines the parsers read.
- `rN_perf.txt`: Performance stats, where collected.
- `rN_logcat.txt`: `TBLAT` lines, where collected.
- Dropped: the meminfo dumps (memory is out of scope here; #11 covers it).
