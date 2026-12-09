# TalkBack Lite

TalkBack Lite is a fork of Google's open-source TalkBack 16.2. It aims to make TalkBack run better on low-resource phones by turning off or cutting down features that its users won't need.

It is built for a blind user on an old Android 16 phone, where the standard TalkBack lags and gets stuck. He previously used Valyria, an unofficial, unmaintained mod of an older TalkBack. Valyria felt faster but lacked newer features such as reading text in images.

The plan:

- **Keep:** the core screen reader, Spanish speech and UI, text recognition in images (OCR), and optional Gemini image description using a local API key.
- **Cut or disable:** other languages, braille display support (BRLTTY), Google usage analytics, help/feedback links, and anything else that turns out to cost resources without being used.
- **Measure:** once the first slim build exists, compare performance (APK size, memory, responsiveness) across three builds: Valyria, unmodified TalkBack 16.2, and TalkBack Lite.

Work is tracked in the [TalkBack Lite project](https://github.com/users/TomMaspero/projects/7).

This is an independent project, not affiliated with or endorsed by Google. Like the original, it is licensed under the Apache License 2.0 (see [LICENSE](LICENSE)). Changes from Google's source are recorded in this repository's commit history.

The original README follows.

# Introduction

This repository contains source code for Google's TalkBack, which is a screen
reader for blind and visually-impaired users of Android. For usage instructions,
see
[TalkBack User Guide](https://support.google.com/accessibility/android/answer/6283677?hl=en).

### How to Build

To build TalkBack, run ./build.sh, which will produce an apk file.

### How to Install

Install the apk onto your Android device in the usual manner using adb.

### How to Run

With the apk now installed on the device, the TalkBack service should now be
present under Settings -> Accessibility, and will be off by default. To turn it
on, toggle the switch preference to the on position.
