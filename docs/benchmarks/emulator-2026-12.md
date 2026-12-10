# Emulator benchmark: Valyria vs TalkBack 16.2 vs TalkBack Lite

Issue #11. Run on 2026-12-10, before the real-phone test in #6.

## Summary

| | Valyria 2.22.11.17 | TalkBack 16.2 (stock) | TalkBack Lite |
|---|---|---|---|
| APK size | 9.4 MB | 55.4 MB | **6.3 MB** |
| Installed code (APK + extracted libs) | 10.4 MB | 52.8 MB | **6.1 MB** |
| Memory at rest, PSS + swap (median) | 33.6 MB | 38.4 MB | **29.5 MB** |
| Memory after navigation, PSS + swap (median) | 34.6 MB | 36.0 MB | **32.4 MB** |
| CPU time per 25-key session (median) | **0.95 s** | 1.04 s | 1.06 s |
| Key press to speech start, median / p90 | **202 / 269 ms** | 305 / 405 ms | 302 / 422 ms |
| Enable to process start (median) | 0.08 s | 0.06 s | 0.09 s |
| Enable to first speech (median, noisy) | 2.24 s | 2.18 s | 1.39 s |

Takeaways:
- **Memory:** Lite uses the least memory: about 10% less than stock 16.2 and 6% less than Valyria after the session. After the session it is below stock in every run; at rest the runs overlap more (per-run numbers below). Memory is the most comparable number between the emulator and the phone.
- **Size:** Lite is the smallest on disk by far: 8.7x smaller than stock and 1.5x smaller than Valyria.
- **Speech latency:** Valyria starts speaking about 100 ms sooner after each key press (about 200 ms vs 300 ms). Lite and stock are the same, so the cuts so far (languages, braille, Google links) didn't touch the speech path. This gap probably explains most of why Valyria "feels faster" on the phone, where it will be several times larger in absolute terms. It's the obvious target for later work: TalkBack 16's event pipeline between the focus event and the speech request.
- **CPU:** all three are within 10%; Valyria is slightly lower.
- **Startup:** the process starts within 0.1 s for all three. Time to first speech (1.3 to 3.8 s) mostly depends on TTS warm-up and how busy the 1 GB system is, so the spread is too wide to rank them.

**Caveat:** the emulator's CPU (Intel i5-14400 host, 2 virtual cores) is far faster than the phone's. Read times as relative differences, not as what the phone will show.

## Method

### Emulator

| Setting | Value |
|---|---|
| Emulator | Android Emulator 37.3.10 on Windows 11, WHPX acceleration |
| System image | `system-images;android-36;google_apis_playstore;x86_64` (rev 7), build `BE2A.250530.026.D1` |
| RAM | **1 GB.** The emulator forces at least 2,560 MB for this image (`Increasing RAM size to 2560MB`), so the guest kernel is capped with `kernel.parameters=mem=1024M` in the AVD's `config.ini`. Android sees `MemTotal: 988796 kB`. |
| Low-RAM fallbacks | Not needed: it boots and runs at 1 GB. `ro.config.low_ram` is not set. |
| CPU | 2 cores (`hw.cpu.ncore=2`) |
| Screen | 720 x 1440, 320 dpi |
| TTS | Google Speech Services `20241125.02_p2` (preinstalled), system locale en-US |
| Boot | Cold boot, no snapshot, headless (`-no-window`) |

The system is under real memory pressure at 1 GB: right after boot `MemAvailable` was about 260 MB, and System UI showed a "not responding" dialog once. The screen readers' memory is partly swapped out (zram), which is why the tables count PSS plus swap PSS (the `TOTAL PSS` of `dumpsys meminfo` on Android 16).

### APKs

| App | File | SHA-256 | Package | ABI used on the emulator |
|---|---|---|---|---|
| Valyria 2.22.11.17 | `Valyria Screen Reader.apk` | `24256370...6726` | `com.ar.android.accessibility.valyria` | x86_64 (it ships x86_64 libs) |
| TalkBack 16.2 stock | `talkback-phone-release.apk` | `9662c4be...0a60` | `com.android.talkback` | arm64-v8a (Java runs natively; native libs through ARM translation) |
| TalkBack Lite | `talkback-lite-issue4-no-help-feedback-es-release.apk` | `83884416...1e70` | `com.android.talkback` | arm64-v8a (same) |

