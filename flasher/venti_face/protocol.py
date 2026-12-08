"""OpenIris v2 JSON configuration protocol; no camera or hardware imports."""
import json


class DeviceRejected(RuntimeError):
    pass


def command_bytes(command, data=None):
    item = {"command": command}
    if data is not None:
        item["data"] = data
    return (json.dumps({"commands": [item]}, separators=(",", ":")) + "\n").encode()


class JsonStream:
    """Extract objects from split JSON, adjacent replies, and ESP log noise."""
    def __init__(self):
        self.buffer = ""
        self.decoder = json.JSONDecoder()

    def feed(self, text):
        self.buffer = (self.buffer + text)[-65536:]
        results = []
        while True:
            start = self.buffer.find("{")
            if start < 0:
                self.buffer = self.buffer[-512:]
                break
            try:
                obj, end = self.decoder.raw_decode(self.buffer, start)
            except json.JSONDecodeError:
                # Either incomplete JSON or a brace inside log text. Wait for the
                # remainder unless a newline proves this fragment ended.
                newline = self.buffer.find("\n", start)
                if newline >= 0:
                    self.buffer = self.buffer[newline + 1:]
                    continue
                self.buffer = self.buffer[start:]
                break
            results.append(obj)
            self.buffer = self.buffer[end:]
        return results


def response_data(obj, command):
    # OpenIris replies as {"results": [{"command": ..., "result": {...}}]}.
    if not isinstance(obj, dict):
        return False, None
    for item in obj.get("results", []):
        if not isinstance(item, dict) or item.get("command") != command:
            continue
        result = item.get("result", {})
        if result.get("status") != "success":
            raise DeviceRejected(f"Tracker rejected {command}: {result.get('data', 'unknown error')}")
        return True, result.get("data")
    return False, None


def is_openiris(info):
    if not isinstance(info, dict):
        return False
    board = str(info.get("who_am_i", "")).lower()
    return any(x in board for x in ("openiris", "babble", "venti")) and bool(info.get("version"))
