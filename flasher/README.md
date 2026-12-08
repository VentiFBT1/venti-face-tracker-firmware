# Venti Face Tracker Flasher

Windows app that flashes the Venti face tracker (ESP32-S3 N4R2 + OV3660), switches it to wired (UVC) mode,
and shows a live camera preview to confirm the feed.

Version 0.1.0-test. This source was recovered on Dec 8, 2026 from the Oct 28, 2026 test build
(`VentiFaceTrackerFlasher-Windows-Test`) after the original `Venti-Face-Tracker-Flasher` repo was lost.
Every module was compiled with Python 3.12 and checked instruction-for-instruction against the bytecode
inside that build, so the code behaves the same. The original comments could not be recovered; the few comments in the code
were added during recovery.

## What it does

1. **Flash Firmware**: checks the BIN (ESP32-S3, 4 MB, N4R2/OV3660 profile, checksums), flashes it at 0x0,
   then switches the tracker to wired mode and restarts it.
2. **Prepare Already-Flashed Tracker**: instructions for putting a tracker into bootloader mode before reflashing.
3. **Set Up Wired Only**: switches a tracker to wired mode without flashing.
4. **Camera preview**: finds the OpenIris camera and shows live frames.

It only supports **N4R2** boards. An older **N4R8** board flashed with this firmware crashes at boot with
`PSRAM ID read error` (octal vs quad PSRAM).

## Firmware

The bundled firmware is test G: `venti-n4r2-test-G-original-defaults-60fps-latest-frame.bin`
(SHA-256 `7bfa7654…47bcd`, see `firmware/manifest.json`). BINs are not stored in git. To build, copy that file
into `firmware/` and rename it to `venti-face-esp32s3-n4r2.bin`.

The Oct 28 test build bundled an older Sep 1, 2026 BIN; the manifest now points at test G instead.

## Build (Windows)

Needs Python 3.12 (64-bit). From this folder:

    powershell -ExecutionPolicy Bypass -File build-flasher.ps1

The app is written to `dist\VentiFaceTrackerFlasher-Windows\`. Ship the whole folder; the `_internal`
folder must stay next to the `.exe`.

## Code layout

| File | Purpose |
|---|---|
| `venti_face/app.py` | Window, buttons and job handling; also the entry point for the flash and camera worker processes |
| `venti_face/firmware.py` | BIN validation |
| `venti_face/flashing.py` | Runs esptool in a separate process and reports progress |
| `venti_face/device.py` | Finds the selected tracker's COM port and sends OpenIris commands |
| `venti_face/protocol.py` | OpenIris JSON command format |
| `venti_face/camera.py` | Camera discovery and the preview worker |
| `venti_face/branding.py` | Embedded frog icon |