- Stock is the release build from #1 (`b500fbb`): upstream `229212f` code with only the release build setup (R8 on libraries, resource shrinking, the same local signing). So it is comparable to Lite's release build.
- Lite is the release build of current `master` (`54d27cf`, after #4).
- Stock and Lite have the same app ID, so they were measured one after the other. Order: Lite, then Valyria, then stock.
- All installed with `adb install -g`. That grants runtime permissions up front, so TalkBack's phone-permission prompt doesn't open on top during a run.

### Per app, before measuring

1. Enable the service once and finish the first-run tutorial. This uses the keyboard (Tab, Enter) while the service is on, because TalkBack only records "training finished" then.
2. Check that the next enable opens no tutorial or dialog.

Valyria showed no tutorial on top after its first enable.

### Each run (3 runs per app)

Script: [`emulator/bench.sh`](emulator/bench.sh); the device-side session is [`emulator/nav.sh`](emulator/nav.sh).

1. Disable all accessibility services, force-stop the app, go Home and wait 25 s.
2. Clear logcat and save the device time `t0`. Enable the service with `settings put secure enabled_accessibility_services` and `accessibility_enabled 1`.
3. After 45 s: save `dumpsys audio` (for the first speech) and the logcat `Start proc` line (for process start).
4. Go Home, wait 15 s, then read **memory at rest** (`dumpsys meminfo <pkg>`, the TOTAL row: PSS + swap PSS) and CPU ticks (`utime + stime` from `/proc/<pid>/stat`).
5. **Navigation session**: open Settings fresh (`am start -S`), wait 6 s, then press Tab 20 times and Shift+Tab 5 times, 2.5 s apart. Save the device time right after each key is injected. Save `dumpsys audio` every 5 keys.
6. After 5 s: CPU ticks again (**CPU in session** = the difference) and **memory after session**.

### How speech start is detected

Google TTS creates a new `AudioTrack` for each utterance. `dumpsys audio` logs it as `new player piid:N ... package:com.google.android.tts`, followed by `player piid:N event:started` with a millisecond timestamp. The analysis ([`emulator/analyze.py`](emulator/analyze.py)) takes:
- **Enable to first speech**: the first TTS `started` event after `t0`.
- **Key press to speech**: for each key, the first TTS `started` event from 0.3 s before to 2.4 s after the key. Keys with no speech in that window are counted as "no speech". This happened 1 or 2 times out of 25 per run: focus landing on an item whose text was already spoken.

Earcons (SoundPool) are not counted. This measures speech start, not the first sound.

### Why keys instead of swipe gestures

The issue suggested gestures through `adb shell input`. A pilot with `input swipe` (500 px in 120 ms) moved TalkBack focus at first, but some swipes were taken as activations: Settings ended up two pages deep in "Saved devices". The data would have been mixed with screen changes.

TalkBack's own keyboard shortcut (Alt+Right) didn't move focus either. Plain Tab works with all three apps: the screen reader follows keyboard focus and speaks each item, so every key press runs the same path (accessibility event, then speech request, then TTS). It doesn't exercise touch-gesture recognition. Measure that on the phone in #6.

## Raw numbers

Per run, from `analyze.py`. Raw files are in [`emulator/raw/`](emulator/raw/): per run, `t0`, the meminfo TOTAL rows, CPU ticks and the PID (`rN.txt`), the process-start log line (`rN_proc.txt`) and each key's timestamp (`rN_gestures.txt`). The `dumpsys audio` dumps (about 50 KB each, 6 per run) are not committed. The AVD config is [`emulator/avd-config.ini`](emulator/avd-config.ini).

| App | Run | Enable to process start (s) | Enable to first speech (s) | PSS+swap at rest (MB) | PSS+swap after session (MB) | CPU in session (s) | Key to speech, median (ms) | Keys with no speech |
|---|---|---|---|---|---|---|---|---|
| Valyria | 1 | 0.08 | 2.24 | 31.3 | 34.6 | 0.96 | 201 | 2/25 |
| Valyria | 2 | 0.05 | 1.91 | 33.6 | 31.4 | 0.95 | 195 | 2/25 |
| Valyria | 3 | 0.08 | 3.84 | 34.8 | 37.8 | 0.94 | 211 | 2/25 |
| Stock 16.2 | 1 | 0.08 | 2.20 | 30.8 | 36.0 | 1.04 | 311 | 1/25 |
| Stock 16.2 | 2 | 0.06 | 2.18 | 38.4 | 35.1 | 1.06 | 306 | 1/25 |
| Stock 16.2 | 3 | 0.05 | 1.37 | 40.0 | 37.4 | 1.00 | 303 | 1/25 |
| Lite | 1 | 0.09 | 1.39 | 29.5 | 31.3 | 1.06 | 294 | 1/25 |
| Lite | 2 | 0.07 | 1.29 | 35.0 | 32.4 | 1.03 | 305 | 1/25 |
| Lite | 3 | 0.12 | 2.18 | 27.9 | 32.8 | 1.09 | 308 | 1/25 |

Memory breakdown, run 3 (a separate `dumpsys meminfo` taken right after the session, App Summary):

| | Java heap | Native heap | Code | TOTAL PSS (incl. swap) | TOTAL RSS |
|---|---|---|---|---|---|
| Valyria | 6.6 MB | 1.6 MB | 6.1 MB | 39.1 MB | 61.1 MB |
| Stock 16.2 | 7.7 MB | 2.0 MB | 6.6 MB | 40.3 MB | 62.8 MB |
| Lite | 8.1 MB | 1.5 MB | 5.6 MB | 36.9 MB | 58.7 MB |

## Comparison from the APK files

Tools: `aapt2` 36.0.0 (`dump badging`, `dump xmltree`, `dump resources`) and `unzip -lv`.

### Size and code

| | Valyria | Stock 16.2 | Lite |
|---|---|---|---|
| APK | 9,380,359 B | 55,356,888 B | 6,330,081 B |
| DEX files | 3 | 3 | 2 |
| DEX, uncompressed | 6.9 MB (+ two more DEX files inside an encrypted payload) | 9.6 MB | 7.4 MB |
| Native libraries, uncompressed | 5.8 MB, 4 ABIs (none needed: hooking frameworks, a renamed WebP library, an encrypted ZIP, Cronet) | 19.9 MB, 2 ABIs (BRLTTY, liblouis, `libc++_shared`) | 17 KB, 2 ABIs (`libandroidx.graphics.path.so` only) |
| Assets, uncompressed | 4.9 MB (ads SDK DEX, encrypted blobs) | 16 KB | 6 KB |
| Locales | `es`, `es-US` | 91 | `es`, `es-419`, `es-US` |
| targetSdk / compileSdk | 29 / 31 | 30 / 36 | 30 / 36 |
| Installed code dir (`du` of the app's `/data/app` dir, without `oat/`) | 10,628 KB | 54,080 KB | 6,212 KB |

All three were compiled with the `verify` filter at install (no ahead-of-time code), so `oat/` holds only verification data. It isn't readable from `adb shell`, so it's left out.

### Registered components

| | Valyria | Stock 16.2 | Lite |
|---|---|---|---|
| Activities | 21 | 30 | 15 |
| Services | 1 | 8 | 7 |
| Receivers | 1 | 4 | 3 |
| Providers | 2 | 4 | 4 |

- **Valyria:** `TalkBackService`; `BootReceiver`; `LabelProvider`, `FileProvider`.
- **Stock 16.2:** `TalkBackService`, `IpcService`, `BrailleIme` (braille keyboard), ML Kit `MlKitComponentDiscoveryService`, Play Core `AssetPackExtractionService` and `ExtractionForegroundService`, and two `datatransport` services (Firebase transport, pulled in by ML Kit). Receivers: `AppDoctorReceiver`, `MyPackageReplacedReceiver` (braille), `ProfileInstallReceiver`, `AlarmManagerSchedulerBroadcastReceiver`. Providers: `LabelProvider`, `FileProvider`, `MlKitInitProvider`, `InitializationProvider`.
- **Lite:** the same as stock minus `BrailleIme` and its `MyPackageReplacedReceiver` (#3).

The only accessibility service in each is `TalkBackService`. Valyria's other suite services (Switch Access, Select to Speak, Accessibility Menu) are in its code but not registered. In Lite, the ML Kit, Play Core and `datatransport` components only run when OCR or an asset-pack request uses them. They are candidates for a later cut if OCR is dropped.

### Accessibility service config

The config used on Android 16: Valyria `res/xml/accessibilityservice.xml`; stock and Lite `xml/accessibilityservice` (the `v33` variant). Stock and Lite are identical.

| | Valyria | Stock 16.2 and Lite |
|---|---|---|
| `accessibilityEventTypes` | `0xffffffff` (all) | `0xffffffff` (all) |
| `accessibilityFeedbackType` | spoken + haptic + audible | spoken + haptic + audible |
| `notificationTimeout` | 0 | 0 |
| `accessibilityFlags` | `0xf5`: default, request touch exploration, report view IDs, filter key events, interactive windows, accessibility volume | `0x84f1`: default, report view IDs, filter key events, interactive windows, accessibility volume, shortcut-warning spoken feedback, input method editor |
| Capabilities in XML | retrieve window content, touch exploration, filter keys, magnification, fingerprint gestures | the same plus perform gestures, take screenshot, `isAccessibilityTool` |
| Runtime capabilities (`dumpsys accessibility`) | 91 | 251 (adds gestures and screenshots) |

### Features enabled by default (at runtime, from `dumpsys accessibility`)

| | Valyria | Stock 16.2 and Lite |
|---|---|---|
| Touch exploration | on | on |
| Service handles double-tap | no | yes |
| Multi-finger gestures | no | yes |
| Two-finger passthrough | no | yes |
| Input filter features | `MagnificationKeyHandler`, `KeyboardInterceptor`, `MagnificationGesture`, `TouchExplorer` | the same plus `MotionEventInjector` |

TalkBack 16.2 handles double-taps and multi-finger gestures itself, so every touch goes through more of its code than Valyria's. That may add to the latency gap on touch, which this benchmark (keyboard-driven) doesn't measure. See #6.

## Reproducing

1. Install the emulator, platform-tools and the image into a Windows SDK folder. The sdkmanager in WSL can download Windows packages with `REPO_OS_OVERRIDE=windows sdkmanager --sdk_root=<dir> emulator platform-tools "system-images;android-36;google_apis_playstore;x86_64"`.
2. Create an AVD with `hw.ramSize=1024`, `hw.cpu.ncore=2` and `kernel.parameters=mem=1024M`. Boot it with `emulator -avd <name> -no-window -no-snapshot`.
3. Install each APK with `adb install -g` and finish its tutorial once (see above).
4. `ADB=<path to adb> bash bench.sh <label> <package> <package>/<service class> 3`, then `python analyze.py out <label> ...`.
