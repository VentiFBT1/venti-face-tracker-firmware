"""OpenIris configuration on the selected USB device only."""
import time
from dataclasses import dataclass
from .protocol import JsonStream, command_bytes, response_data, is_openiris, DeviceRejected


@dataclass(frozen=True)
class UsbIdentity:
    port: str
    serial: str | None
    location: str | None
    vid: int | None
    pid: int | None


def ports():
    from serial.tools import list_ports
    return list(list_ports.comports())


def identity_for(port):
    for p in ports():
        if p.device == port:
            return UsbIdentity(p.device, p.serial_number, p.location, p.vid, p.pid)
    raise ValueError("Selected COM port is no longer connected. Refresh and select the tracker.")


def same_port(identity):
    candidates = ports()
    if identity.serial:
        matches = [p.device for p in candidates if p.serial_number and p.serial_number.casefold() == identity.serial.casefold()]
    elif identity.location:
        matches = [p.device for p in candidates if p.location == identity.location and p.vid == identity.vid]
    else:
        # No serial or location: only accept the exact port with the same USB IDs.
        matches = [p.device for p in candidates if p.device == identity.port and (p.vid, p.pid) == (identity.vid, identity.pid)]
    return matches[0] if len(matches) == 1 else None


class Session:
    def __init__(self, port):
        import serial
        self.serial = serial.Serial()
        self.serial.port = port
        self.serial.baudrate = 115200
        self.serial.timeout = 0.15
        self.serial.write_timeout = 3
        self.serial.dtr = False
        self.serial.rts = False
        self.serial.open()
        self.stream = JsonStream()

    def close(self):
        self.serial.close()

    def command(self, name, data=None, timeout=4):
        self.serial.write(command_bytes(name, data))
        self.serial.flush()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            raw = self.serial.read(1024)
            for obj in self.stream.feed(raw.decode("utf-8", errors="replace")):
                matched, result = response_data(obj, name)
                if matched:
                    return result
        raise TimeoutError(f"No acknowledgement for {name}. Tracker may have left configuration mode.")


def configure_wired(identity, log, timeout=45):
    # Switch the selected tracker to wired (UVC) mode and confirm it before restarting.
    import serial
    end = time.monotonic() + timeout
    log("Waiting for the selected tracker to start its configuration interface...")
    last_error = "USB configuration port not present"
    while time.monotonic() < end:
        port = same_port(identity)
        if not port:
            time.sleep(0.4)
            continue
        session = None
        try:
            session = Session(port)
            info = session.command("get_who_am_i", timeout=3)
            if not is_openiris(info):
                raise DeviceRejected("Selected device did not identify as an OpenIris/Babble tracker.")
            log(f"Tracker firmware: {info.get('who_am_i')} / {info.get('version')}")
            session.command("switch_mode", {"mode": "uvc"})
            mode = session.command("get_device_mode")
            if not isinstance(mode, dict) or str(mode.get("mode", "")).lower() != "uvc":
                raise DeviceRejected("Tracker did not confirm wired UVC mode. Configuration stopped.")
            log("Wired mode saved and confirmed. Restarting tracker...")
            try:
                session.command("restart_device", timeout=3)
            except (serial.SerialException, OSError, TimeoutError):
                # The port usually disappears while the tracker restarts into camera mode.
                log("Restart command sent; waiting for USB camera detection.")
            return info
        except DeviceRejected:
            raise
        except (serial.SerialException, OSError, TimeoutError) as ex:
            last_error = str(ex)
            time.sleep(0.4)
        finally:
            if session:
                session.close()
    raise TimeoutError("Could not configure wired mode on the selected tracker. Firmware may already be flashed. "
                       "Reconnect it and use Set Up Wired Only. "
                       + last_error)


def wait_for_flash_port(identity, log, timeout=15):
    # Only flash the tracker the user selected, even if its COM number changed.
    end = time.monotonic() + timeout
    log("Checking selected tracker USB port...")
    while time.monotonic() < end:
        port = same_port(identity)
        if port:
            if port != identity.port:
                log(f"Selected tracker reconnected on {port}.")
            return port
        time.sleep(0.25)
    raise RuntimeError(
        "The selected tracker COM port disappeared, possibly while switching to camera mode. No flashing was started. Click Prepare Already-Flashed Tracker, enter USB bootloader mode, then select its current COM port and retry. The bootloader COM number may differ.")
