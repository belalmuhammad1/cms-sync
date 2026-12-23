# SPDX-License-Identifier: GPL-3.0-or-later
"""The page in a real browser for a test: Microsoft Edge without a window, driven through its debugging port."""
import atexit
import base64
import json
import os
import re
import secrets
import socket
import struct
import subprocess
import tempfile
import time
from pathlib import Path

import requests

EDGE = next((p for v in ("ProgramFiles(x86)", "ProgramFiles") for p in [Path(os.environ.get(v, "")) / "Microsoft/Edge/Application/msedge.exe"] if p.exists()), None)


class Page:
    def __init__(self, url: str, width=1180, height=860):
        self.dir = tempfile.mkdtemp()
        self.edge = subprocess.Popen([str(EDGE), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.dir}", f"--window-size={width},{height}",
                                      "--no-first-run", "--disable-extensions", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        atexit.register(self.edge.kill)         # also when a test stops half way
        f = Path(self.dir) / "DevToolsActivePort"
        for _ in range(200):
            if f.exists() and f.read_text().strip():
                break
            time.sleep(0.1)
        port = f.read_text().split()[0]
        ws = next(t for t in requests.get(f"http://127.0.0.1:{port}/json", timeout=10).json() if t["type"] == "page")["webSocketDebuggerUrl"]
        path = re.sub(r"^ws://[^/]+", "", ws)
        self.s = socket.create_connection(("127.0.0.1", int(port)), timeout=30)
        self.s.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {base64.b64encode(secrets.token_bytes(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            self.buf += self.s.recv(4096)
        self.buf = self.buf.split(b"\r\n\r\n", 1)[1]
        self.n, self.errors = 0, []
        self.call("Runtime.enable")
        self.call("Page.enable")
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        self.go(url)

    def _take(self, n):
        while len(self.buf) < n:
            more = self.s.recv(65536)
            if not more:
                raise ConnectionError("Edge closed")
            self.buf += more
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _read(self):
        whole = b""
        while True:
            a, b = self._take(2)
            n = b & 127
            n = struct.unpack(">H", self._take(2))[0] if n == 126 else struct.unpack(">Q", self._take(8))[0] if n == 127 else n
            data = self._take(n)
            if a & 15 in (0, 1):
                whole += data
                if a & 128:
                    return json.loads(whole)

    def call(self, method, **params):
        self.n += 1
        data = json.dumps({"id": self.n, "method": method, "params": params}).encode()
        mask, k = secrets.token_bytes(4), len(data)
        head = bytes([129]) + (bytes([128 | k]) if k < 126 else bytes([254]) + struct.pack(">H", k) if k < 65536 else bytes([255]) + struct.pack(">Q", k))
        self.s.sendall(head + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(data)))
        while True:
            m = self._read()
            if m.get("method") == "Runtime.exceptionThrown":
                d = m["params"]["exceptionDetails"]
                self.errors.append(d.get("exception", {}).get("description") or d["text"])
            if m.get("id") == self.n:
                return m.get("result", m)

    def go(self, url):
        self.call("Page.navigate", url=url)
        self.until("document.readyState==='complete' && typeof S!=='undefined' && !!S && !!draftRules && $('#side')!==null")

    def js(self, code):
        r = self.call("Runtime.evaluate", expression=code, awaitPromise=True, userGesture=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise AssertionError(f"{code}: {r['exceptionDetails'].get('exception', {}).get('description')}")
        return r["result"].get("value")

    def until(self, code, seconds=40):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if self.js(f"!!({code})"):
                    return True
            except AssertionError:
                pass
            time.sleep(0.1)
        raise AssertionError(f"never happened: {code}" + (f" (errors on the page: {self.errors[:3]})" if self.errors else ""))

    def key(self, key, code=0, text=""):
        for kind in ("keyDown", "keyUp"):
            self.call("Input.dispatchKeyEvent", type=kind, key=key, code=key, windowsVirtualKeyCode=code, **({"text": text} if text and kind == "keyDown" else {}))

    def shot(self, path):
        Path(path).write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def close(self):
        try:
            self.call("Browser.close")
        except (OSError, ConnectionError):
            pass
        try:
            self.edge.wait(20)
        except subprocess.TimeoutExpired:       # a busy PC: it's only this test's own Edge
            self.edge.kill()
            self.edge.wait(20)
