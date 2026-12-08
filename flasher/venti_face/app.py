"""Venti Face Tracker Flasher — ESP32-S3 / OV3660 Windows test app."""
import json
import os
import pathlib
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime
from PIL import Image, ImageTk

from venti_face.branding import ICON_PNG_BASE64
from venti_face import firmware, device, flashing, camera

ROOT = pathlib.Path(getattr(sys, "_MEIPASS", pathlib.Path(__file__).resolve().parent.parent))
MANIFEST_PATH = ROOT / "firmware" / "manifest.json"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Venti Face Tracker Flasher v0.1 — TEST")
        self.geometry("1000x790")
        self.minsize(900, 720)
        self.configure(background="#F2F4F0")
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background="#F2F4F0")
        style.configure("TButton", padding=(10, 7))
        style.configure("Primary.TButton", background="#788D46", foreground="white", font=("Segoe UI", 11, "bold"))
        style.map("Primary.TButton", background=[("active", "#657B37"), ("disabled", "#B8C0A5")])
        style.configure("TLabelframe", padding=10)
        style.configure("TLabelframe.Label", font=("Segoe UI", 10, "bold"))
        self.icon_full = tk.PhotoImage(data=ICON_PNG_BASE64)
        self.iconphoto(True, self.icon_full)
        icon = ROOT / "assets" / "venti_frog.ico"
        if sys.platform == "win32" and icon.exists():
            self.iconbitmap(str(icon))
        header = ROOT / "assets" / "venti_frog_header.png"
        self.frog = tk.PhotoImage(file=str(header)) if header.exists() else self.icon_full.subsample(3, 3)
        self.manifest = firmware.load_manifest(MANIFEST_PATH)
        self.image = tk.StringVar(value=str(ROOT / "firmware" / self.manifest["filename"]))
        self.firmware_label = tk.StringVar(value="Venti Babble N4R2 • " + self.manifest["version"])
        self.port_label = tk.StringVar()
        self.camera_label = tk.StringVar()
        self.status = tk.StringVar(value="Ready — connect one Venti face tracker via USB.")
        self.stage = tk.StringVar(value="Ready to flash")
        self.camera_status = tk.StringVar(value="No camera opened")
        self.percent = tk.IntVar(value=0)
        self.events = queue.Queue()
        self.busy = False
        self.job_name = ""
        self.port_map = {}
        self.camera_map = {}
        self.camera_proc = None
        self.preview_temp = None
        self.preview_image = None
        self.last_frame = -1
        self.last_frame_time = 0
        self.closing = False
        self.make_widgets()
        self.refresh_ports()
        self.protocol("WM_DELETE_WINDOW", self.close_app)
        self.after(60, self.drain)
        self.after(100, self.poll_camera)

    def make_widgets(self):
        head = ttk.Frame(self)
        head.pack(fill="x", padx=18, pady=(14, 10))
        ttk.Label(head, image=self.frog).pack(side="left", padx=(0, 14))
        text = ttk.Frame(head)
        text.pack(side="left", fill="x", expand=True)
        ttk.Label(text, text="Venti Face Tracker Flasher", font=("Segoe UI", 21, "bold")).pack(anchor="w")
        ttk.Label(text, text="ESP32-S3 N4R2 / OV3660 • Flash, wired setup and camera check").pack(anchor="w", pady=3)
        ttk.Label(text, text="TEST BUILD — camera workflow requires hardware validation", foreground="#925300").pack(anchor="w")
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=18)
        body.columnconfigure(0, weight=1, uniform="halves")
        body.columnconfigure(1, weight=1, uniform="halves")
        body.rowconfigure(0, weight=1)
        left, right = ttk.Frame(body), ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        right.grid(row=0, column=1, sticky="nsew")
        steps = ttk.LabelFrame(left, text="Quick setup")
        steps.pack(fill="x", pady=(0, 8))
        ttk.Label(steps, justify="left", text="1. Connect one tracker and select its COM port.\n2. Click Flash Firmware.\n3. Wait for wired setup and tracker restart.\n4. Click Refresh Cameras, then Open Preview.", wraplength=420).pack(anchor="w")
        ttk.Label(steps, text="Close Baballonia and other camera/serial tools first.", foreground="#925300", wraplength=420).pack(anchor="w", pady=(7, 0))
        port = ttk.LabelFrame(left, text="Connected tracker")
        port.pack(fill="x", pady=(0, 8))
        self.port_combo = ttk.Combobox(port, textvariable=self.port_label, state="readonly")
        self.port_combo.pack(fill="x")
        self.refresh_port_btn = ttk.Button(port, text="Refresh COM ports", command=self.refresh_ports)
        self.refresh_port_btn.pack(anchor="e", pady=(5, 0))
        fw = ttk.LabelFrame(left, text="Firmware")
        fw.pack(fill="x", pady=(0, 8))
        ttk.Label(fw, textvariable=self.firmware_label, wraplength=415).pack(anchor="w")
        ttk.Label(fw, text="Merged BIN • Address 0x0 • 115200 baud", foreground="#52623A").pack(anchor="w", pady=4)
        self.browse_btn = ttk.Button(fw, text="Browse compatible BIN", command=self.browse)
        self.browse_btn.pack(anchor="w")
        self.flash_btn = ttk.Button(left, text="Flash Firmware", style="Primary.TButton", command=self.flash)
        self.flash_btn.pack(fill="x", pady=(3, 7))
        self.reflash_btn = ttk.Button(left, text="Prepare Already-Flashed Tracker", command=self.prepare_reflash)
        self.reflash_btn.pack(fill="x", pady=(0, 7))
        self.wired_btn = ttk.Button(left, text="Set Up Wired Only", command=self.configure_only)
        self.wired_btn.pack(fill="x", pady=(0, 8))
        progress = ttk.LabelFrame(left, text="Setup progress")
        progress.pack(fill="x")
        self.progress = ttk.Progressbar(progress, maximum=100, variable=self.percent)
        self.progress.pack(fill="x", pady=3)
        ttk.Label(progress, textvariable=self.stage, wraplength=410).pack(anchor="w", pady=3)
        ttk.Label(progress, text="Keep the tracker connected while flashing.", foreground="#A03322", wraplength=410).pack(anchor="w")
        preview = ttk.LabelFrame(right, text="USB camera preview")
        preview.pack(fill="both", expand=True)
        self.video = tk.Label(preview, text="Click Refresh Cameras, then\nOpen Preview when ready", bg="#25302A", fg="#E4ECD9", font=("Segoe UI", 12), width=36, height=15)
        self.video.pack(fill="both", expand=True, pady=(0, 7))
        ttk.Label(preview, textvariable=self.camera_status, wraplength=415).pack(anchor="w", pady=3)
        self.camera_combo = ttk.Combobox(preview, textvariable=self.camera_label, state="readonly")
        self.camera_combo.pack(fill="x", pady=4)
        row = ttk.Frame(preview)
        row.pack(fill="x")
        self.refresh_camera_btn = ttk.Button(row, text="Refresh Cameras", command=self.refresh_cameras)
        self.refresh_camera_btn.pack(side="left")
        self.preview_btn = ttk.Button(row, text="Open Preview", command=self.open_selected_camera)
        self.preview_btn.pack(side="left", padx=4)
        ttk.Button(row, text="Stop", command=self.stop_preview).pack(side="left")
        ttk.Label(preview, text="Preview stays on this PC and is not recorded.\nStop preview before opening the camera in Baballonia.", wraplength=415, foreground="#52623A").pack(anchor="w", pady=(8, 0))
        ttk.Label(self, textvariable=self.status, wraplength=950).pack(anchor="w", padx=18, pady=(7, 3))
        logs = ttk.LabelFrame(self, text="Activity log")
        logs.pack(fill="x", padx=18, pady=(0, 12))
        self.logbox = tk.Text(logs, height=5, wrap="word", state="disabled", font=("Consolas", 9))
        self.logbox.pack(fill="both", expand=True)
        self.controls = [self.flash_btn, self.reflash_btn, self.wired_btn, self.refresh_port_btn,
                         self.browse_btn, self.refresh_camera_btn, self.preview_btn]
        self.log("Ready. This app uses the Venti ESP32-S3 N4R2 camera profile; SlimeVR firmware is not accepted.")

    def log(self, msg):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", f"[{datetime.now():%H:%M:%S}] {msg}\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def set_busy(self, busy):
        self.busy = busy
        for control in self.controls:
            control.configure(state="disabled" if busy else "normal")
        self.port_combo.configure(state="disabled" if busy else "readonly")
        self.camera_combo.configure(state="disabled" if busy else "readonly")

    def refresh_ports(self):
        previous = self.port_map.get(self.port_label.get())
        listed = device.ports()
        self.port_identities = {p.device: device.UsbIdentity(p.device, p.serial_number, p.location, p.vid, p.pid) for p in listed}
        self.port_map = {f"{p.description or 'USB Serial Device'} ({p.device})": p.device for p in listed}
        self.port_combo["values"] = list(self.port_map)
        selection = next((label for label, port in self.port_map.items() if port == previous), "")
        self.port_label.set(selection or next(iter(self.port_map), ""))

    def selected_identity(self):
        port = self.port_map.get(self.port_label.get())
        if not port:
            raise ValueError("Select the connected tracker COM port.")
        identity = self.port_identities.get(port)
        if identity is None:
            raise ValueError("Refresh COM ports and select the tracker.")
        return identity

    def prepare_reflash(self):
        if self.busy:
            return
        self.stop_preview(quiet=True)
        messagebox.showinfo("Reflash an already-configured tracker",
                            "Close Baballonia and other serial tools.\n\n"
                            "Put this tracker into its board-specific USB bootloader mode. "
                            "On boards with BOOT and RESET buttons: hold BOOT, tap RESET, then release BOOT. "
                            "Alternatively hold BOOT while plugging in USB.\n\n"
                            "Bootloader mode stays available instead of starting the camera. "
                            "Click OK, select the tracker bootloader COM port, then Flash Firmware. "
                            "The COM number may differ from the camera configuration port.")
        self.refresh_ports()
        self.status.set("Select the bootloader COM port, then Flash Firmware.")

    def browse(self):
        chosen = filedialog.askopenfilename(title="Select Venti ESP32-S3 N4R2 merged firmware", filetypes=[("Firmware BIN", "*.bin")])
        if not chosen:
            return
        try:
            metadata = firmware.verify_image(chosen)
        except Exception as ex:
            return messagebox.showerror("Firmware blocked", str(ex))
        self.image.set(chosen)
        self.firmware_label.set(pathlib.Path(chosen).name + " • compatible Venti merged image")
        self.log("Selected firmware: " + pathlib.Path(chosen).name + " / SHA-256 " + metadata["sha256"])

    def run_job(self, name, job):
        if self.busy:
            return
        self.stop_preview(quiet=True)
        self.job_name = name
        self.set_busy(True)
        self.status.set(name + "...")
        def worker():
            try:
                result = job()
                self.events.put(("done", result))
            except Exception as ex:
                self.events.put(("error", str(ex)))
        threading.Thread(target=worker, daemon=True).start()

    def emit_log(self, message): self.events.put(("log", message))

    def flash(self):
        try:
            identity = self.selected_identity()
            image = self.image.get()
            bundled = pathlib.Path(image).resolve() == (ROOT / "firmware" / self.manifest["filename"]).resolve()
            firmware.verify_image(image, self.manifest if bundled else None)
        except Exception as ex:
            return messagebox.showerror("Flash blocked", str(ex))
        if not messagebox.askyesno("Flash Venti face tracker", f"Flash the Venti ESP32-S3 N4R2 / OV3660 firmware on {identity.port}?\n\nThis can replace existing settings. Keep the tracker connected.\n\nThe app will configure wired mode and restart the tracker. Open the preview manually when ready."):
            return
        self.percent.set(0)
        def job():
            self.events.put(("stage", "Flashing firmware..."))
            port = device.wait_for_flash_port(identity, self.emit_log)
            flashing.flash(port, image, self.emit_log, lambda p: self.events.put(("percent", p)))
            self.events.put(("stage", "Firmware verified. Setting up wired mode..."))
            try:
                device.configure_wired(identity, self.emit_log)
            except Exception as ex:
                raise RuntimeError("Firmware was flashed, but wired setup did not complete. " + str(ex)) from ex
            return None
        self.run_job("Flash and wired setup", job)

    def configure_only(self):
        try:
            identity = self.selected_identity()
        except Exception as ex:
            return messagebox.showerror("Select tracker", str(ex))
        def job():
            self.events.put(("stage", "Setting up wired mode without flashing..."))
            device.configure_wired(identity, self.emit_log)
            return None
        self.run_job("Wired setup", job)

    def refresh_cameras(self):
        self.run_job("Camera discovery", camera.cameras)

    def apply_cameras(self, found):
        self.camera_map = {f"{item['name']} — camera {item['index']}": item["index"] for item in found}
        self.camera_combo["values"] = list(self.camera_map)
        self.camera_label.set(next(iter(self.camera_map), ""))
        if len(found) == 1:
            self.camera_status.set("Tracker camera detected. Click Open Preview when ready.")
        elif len(found) > 1:
            self.camera_status.set("Multiple OpenIris cameras detected. Select the tracker camera, then Open Preview.")
        else:
            self.camera_status.set("No OpenIris USB camera detected. Reconnect a wired tracker and refresh.")

    def open_selected_camera(self):
        if self.busy:
            return
        index = self.camera_map.get(self.camera_label.get())
        if index is None:
            return messagebox.showinfo("Camera preview", "Refresh cameras and select the OpenIris tracker camera first.")
        self.stop_preview(quiet=True)
        self.preview_temp = tempfile.TemporaryDirectory(prefix="venti-face-preview-")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.camera_proc = subprocess.Popen(flashing.worker_args() + ["--camera-worker", str(index), self.preview_temp.name],
                                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL, creationflags=flags)
        self.last_frame = -1
        self.last_frame_time = time.monotonic()
        self.camera_status.set("Opening " + self.camera_label.get() + "...")
        self.stage.set("Camera detected. Waiting for a live frame...")
        self.log("Opening camera: " + self.camera_label.get())

    def poll_camera(self):
        if self.camera_proc and self.preview_temp:
            folder = pathlib.Path(self.preview_temp.name)
            try:
                status_path = folder / "status.json"
                status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
                if status.get("state") == "error":
                    self.camera_status.set(status.get("message", "Camera error"))
                    self.stage.set("Camera preview failed — see activity log.")
                    self.log("Camera preview: " + status.get("message", "failed"))
                    self.stop_preview(quiet=True)
                elif status.get("state") == "live" and status.get("frames") != self.last_frame:
                    with Image.open(folder / "frame.jpg") as img:
                        rgb = img.convert("RGB")
                        rgb.thumbnail((425, 320), Image.Resampling.LANCZOS)
                        self.preview_image = ImageTk.PhotoImage(rgb)
                    self.video.configure(image=self.preview_image, text="", width=0, height=0)
                    self.last_frame = status["frames"]
                    self.last_frame_time = time.monotonic()
                    self.camera_status.set(f"Live • {status['width']} × {status['height']} • preview {status['fps']} fps")
                    if self.stage.get() != "Camera feed verified — live frames received.":
                        self.log("Camera feed verified — live frames received.")
                    self.stage.set("Camera feed verified — live frames received.")
                    self.status.set("Camera working. Stop preview before opening it in Baballonia.")
                elif time.monotonic() - self.last_frame_time > 12:
                    self.camera_status.set("No live camera frames. Close other camera apps, reconnect, and retry.")
                    self.stage.set("Camera not verified.")
                    self.log("Camera preview timed out; no live frames.")
                    self.stop_preview(quiet=True)
                elif self.camera_proc.poll() is not None:
                    self.camera_status.set("Camera worker exited. Reconnect tracker or close other camera apps and retry.")
                    self.stop_preview(quiet=True)
            except (OSError, ValueError):
                pass
        if not self.closing:
            self.after(100, self.poll_camera)

    def stop_preview(self, quiet=False):
        if self.camera_proc:
            proc = self.camera_proc
            self.camera_proc = None
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
        if self.preview_temp:
            self.preview_temp.cleanup()
            self.preview_temp = None
        self.preview_image = None
        self.video.configure(image="", text="Preview stopped" if not quiet else "Waiting for camera feed", width=36, height=15)
        if not quiet:
            self.camera_status.set("Preview stopped. Camera released for Baballonia.")

    def drain(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "log":
                    self.log(data)
                elif kind == "percent":
                    self.percent.set(data)
                elif kind == "stage":
                    self.stage.set(data)
                    self.status.set(data)
                elif kind == "done":
                    self.set_busy(False)
                    self.log(self.job_name + ": finished.")
                    if data is None:
                        self.camera_map = {}
                        self.camera_combo["values"] = []
                        self.camera_label.set("")
                        self.stage.set("Wired setup complete. Restart requested.")
                        self.status.set("Wait for the tracker to reconnect, then Refresh Cameras and Open Preview.")
                        self.camera_status.set("Preview stays closed. Refresh Cameras after the tracker reconnects.")
                    else:
                        self.stage.set("Camera list refreshed. Preview stays closed.")
                        self.status.set("Select the tracker camera, then click Open Preview.")
                        self.apply_cameras(data)
                elif kind == "error":
                    self.set_busy(False)
                    self.stage.set("Operation incomplete — see activity log.")
                    self.status.set(self.job_name + ": incomplete")
                    self.log(data)
                    messagebox.showerror("Venti Face Tracker Flasher", data)
        except queue.Empty:
            pass
        if not self.closing:
            self.after(60, self.drain)

    def close_app(self):
        if self.busy:
            messagebox.showinfo("Setup in progress", "Wait for the current setup operation to finish before closing the app.")
            return
        self.closing = True
        self.stop_preview(quiet=True)
        self.destroy()


def main():
    if sys.stdout is None: sys.stdout = open(os.devnull, "w")
    if sys.stderr is None: sys.stderr = open(os.devnull, "w")
    if len(sys.argv) == 5 and sys.argv[1] == "--flash-worker":
        try:
            flashing.flash_worker(*sys.argv[2:])
        except Exception as ex:
            with open(sys.argv[4], "a", encoding="utf-8") as fh:
                fh.write("\nFlashing stopped: " + str(ex) + "\n")
            raise SystemExit(1)
        return
    if len(sys.argv) == 4 and sys.argv[1] == "--camera-worker":
        camera.camera_worker(sys.argv[2], sys.argv[3])
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--smoke-test":
        import cv2
        from pygrabber.dshow_graph import FilterGraph
        firmware.verify_image(ROOT / "firmware" / firmware.load_manifest(MANIFEST_PATH)["filename"], firmware.load_manifest(MANIFEST_PATH))
        app = App()
        app.update_idletasks()
        app.destroy()
        pathlib.Path(sys.argv[2]).write_text("OK", encoding="utf-8")
        return
    App().mainloop()


if __name__ == "__main__":
    main()
