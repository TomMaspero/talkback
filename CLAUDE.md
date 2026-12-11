# TalkBack Lite

A slimmed-down, Spanish-only build of Google's TalkBack 16.2, for a blind user on an old, low-end Android 16 phone. It keeps OCR and optional Gemini image description, and replaces the unmaintained "Valyria" screen reader.

<!-- tomtom:start -->
<!-- Este bloque lo mantiene tomtom:setup. No se edita a mano: los cambios se pierden al actualizarlo. -->
## Flujo de trabajo (TomTom's)

- Repo `TomMaspero/talkback`, modo `code`, tablero: Project 7 (https://github.com/users/TomMaspero/projects/7).
- Estados: Backlog → Ready → In progress → In review → Done.
- Un issue por sesión. Se refina (`tomtom:refine`) antes de implementar (`tomtom:implement`), por defecto en sesiones distintas, y se revisa con `tomtom:review`.
- El issue refinado se sostiene solo: si la implementación pregunta algo ya decidido, el refinamiento quedó corto.
- Lo que aparece durante la implementación va como issue nuevo a Backlog; no agranda el issue actual.
- Las decisiones transversales van a un ADR en `docs/decisions/`; lo aprendido vuelve a este archivo.
- La config del flujo (IDs del Project) está en `.claude/tomtom.json`.
<!-- tomtom:end -->

## Architecture

- Fork of `google/talkback` (public GitHub push 2026-03-18, `TfPu_release_16_2`). `upstream` is Google's repo (push disabled); `origin` is the fork.
- Gradle modules: `talkback/` (the service, settings, Gemini, image captioning), `utils/` (shared, including `utils/ocr/OcrController` on ML Kit), `braille/interfaces` (pure-Java interfaces still referenced by `talkback/braille/`; braille display, BRLTTY, the braille keyboard and liblouis were removed in #3), `uiunderstanding/`, `material/`, `proguard/`. The root `build.gradle` assembles the app; flavors are `phone` and `wear`.
- Google's private parts are empty stand-ins: icon detection (`IconAnnotationsDetectorFactory` returns null), on-device image description (`ImageDescriptionProcessor`), and Gemini Nano (`AiCoreEndpoint`).
- Cloud Gemini image description is real code (`actor/gemini/GeminiRestEndpoint`), but needs `GEMINI_API_KEY` (`talkback/build.gradle`) and a model name (`GeminiConfiguration.getGeminiModel`).
- The app ID is `com.android.talkback`, so it installs alongside Play Store TalkBack (`com.google.android.marvin.talkback`).

## Commands

Builds run in WSL (Ubuntu 24.04), in `/opt/build/talkback`. Environment: JDK 17, Gradle 8.14.3, Android SDK 36, set up by `/etc/profile.d/android-build.sh`. NDK 21.4.7075529 is still installed there, but since #3 no module has native code, so the build no longer needs it.

- Build, from Windows PowerShell: `wsl -d Ubuntu-24.04 -u root -- bash -lc "cd /opt/build/talkback && bash build.sh"`
  - Expect `BUILD SUCCESSFUL` in about 3 minutes, producing `build/outputs/apk/phone/debug/talkback-phone-debug.apk`.
  - Baseline, unmodified: 70 MB, 89 locales.
- Phone flavor only: `gradle assemblePhoneDebug`.
- Release build (phone only, R8 + resource shrinking, signed), from Windows PowerShell: `wsl -d Ubuntu-24.04 -u root -- bash -lc "cd /opt/build/talkback && gradle assemblePhoneRelease"`
  - About 2.5 minutes, producing `build/outputs/apk/phone/release/talkback-phone-release.apk`.
  - Signing reads the untracked `keystore.properties` in the repo root (keystore path, alias, passwords). The keystore is `/root/.android/talkback-lite-release.jks`, outside the repo. Without `keystore.properties` the release APK comes out unsigned.
  - R8 rules: `proguard-rules.pro`. TalkBack's own packages are kept whole for now (it uses reflection by method name); only libraries are shrunk.
  - Baseline release (issue #1, unmodified code): 55.4 MB (55,356,888 bytes), 91 locales, vs 69.7 MB for the phone debug APK.
  - Spanish-only release (issue #2, `androidResources.localeFilters` in the root `build.gradle`): 30.4 MB (30,409,432 bytes), 3 locales (`es`, `es-419`, `es-US`) plus the default `values/`. 24.9 MB (45%) smaller than the #1 baseline.
  - Without braille (issue #3: braille display, BRLTTY, braille keyboard and liblouis removed): 6.3 MB (6,330,001 bytes), 24.1 MB (79%) smaller than #2. Removing only the display and BRLTTY gave 22.0 MB; the keyboard's liblouis plus `libc++_shared` and its translation tables were most of the rest.
  - Help/feedback hidden (issue #4): 6.3 MB (6,330,081 bytes), +80 bytes vs #3. Only XML attributes changed.

## Conventions

- Code, commits and issues are in English. The app's UI target language is Spanish (`es`, `es-419`, `es-rUS`).
- Keep changes small and isolated so upstream updates can be merged later.
- Never commit API keys or signing material: the repo is public. The Gemini key and `keystore.properties` stay untracked.

## Known pitfalls

- Builds are only verified in WSL. The native BRLTTY/liblouis code that blocked native Windows builds is gone since #3, but a Windows build hasn't been tried.
- The clone in WSL is shallow (`--depth 1`).
- Analytics is already inert in the open-source drop: `TalkBackAnalyticsImpl` and `PrimesController` are empty stubs and no Clearcut/Firebase/Primes library is a dependency. Only Gemini (`GeminiRestRequestPerformer`, Volley) and ML Kit OCR (Play services) use the network. Play Core is only `SplitCompatApplication`.
- Google-linked settings entries (Help & feedback, Google Disability support, Play Store, Privacy policy, Terms of service) are hidden with `app:isPreferenceVisible="false"` in `talkback/src/main/res/xml/` (issue #4); their Java handlers stay and null-check. On an upstream merge, keep those attributes.
- TalkBack's Latin American Spanish is in `values-b+es+419`, not `es-rUS`. A locale filter of `es` alone drops it, so `b+es+419` is listed explicitly.
- Measuring speech latency (#13, `docs/benchmarks/speech-latency-2026-12.md`): TalkBack's settings live in device-protected storage (`/data/user_de/0/com.android.talkback/shared_prefs/`), so on a debug build `docs/benchmarks/emulator/perfprefs.sh` turns on `pref_performance_stats` and skips the tutorial (`has_training_exit`) with `run-as`. Read the stats with `adb shell dumpsys activity service com.android.talkback/com.google.android.marvin.talkback.TalkBackService perf_metrics` (`clear_perf_metrics` resets them). Debug builds are about 60 ms slower per key than release, so compare like with like. Don't run `uiautomator` while a screen reader is on: it suspends accessibility services.
