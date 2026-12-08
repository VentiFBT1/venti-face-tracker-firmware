"""Merged ESP32-S3 image validation for the Venti N4R2 OV3660 profile."""
import hashlib
import json
import struct
from pathlib import Path

MAX_FLASH = 4 * 1024 * 1024


def verify_image(path, manifest=None):
    raw = Path(path).read_bytes()
    if len(raw) < 0x10018 or len(raw) > MAX_FLASH:
        raise ValueError("Select a complete merged firmware BIN for the 4 MB Venti ESP32-S3 N4R2 board.")
    for offset, label in ((0x0, "bootloader"), (0x10000, "application")):
        header = raw[offset:offset + 24]
        if len(header) < 24 or header[0] != 0xE9 or not 1 <= header[1] <= 16:
            raise ValueError(f"Invalid {label} header. This app requires a merged BIN written at 0x0.")
        if struct.unpack_from("<H", header, 12)[0] != 9:
            raise ValueError(f"The {label} is not built for ESP32-S3. Flash blocked.")
        cursor = offset + 24
        checksum = 0xEF
        for _ in range(header[1]):
            if cursor + 8 > len(raw):
                raise ValueError(f"Truncated {label} segment header.")
            _, length = struct.unpack_from("<II", raw, cursor)
            cursor += 8
            end = cursor + length
            if end > len(raw):
                raise ValueError(f"Truncated {label} segment.")
            for byte in raw[cursor:end]:
                checksum ^= byte
            cursor = end
        checksum_at = ((cursor // 16) + 1) * 16 - 1
        if checksum_at >= len(raw) or raw[checksum_at] != checksum:
            raise ValueError(f"{label.title()} image checksum failed.")
        if header[23] == 1:
            digest_end = checksum_at + 33
            if digest_end > len(raw) or hashlib.sha256(raw[offset:checksum_at + 1]).digest() != raw[checksum_at + 1:digest_end]:
                raise ValueError(f"{label.title()} embedded SHA-256 failed.")
    found_app = False
    for off in range(0x8000, 0x9000, 32):
        if raw[off:off + 2] != b"\xaa\x50":
            break
        _, typ, sub, start, size, _, _ = struct.unpack_from("<HBBII16sI", raw, off)
        if start + size > MAX_FLASH:
            raise ValueError("Partition layout exceeds the N4R2 board's 4 MB flash.")
        if typ == 0 and start == 0x10000:
            found_app = True
    if not found_app:
        raise ValueError("Missing expected merged-image partition table.")
    if b"VENTI_BABBLE_S3_N4R2" not in raw or b"OV3660" not in raw:
        raise ValueError("Firmware does not identify the Venti Babble S3 N4R2 / OV3660 profile.")
    digest = hashlib.sha256(raw).hexdigest()
    if manifest and digest != manifest["sha256"]:
        raise ValueError("Bundled firmware hash does not match its manifest.")
    return {"sha256": digest, "size": len(raw), "chip": "esp32s3"}


def load_manifest(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
