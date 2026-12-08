"""Named DirectShow camera discovery and isolated live preview worker."""
import ctypes
import json
import os
import sys
import time
from pathlib import Path


def cameras():
    if sys.platform != "win32":
        return []
    # Each discovery call owns its own COM apartment.
    ole = ctypes.windll.ole32
    result = ole.CoInitializeEx(None, 2)
    try:
        from pygrabber.dshow_graph import FilterGraph
        graph = FilterGraph()
        return [{"index": i, "name": name} for i, name in enumerate(graph.get_input_devices())
                if "openiris" in name.lower() or "venti" in name.lower() or "babble" in name.lower()]
    finally:
        if result in (0, 1):
            ole.CoUninitialize()


def wait_for_camera(log, timeout=45):
    end = time.monotonic() + timeout
    log("Waiting for openiristracker to appear as a USB camera...")
    while time.monotonic() < end:
        found = cameras()
        if found:
            return found
        time.sleep(0.75)
    raise TimeoutError("Wired mode was configured, but no OpenIris camera appeared. Try reconnecting the tracker, close Baballonia/other camera apps, then click Refresh Cameras.")


def write_status(path, **status):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(status), encoding="utf-8")
    try:
        os.replace(tmp, path)
    except PermissionError:
        pass


def camera_worker(index, folder):
    import cv2
    root = Path(folder)
    status = root / "status.json"
    capture = None
    try:
        write_status(status, state="opening", message="Opening USB camera...")
        capture = cv2.VideoCapture(int(index), cv2.CAP_DSHOW)
        if not capture.isOpened():
            raise RuntimeError("Cannot open camera. Close Baballonia or any other camera app and retry.")
        capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
        frames = 0
        started = time.monotonic()
        last_ok = started
        last_written = 0
        while not (root / "stop").exists():
            ok, frame = capture.read()
            now = time.monotonic()
            if not ok or frame is None:
                if now - last_ok > 8:
                    raise RuntimeError("No camera frames received for 8 seconds. Check USB connection.")
                time.sleep(0.02)
                continue
            last_ok = now
            if now - last_written < 0.08:
                continue
            last_written = now
            ok, encoded = cv2.imencode(".jpg", frame)
            if not ok:
                continue
            temporary = root / "frame.tmp"
            temporary.write_bytes(encoded.tobytes())
            try:
                os.replace(temporary, root / "frame.jpg")
            except PermissionError:
                continue
            frames += 1
            height, width = frame.shape[:2]
            write_status(status, state="live", frames=frames, width=width, height=height,
                         fps=round(frames / max(now - started, 0.01), 1),
                         message="Live frames received — camera feed verified.")
    except Exception as ex:
        write_status(status, state="error", message=str(ex))
    finally:
        if capture:
            capture.release()
