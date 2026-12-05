"""Open the Browse & Order site already signed in.

The portal keeps the session in ``localStorage`` (``token``, ``userId``,
``userName``) and only shows the login form and the survey while those are
empty. A saved CLI session has the same JWT, so a separate browser profile
can be seeded with it and sent straight to the home page.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from bhoonidhi_downloader.exceptions import BhoonidhiAuthError, BhoonidhiError
from bhoonidhi_downloader.schemas import SessionSchema

PORTAL_HOME = "https://bhoonidhi.nrsc.gov.in/bhoonidhi/index.html"

_BROWSER_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/microsoft-edge",
)
_BROWSER_NAMES = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
    "msedge",
)


def portal_storage(session: SessionSchema) -> dict[str, str]:
    """The ``localStorage`` entries the portal's ``checkLogin`` reads.

    Mirrors ``startSession`` in the portal's login script, minus the survey
    (that dialog is part of the login page, not the home page) and minus
    the password, which is never stored.
    """
    if not session.jwt:
        raise BhoonidhiAuthError("No saved session. Run 'bhd auth login' first.")
    if not session.userId:
        raise BhoonidhiAuthError(
            "The saved session has no user id. Run 'bhd auth login' again."
        )
    user_id = session.userId
    # Online/offline account ids are not operators. The login script leaves
    # oprId blank for those so the home page shows the user menu instead of
    # the operator tools.
    operator = "" if user_id.startswith(("ONL_", "OFF_")) else user_id
    return {
        "token": session.jwt,
        "userId": user_id,
        "globalUserId": user_id,
        "userName": session.username or "",
        "userEmail": session.user_email or "",
        "userLogin": "true",
        "NUser": "N",
        "oprId": operator,
    }


def portal_seed_script(storage: dict[str, str]) -> str:
    """JavaScript that writes ``storage`` into ``localStorage`` on the portal origin."""
    payload = json.dumps(storage, ensure_ascii=False)
    return (
        "for (const [key, value] of Object.entries("
        + payload
        + ")) { localStorage.setItem(key, String(value)); }"
    )


def find_browser() -> str | None:
    """Path to a Chromium-family browser, or None."""
    for path in _BROWSER_CANDIDATES:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    for name in _BROWSER_NAMES:
        found = shutil.which(name)
        if found:
            return found
    return None


@dataclass
class PortalWindow:
    """A browser window opened by :func:`open_signed_in_portal`."""

    process: subprocess.Popen[bytes]
    port: int
    profile_dir: str

    def evaluate(self, expression: str) -> object:
        """Run ``expression`` in the portal page and return its value."""
        ws_url = _page_websocket(self.port)
        client = _CdpClient(ws_url)
        try:
            result = client.call(
                "Runtime.evaluate",
                {"expression": expression, "returnByValue": True, "awaitPromise": True},
            )
        finally:
            client.close()
        remote = (result or {}).get("result") or {}
        if remote.get("subtype") == "error" or "exceptionDetails" in (result or {}):
            details = (result or {}).get("exceptionDetails") or remote
            raise BhoonidhiError(f"Portal page rejected the check: {details}")
        return remote.get("value")

    def close(self) -> None:
        """Stop the browser and delete the throwaway profile."""
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        shutil.rmtree(self.profile_dir, ignore_errors=True)


def open_signed_in_portal(
    session: SessionSchema,
    *,
    browser: str | None = None,
    headless: bool = False,
    home_url: str = PORTAL_HOME,
) -> PortalWindow:
    """Open Browse & Order in its own browser window, already signed in.

    Uses a fresh profile directory so this does not touch the user's
    everyday Chrome profile. The process is left running; call
    :meth:`PortalWindow.close` to stop a window you opened for a test.

    Raises:
        BhoonidhiAuthError: if the session has no token or user id.
        BhoonidhiError: if no supported browser is installed, or it exits
            before the home page loads.
    """
    script = portal_seed_script(portal_storage(session))
    executable = browser or find_browser()
    if not executable:
        raise BhoonidhiError(
            "Couldn't find Chrome, Edge, or Chromium. Install one of those "
            "to open the portal from the CLI."
        )

    port = _free_port()
    profile = tempfile.mkdtemp(prefix="bhd-portal-")
    log_path = os.path.join(profile, "browser.log")
    args = [
        executable,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        "about:blank",
    ]
    if headless:
        args.insert(-1, "--headless=new")
        args.insert(-1, "--disable-gpu")

    try:
        with open(log_path, "wb") as log:
            process = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
    except OSError as exc:
        shutil.rmtree(profile, ignore_errors=True)
        raise BhoonidhiError(f"Couldn't start the browser: {exc}") from exc

    window = PortalWindow(process=process, port=port, profile_dir=profile)
    try:
        ws_url = _page_websocket(port, process=process, log_path=log_path)
        client = _CdpClient(ws_url)
        try:
            client.call("Page.enable")
            client.call("Page.addScriptToEvaluateOnNewDocument", {"source": script})
            client.call("Page.navigate", {"url": home_url})
            _wait_until_loaded(client, process, log_path)
        finally:
            client.close()
    except Exception:
        window.close()
        raise
    return window


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _page_websocket(
    port: int,
    *,
    process: subprocess.Popen[bytes] | None = None,
    log_path: str | None = None,
    timeout: float = 20,
) -> str:
    deadline = time.time() + timeout
    last_error = "browser debugging port did not open"
    while time.time() < deadline:
        if process is not None and process.poll() is not None:
            raise BhoonidhiError(
                "Browser exited before the portal opened.\n" + _tail(log_path)
            )
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/json/list", timeout=1
            ) as response:
                targets = json.loads(response.read().decode())
        except (
            urllib.error.URLError,
            TimeoutError,
            json.JSONDecodeError,
            OSError,
        ) as exc:
            last_error = str(exc)
            time.sleep(0.1)
            continue
        for target in targets:
            if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
                return str(target["webSocketDebuggerUrl"])
        time.sleep(0.1)
    raise BhoonidhiError(f"Browser did not open a page ({last_error}).")


def _wait_until_loaded(
    client: _CdpClient,
    process: subprocess.Popen[bytes],
    log_path: str,
    timeout: float = 30,
) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            raise BhoonidhiError(
                "Browser exited before the portal opened.\n" + _tail(log_path)
            )
        result = client.call(
            "Runtime.evaluate",
            {"expression": "document.readyState", "returnByValue": True},
        )
        state = ((result or {}).get("result") or {}).get("value")
        if state == "complete":
            return
        time.sleep(0.2)
    raise BhoonidhiError("Browse & Order did not finish loading.")


def _tail(path: str | None, limit: int = 20) -> str:
    if not path or not os.path.exists(path):
        return ""
    with open(path, "rb") as handle:
        data = handle.read().decode("utf-8", errors="replace")
    lines = [line for line in data.splitlines() if line.strip()]
    return "\n".join(lines[-limit:])


class _CdpClient:
    """A tiny Chrome DevTools client. Speaks just enough WebSocket to evaluate."""

    def __init__(self, ws_url: str) -> None:
        parsed = urlparse(ws_url)
        if parsed.hostname is None or parsed.port is None:
            raise BhoonidhiError(f"Bad browser debugging URL: {ws_url}")
        self._sock = socket.create_connection(
            (parsed.hostname, parsed.port), timeout=20
        )
        key = _ws_key()
        path = parsed.path or "/"
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {parsed.hostname}:{parsed.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            f"Origin: http://{parsed.hostname}:{parsed.port}\r\n"
            "\r\n"
        )
        self._sock.sendall(request.encode())
        header = b""
        while b"\r\n\r\n" not in header:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise BhoonidhiError("Browser closed the debugging connection.")
            header += chunk
        status = header.split(b"\r\n", 1)[0]
        if b" 101 " not in status:
            raise BhoonidhiError(
                "Browser refused the debugging connection: "
                + status.decode("utf-8", errors="replace")
            )
        self._next_id = 0

    def call(
        self, method: str, params: dict | None = None, timeout: float = 20
    ) -> dict:
        self._next_id += 1
        message_id = self._next_id
        _ws_send(
            self._sock,
            json.dumps({"id": message_id, "method": method, "params": params or {}}),
        )
        deadline = time.time() + timeout
        while time.time() < deadline:
            self._sock.settimeout(max(0.1, deadline - time.time()))
            try:
                payload = _ws_recv(self._sock)
            except TimeoutError:
                continue
            message = json.loads(payload)
            if message.get("id") != message_id:
                continue
            if "error" in message:
                raise BhoonidhiError(f"{method} failed: {message['error']}")
            return message.get("result") or {}
        raise BhoonidhiError(f"{method} timed out.")

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass


def _ws_key() -> str:
    import base64

    return base64.b64encode(os.urandom(16)).decode()


def _ws_send(sock: socket.socket, text: str, opcode: int = 0x1) -> None:
    data = text.encode()
    mask = os.urandom(4)
    header = bytearray([0x80 | opcode])
    length = len(data)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack(">H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack(">Q", length))
    header.extend(mask)
    header.extend(byte ^ mask[index % 4] for index, byte in enumerate(data))
    sock.sendall(header)


def _ws_recv(sock: socket.socket) -> str:
    while True:
        header = _read(sock, 2)
        opcode = header[0] & 0x0F
        masked = header[1] & 0x80
        length = header[1] & 0x7F
        if length == 126:
            length = struct.unpack(">H", _read(sock, 2))[0]
        elif length == 127:
            length = struct.unpack(">Q", _read(sock, 8))[0]
        mask = _read(sock, 4) if masked else b""
        payload = _read(sock, length) if length else b""
        if mask:
            payload = bytes(
                byte ^ mask[index % 4] for index, byte in enumerate(payload)
            )
        if opcode == 0x9:  # ping
            _ws_send(sock, payload.decode("utf-8", errors="replace"), opcode=0xA)
            continue
        if opcode == 0x8:
            raise BhoonidhiError("Browser closed the debugging connection.")
        if opcode == 0x1:
            return payload.decode()


def _read(sock: socket.socket, count: int) -> bytes:
    buf = b""
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            raise BhoonidhiError("Browser closed the debugging connection.")
        buf += chunk
    return buf
