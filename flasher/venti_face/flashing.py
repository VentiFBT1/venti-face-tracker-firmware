"""Run esptool in a worker so the Windows GUI stays responsive."""
import contextlib
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from .firmware import verify_image


def worker_args():
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "venti_face.app"]


def flash_worker(port, image, logfile):
    import esptool
    import serial
    verify_image(image)
    class Output:
        def __init__(self, stream):
            self.stream = stream
            self.tail = ""
            self.verified = False
            self.reset = False
        def write(self, text):
            self.stream.write(text)
            self.stream.flush()
            self.tail = (self.tail + text)[-4096:]
            self.verified |= "Hash of data verified" in self.tail
            self.reset |= "Hard resetting" in self.tail or "Watchdog reset" in self.tail
            return len(text)
        def flush(self): self.stream.flush()
        def isatty(self): return False
    with open(logfile, "w", encoding="utf-8", buffering=1) as fh:
        output = Output(fh)
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                esptool.main(["--chip", "esp32s3", "--port", port, "--baud", "115200",
                              "--after", "watchdog_reset", "write_flash",
                              "--flash_mode", "keep", "--flash_freq", "keep", "--flash_size", "keep",
                              "0x0", image])
            except (serial.SerialException, OSError):
                if not output.verified or not output.reset:
                    raise
                print("Verified firmware; USB disconnected during reset.")
            print("VENTI_FLASH_VERIFIED")


def flash(port, image, log, progress, timeout=600):
    verify_image(image)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with tempfile.TemporaryDirectory(prefix="venti-face-flash-") as folder:
        logfile = Path(folder) / "flash.log"
        proc = subprocess.Popen(worker_args() + ["--flash-worker", port, str(image), str(logfile)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, creationflags=flags)
        start = time.monotonic()
        shown = set()
        pct = -1
        try:
            while proc.poll() is None:
                if time.monotonic() - start > timeout:
                    raise TimeoutError("Flashing timed out. See the tracker connection and retry only after checking its state.")
                text = logfile.read_text(encoding="utf-8", errors="replace") if logfile.exists() else ""
                for marker, message in (("Connecting", "Connecting to ESP32-S3 bootloader..."),
                                        ("Chip is ESP32-S3", "ESP32-S3 chip confirmed."),
                                        ("Writing at", "Writing firmware..."),
                                        ("Hash of data verified", "Firmware write hash verified."),
                                        ("Hard resetting", "Restarting tracker...")):
                    if marker in text and marker not in shown:
                        log(message)
                        shown.add(marker)
                matches = re.findall(r"Writing at[^\r\n]*?\(\s*(\d{1,3})\s*%\s*\)", text)
                if matches:
                    current = min(99, int(matches[-1]))
                    if current > pct:
                        pct = current
                        progress(current)
                time.sleep(0.15)
            text = logfile.read_text(encoding="utf-8", errors="replace") if logfile.exists() else ""
            if proc.returncode or "VENTI_FLASH_VERIFIED" not in text:
                raise RuntimeError("Firmware flashing did not finish successfully. If this tracker already starts as a camera, use Prepare Already-Flashed Tracker, select its bootloader COM port, and retry. " + text[-1800:])
            progress(100)
            log("Firmware flashed and verified.")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
