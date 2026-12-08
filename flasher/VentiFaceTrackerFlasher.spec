# PyInstaller spec for the Venti Face Tracker Flasher (one-folder Windows build).
# Build with build-flasher.ps1, which checks that the firmware BIN is in place first.
a = Analysis(
    ["venti_face/app.py"],
    pathex=["."],
    datas=[("assets", "assets"), ("firmware/manifest.json", "firmware"),
           ("firmware/venti-face-esp32s3-n4r2.bin", "firmware")],
    hiddenimports=["esptool", "serial.tools.list_ports", "pygrabber.dshow_graph", "cv2"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="VentiFaceTrackerFlasher",
          console=False, icon="assets/venti_frog.ico")
coll = COLLECT(exe, a.binaries, a.datas, name="VentiFaceTrackerFlasher-Windows")
