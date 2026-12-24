from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import math
import os
import queue
import secrets
import socket
import ssl
import tempfile
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from tkinter import messagebox, ttk
from typing import Any

import qrcode
import websockets
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from PIL import ImageTk
from websockets.asyncio.server import ServerConnection


PORT = 8765
PAIRING_LIFETIME_SECONDS = 300
MAX_EVENTS_PER_SECOND = 120

POTPLAYER_SHORTCUTS: dict[str, tuple[tuple[str, ...], str]] = {
    "play_pause": ((), "SPACE"),
    "seek_backward": ((), "LEFT"),
    "seek_forward": ((), "RIGHT"),
    "previous_file": ((), "PAGE_UP"),
    "next_file": ((), "PAGE_DOWN"),
    "volume_down": ((), "DOWN"),
    "volume_up": ((), "UP"),
    "mute": ((), "M"),
    "fullscreen": (("ALT",), "ENTER"),
    "speed_down": ((), "Z"),
    "speed_reset": ((), "X"),
    "speed_up": ((), "C"),
    "brightness_down": ((), "NUMPAD2"),
    "brightness_reset": ((), "NUMPAD5"),
    "brightness_up": ((), "NUMPAD8"),
    "video_position_down": (("CTRL",), "NUMPAD2"),
    "video_position_reset": (("CTRL",), "NUMPAD5"),
    "video_position_up": (("CTRL",), "NUMPAD8"),
    "subtitle_toggle": (("ALT",), "H"),
    "subtitle_position_down": (("ALT",), "NUMPAD2"),
    "subtitle_position_reset": (("ALT",), "NUMPAD5"),
    "subtitle_position_up": (("ALT",), "NUMPAD8"),
    "subtitle_size_down": (("ALT",), "PAGE_DOWN"),
    "subtitle_size_up": (("ALT",), "PAGE_UP"),
    "audio_track_menu": ((), "A"),
    "subtitle_track_menu": ((), "S"),
    "track_up": ((), "UP"),
    "track_down": ((), "DOWN"),
    "track_select": ((), "ENTER"),
    "track_cancel": ((), "ESCAPE"),
}

PLAYER_KEY_CODES = {
    "SPACE": 0x20,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "PAGE_UP": 0x21,
    "PAGE_DOWN": 0x22,
    "ENTER": 0x0D,
    "ESCAPE": 0x1B,
    "A": 0x41,
    "C": 0x43,
    "H": 0x48,
    "M": 0x4D,
    "S": 0x53,
    "X": 0x58,
    "Z": 0x5A,
    "NUMPAD2": 0x62,
    "NUMPAD5": 0x65,
    "NUMPAD8": 0x68,
}
PLAYER_MODIFIER_CODES = {"CTRL": 0x11, "ALT": 0x12}
POTPLAYER_PROCESS_NAMES = {
    "potplayer.exe",
    "potplayer64.exe",
    "potplayermini.exe",
    "potplayermini64.exe",
}


class ProtocolError(ValueError):
    pass


class PotPlayerControlError(RuntimeError):
    pass


class EventRateLimiter:
    def __init__(
        self, limit: int = MAX_EVENTS_PER_SECOND, interval: float = 1.0
    ) -> None:
        self._limit = limit
        self._interval = interval
        self._started = time.monotonic()
        self._count = 0

    def allow(self, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        if current - self._started >= self._interval:
            self._started = current
            self._count = 0
        if self._count >= self._limit:
            return False
        self._count += 1
        return True


def _bounded_number(value: Any, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProtocolError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ProtocolError(f"{name} is outside its allowed range")
    return number


def validate_event(payload: str) -> dict[str, Any]:
    try:
        event = json.loads(payload)
    except json.JSONDecodeError as error:
        raise ProtocolError("Invalid event JSON") from error
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise ProtocolError("Expected an input event")

    event_type = event["type"]
    if event_type == "move":
        return {
            "type": "move",
            "dx": _bounded_number(event.get("dx"), "dx", -500.0, 500.0),
            "dy": _bounded_number(event.get("dy"), "dy", -500.0, 500.0),
        }
    if event_type == "scroll":
        return {"type": "scroll", "dy": _bounded_number(event.get("dy"), "dy", -10, 10)}
    if event_type == "click":
        button = event.get("button")
        if not isinstance(button, str) or button not in {"left", "right", "middle"}:
            raise ProtocolError("Unsupported mouse button")
        return {"type": "click", "button": button}
    if event_type == "text":
        text = event.get("text")
        if not isinstance(text, str) or not 1 <= len(text) <= 100:
            raise ProtocolError("Text must contain between 1 and 100 characters")
        if any(
            (ord(character) < 0x20 and character not in "\t\n\r")
            or 0xD800 <= ord(character) <= 0xDFFF
            for character in text
        ):
            raise ProtocolError("Text contains unsupported control characters")
        return {"type": "text", "text": text}
    if event_type == "key":
        key = event.get("key")
        allowed_keys = {
            "BACKSPACE",
            "DELETE",
            "ENTER",
            "TAB",
            "ESCAPE",
            "HOME",
            "END",
            "ARROW_LEFT",
            "ARROW_RIGHT",
            "ARROW_UP",
            "ARROW_DOWN",
            "PAGE_UP",
            "PAGE_DOWN",
        }
        if not isinstance(key, str) or key not in allowed_keys:
            raise ProtocolError("Unsupported key")
        return {"type": "key", "key": key}
    if event_type == "potplayer":
        action = event.get("action")
        if not isinstance(action, str) or action not in POTPLAYER_SHORTCUTS:
            raise ProtocolError("Unsupported PotPlayer control")
        return {"type": "potplayer", "action": action}
    raise ProtocolError("Unsupported event type")


def make_certificate(host: str) -> tuple[bytes, bytes, str]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "PC Connect")])
    now = datetime.now(timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=2))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(host))]),
            critical=False,
        )
    )
    certificate = builder.sign(private_key, hashes.SHA256())
    certificate_pem = certificate.public_bytes(serialization.Encoding.PEM)
    private_key_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    fingerprint = hashlib.sha256(
        certificate.public_bytes(serialization.Encoding.DER)
    ).hexdigest()
    return certificate_pem, private_key_pem, fingerprint


def local_ipv4_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route_probe:
        route_probe.connect(("192.0.2.1", 80))
        address = route_probe.getsockname()[0]
    if not ipaddress.ip_address(address).is_private:
        raise RuntimeError("The active network interface is not a private network.")
    return address


def save_pairing_qr(payload: str, image_path: str) -> None:
    qr = qrcode.QRCode(box_size=4, border=4)
    qr.add_data(payload)
    qr.make(fit=True)
    qr.make_image(fill_color="black", back_color="white").save(image_path)


class WindowsInput:
    _KEYS = {
        "BACKSPACE": 0x08,
        "TAB": 0x09,
        "ENTER": 0x0D,
        "ESCAPE": 0x1B,
        "HOME": 0x24,
        "ARROW_LEFT": 0x25,
        "ARROW_UP": 0x26,
        "ARROW_RIGHT": 0x27,
        "ARROW_DOWN": 0x28,
        "DELETE": 0x2E,
        "PAGE_UP": 0x21,
        "PAGE_DOWN": 0x22,
        "END": 0x23,
    }

    def __init__(self) -> None:
        if os.name != "nt":
            raise RuntimeError("PC Connect input control is supported on Windows only.")
        import ctypes
        from ctypes import wintypes

        self._ctypes = ctypes
        self._wintypes = wintypes

        class MouseInput(ctypes.Structure):
            _fields_ = [
                ("dx", wintypes.LONG),
                ("dy", wintypes.LONG),
                ("mouse_data", wintypes.DWORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("extra_info", ctypes.POINTER(wintypes.ULONG)),
            ]

        class KeyboardInput(ctypes.Structure):
            _fields_ = [
                ("virtual_key", wintypes.WORD),
                ("scan_code", wintypes.WORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("extra_info", ctypes.POINTER(wintypes.ULONG)),
            ]

        class HardwareInput(ctypes.Structure):
            _fields_ = [
                ("message", wintypes.DWORD),
                ("param_l", wintypes.WORD),
                ("param_h", wintypes.WORD),
            ]

        class InputUnion(ctypes.Union):
            _fields_ = [
                ("mouse", MouseInput),
                ("keyboard", KeyboardInput),
                ("hardware", HardwareInput),
            ]

        class Input(ctypes.Structure):
            _anonymous_ = ("union",)
            _fields_ = [("type", wintypes.DWORD), ("union", InputUnion)]

        class Point(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        self._mouse_input = MouseInput
        self._keyboard_input = KeyboardInput
        self._input = Input
        self._point = Point
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._configure_window_api(wintypes)

    def _configure_window_api(self, wintypes: Any) -> None:
        ctypes = self._ctypes
        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
        )
        self._enum_windows_callback_type = callback_type
        self._user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        self._user32.EnumWindows.restype = wintypes.BOOL
        self._user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        self._user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self._user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self._user32.IsWindowVisible.restype = wintypes.BOOL
        self._user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self._user32.GetWindowTextLengthW.restype = ctypes.c_int
        self._user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        self._user32.ShowWindow.restype = wintypes.BOOL
        self._user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        self._user32.SetForegroundWindow.restype = wintypes.BOOL
        self._user32.GetForegroundWindow.argtypes = []
        self._user32.GetForegroundWindow.restype = wintypes.HWND
        self._kernel32.OpenProcess.argtypes = [
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        ]
        self._kernel32.OpenProcess.restype = wintypes.HANDLE
        self._kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        self._kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel32.CloseHandle.restype = wintypes.BOOL

    def _send(self, *inputs: Any) -> None:
        ctypes = self._ctypes
        array = (self._input * len(inputs))(*inputs)
        sent = self._user32.SendInput(
            len(inputs), ctypes.byref(array), ctypes.sizeof(self._input)
        )
        if sent != len(inputs):
            raise ctypes.WinError(ctypes.get_last_error())

    def _mouse(self, flags: int, data: int = 0) -> Any:
        return self._input(
            type=0,
            mouse=self._mouse_input(
                dx=0, dy=0, mouse_data=data, flags=flags, time=0, extra_info=None
            ),
        )

    def _keyboard(self, *, code: int = 0, scan_code: int = 0, flags: int = 0) -> Any:
        return self._input(
            type=1,
            keyboard=self._keyboard_input(
                virtual_key=code,
                scan_code=scan_code,
                flags=flags,
                time=0,
                extra_info=None,
            ),
        )

    def _find_potplayer_window(self) -> tuple[Any, int] | None:
        ctypes = self._ctypes
        wintypes = self._wintypes
        matches: list[tuple[Any, int]] = []

        @self._enum_windows_callback_type
        def collect_window(window: Any, _parameter: int) -> bool:
            if not self._user32.IsWindowVisible(window):
                return True
            if self._user32.GetWindowTextLengthW(window) == 0:
                return True

            process_id = wintypes.DWORD()
            self._user32.GetWindowThreadProcessId(
                window,
                ctypes.byref(process_id),
            )
            handle = self._kernel32.OpenProcess(0x1000, False, process_id.value)
            if not handle:
                return True

            try:
                executable_path = ctypes.create_unicode_buffer(32768)
                path_length = wintypes.DWORD(len(executable_path))
                if self._kernel32.QueryFullProcessImageNameW(
                    handle,
                    0,
                    executable_path,
                    ctypes.byref(path_length),
                ):
                    executable_name = os.path.basename(executable_path.value).lower()
                    if executable_name in POTPLAYER_PROCESS_NAMES:
                        matches.append((window, process_id.value))
            finally:
                self._kernel32.CloseHandle(handle)
            return True

        if not self._user32.EnumWindows(collect_window, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        return matches[0] if matches else None

    def _activate_potplayer(self, window: Any, process_id: int) -> None:
        foreground = self._user32.GetForegroundWindow()
        foreground_pid = self._wintypes.DWORD()
        if foreground:
            self._user32.GetWindowThreadProcessId(
                foreground,
                self._ctypes.byref(foreground_pid),
            )
        if foreground_pid.value != process_id:
            self._user32.ShowWindow(window, 9)
            if not self._user32.SetForegroundWindow(window):
                raise PotPlayerControlError(
                    "Windows could not focus PotPlayer. Select PotPlayer on the PC and try the control again."
                )
            time.sleep(0.05)
            foreground = self._user32.GetForegroundWindow()
            foreground_pid = self._wintypes.DWORD()
            if foreground:
                self._user32.GetWindowThreadProcessId(
                    foreground,
                    self._ctypes.byref(foreground_pid),
                )
            if foreground_pid.value != process_id:
                raise PotPlayerControlError(
                    "PotPlayer did not become active. Select it on the PC and try the control again."
                )

    def send_potplayer_action(self, action: str) -> None:
        shortcut = POTPLAYER_SHORTCUTS.get(action)
        if shortcut is None:
            raise ProtocolError("Unsupported PotPlayer control")
        target = self._find_potplayer_window()
        if target is None:
            raise PotPlayerControlError(
                "PotPlayer is not running. Open a video in PotPlayer and try again."
            )
        window, process_id = target
        self._activate_potplayer(window, process_id)
        modifiers, key_name = shortcut
        key_code = PLAYER_KEY_CODES[key_name]
        modifier_codes = [PLAYER_MODIFIER_CODES[name] for name in modifiers]
        sequence = [self._keyboard(code=code) for code in modifier_codes]
        sequence.append(self._keyboard(code=key_code))
        sequence.append(self._keyboard(code=key_code, flags=0x0002))
        sequence.extend(
            self._keyboard(code=code, flags=0x0002)
            for code in reversed(modifier_codes)
        )
        self._send(*sequence)

    def handle(self, event: dict[str, Any]) -> None:
        user32 = self._user32
        if event["type"] == "move":
            point = self._point()
            if not user32.GetCursorPos(self._ctypes.byref(point)):
                raise self._ctypes.WinError(self._ctypes.get_last_error())
            min_x = user32.GetSystemMetrics(76)
            min_y = user32.GetSystemMetrics(77)
            x = max(
                min_x,
                min(
                    min_x + user32.GetSystemMetrics(78) - 1,
                    point.x + round(event["dx"] * 1.6),
                ),
            )
            y = max(
                min_y,
                min(
                    min_y + user32.GetSystemMetrics(79) - 1,
                    point.y + round(event["dy"] * 1.6),
                ),
            )
            if not user32.SetCursorPos(x, y):
                raise self._ctypes.WinError(self._ctypes.get_last_error())
            return
        if event["type"] == "scroll":
            self._send(self._mouse(0x0800, round(event["dy"] * 120) & 0xFFFFFFFF))
            return
        if event["type"] == "click":
            flags = {
                "left": (0x0002, 0x0004),
                "right": (0x0008, 0x0010),
                "middle": (0x0020, 0x0040),
            }[event["button"]]
            self._send(self._mouse(flags[0]), self._mouse(flags[1]))
            return
        if event["type"] == "key":
            key = self._KEYS[event["key"]]
            self._send(
                self._keyboard(code=key),
                self._keyboard(code=key, flags=0x0002),
            )
            return
        if event["type"] == "potplayer":
            self.send_potplayer_action(event["action"])
            return
        if event["type"] == "text":
            utf16_text = event["text"].encode("utf-16-le")
            for offset in range(0, len(utf16_text), 2):
                scan_code = int.from_bytes(utf16_text[offset:offset + 2], "little")
                self._send(
                    self._keyboard(scan_code=scan_code, flags=0x0004),
                    self._keyboard(scan_code=scan_code, flags=0x0004 | 0x0002),
                )


@dataclass
class PairingRequest:
    device_id: str
    decision: threading.Event
    approved: bool = False


class PairingServer:
    def __init__(
        self,
        host: str,
        token: str,
        ssl_context: ssl.SSLContext,
        input_sink: Any,
        ui_events: queue.Queue[tuple[str, Any]],
        port: int = PORT,
    ) -> None:
        self.host = host
        self.token = token
        self.port = port
        self.ssl_context = ssl_context
        self.input_sink = input_sink
        self.ui_events = ui_events
        self._approval_lock = asyncio.Lock()
        self._approval_pending = False
        self._client_connected = False
        self._token_consumed = False
        self._token_expires = time.monotonic() + PAIRING_LIFETIME_SECONDS
        self._stopping = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        async with websockets.serve(
            self._handle_connection,
            self.host,
            self.port,
            ssl=self.ssl_context,
            max_size=4096,
            max_queue=8,
            open_timeout=10,
            ping_interval=20,
            ping_timeout=20,
        ) as server:
            actual_port = server.sockets[0].getsockname()[1]
            self.ui_events.put(("started", actual_port))
            await asyncio.to_thread(self._stopping.wait)

    def stop(self) -> None:
        self._stopping.set()

    def approve(self, request: PairingRequest, approved: bool) -> None:
        request.approved = approved
        request.decision.set()

    async def _handle_connection(self, websocket: ServerConnection) -> None:
        self.ui_events.put(("connection-attempt", None))
        if time.monotonic() >= self._token_expires or self._token_consumed:
            self.ui_events.put(("pairing-rejected", "Pairing code expired. Restart PC Connect to scan a new code."))
            await websocket.close(1008, "Pairing code expired")
            return
        approved = False
        reserved = False
        try:
            payload = await asyncio.wait_for(websocket.recv(), timeout=10)
            if not isinstance(payload, str):
                raise ProtocolError("Expected a text pairing message")
            try:
                request_payload = json.loads(payload)
            except json.JSONDecodeError as error:
                raise ProtocolError("Invalid pairing request") from error
            if (
                not isinstance(request_payload, dict)
                or set(request_payload) != {"type", "token"}
                or request_payload["type"] != "pair"
                or not isinstance(request_payload["token"], str)
                or not secrets.compare_digest(request_payload["token"], self.token)
            ):
                self.ui_events.put((
                    "pairing-rejected",
                    "The pairing code was rejected. Restart PC Connect and scan its current QR code.",
                ))
                raise ProtocolError("Pairing credentials were rejected")

            async with self._approval_lock:
                if (
                    self._approval_pending
                    or self._client_connected
                    or self._token_consumed
                    or time.monotonic() >= self._token_expires
                ):
                    await websocket.close(1008, "PC Connect session is unavailable")
                    return
                self._approval_pending = True
                reserved = True

            request = PairingRequest(
                device_id=secrets.token_hex(4),
                decision=threading.Event(),
            )
            self.ui_events.put(("pairing-request", request))
            approval_timeout = max(0, self._token_expires - time.monotonic())
            if not await asyncio.to_thread(request.decision.wait, approval_timeout):
                self.ui_events.put((
                    "pairing-expired",
                    "The pairing code expired before approval. Restart PC Connect to scan a new code.",
                ))
                await websocket.close(1008, "Pairing code expired")
                return
            if not request.approved or time.monotonic() >= self._token_expires:
                await websocket.close(1008, "Pairing was not approved")
                return
            async with self._approval_lock:
                self._token_consumed = True
                self._client_connected = True
            approved = True
            await websocket.send(json.dumps({"type": "paired"}))
            self.ui_events.put(("connected", request.device_id))
            limiter = EventRateLimiter()
            async for message in websocket:
                if not isinstance(message, str) or not limiter.allow():
                    await websocket.close(1008, "Input rate limit exceeded")
                    return
                try:
                    event = validate_event(message)
                    try:
                        self.input_sink.handle(event)
                    except PotPlayerControlError as error:
                        await websocket.send(
                            json.dumps(
                                {"type": "player_error", "message": str(error)}
                            )
                        )
                except ProtocolError:
                    await websocket.close(1008, "Invalid input event")
                    return
        except asyncio.TimeoutError:
            self.ui_events.put((
                "pairing-timeout",
                "The phone connected but did not send its pairing request. Scan the current PC QR code again.",
            ))
            await websocket.close(1008, "Pairing request timed out")
        except ProtocolError:
            await websocket.close(1008, "Pairing credentials were rejected")
        except websockets.exceptions.ConnectionClosed:
            pass
        except Exception as error:
            self.ui_events.put(("server-error", str(error)))
            await websocket.close(1011, "PC input could not be applied")
        finally:
            if reserved:
                async with self._approval_lock:
                    self._approval_pending = False
                    if approved:
                        self._client_connected = False
                if approved:
                    self.ui_events.put(("disconnected", None))


class PcConnectWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("PC Connect")
        self.root.geometry("440x640")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.stop_event: threading.Event | None = None
        self.server: PairingServer | None = None
        self.temp_dir: tempfile.TemporaryDirectory[str] | None = None
        self.qr_image: ImageTk.PhotoImage | None = None
        self.pending_pairing_request: PairingRequest | None = None

        content = ttk.Frame(root, padding=24)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="PC Connect", font=("Segoe UI", 22, "bold")).pack()
        ttk.Label(
            content,
            text="Connect your phone to this PC on the same Wi-Fi network.",
            wraplength=360,
            justify="center",
        ).pack(pady=(8, 16))
        self.qr_label = ttk.Label(content)
        self.qr_label.pack(pady=8)
        self.status = ttk.Label(content, text="Starting secure local server…")
        self.status.pack(pady=12)
        ttk.Label(
            content,
            text="Scan this QR code from PC Connect on Android. Approve the pairing request here.",
            wraplength=360,
            justify="center",
        ).pack(pady=8)
        ttk.Label(
            content,
            text="Pairing is for this session only. Closing this window disconnects your phone.",
            wraplength=360,
            justify="center",
        ).pack(pady=4)
        self.approval_panel = ttk.LabelFrame(
            content,
            text="Phone pairing request",
            padding=12,
        )
        self.approval_message = ttk.Label(
            self.approval_panel,
            text="A phone wants to connect.",
            wraplength=340,
            justify="center",
        )
        self.approval_message.pack(pady=(0, 10))
        approval_buttons = ttk.Frame(self.approval_panel)
        approval_buttons.pack(fill="x")
        self.approve_button = ttk.Button(
            approval_buttons,
            text="Approve",
            command=lambda: self._respond_to_pairing(True),
        )
        self.approve_button.pack(side="left", expand=True, fill="x", padx=(0, 6))
        self.reject_button = ttk.Button(
            approval_buttons,
            text="Reject",
            command=lambda: self._respond_to_pairing(False),
        )
        self.reject_button.pack(side="left", expand=True, fill="x", padx=(6, 0))
        self.root.after(100, self._poll_events)
        self.root.after(100, self._start_server)

    def _start_server(self) -> None:
        try:
            host = local_ipv4_address()
            token = secrets.token_hex(32)
            certificate_pem, private_key_pem, fingerprint = make_certificate(host)
            self.temp_dir = tempfile.TemporaryDirectory(prefix="pc-connect-")
            certificate_path = os.path.join(self.temp_dir.name, "certificate.pem")
            key_path = os.path.join(self.temp_dir.name, "private-key.pem")
            with open(certificate_path, "wb") as file:
                file.write(certificate_pem)
            with open(key_path, "wb") as file:
                file.write(private_key_pem)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(certificate_path, key_path)
            qr_payload = json.dumps(
                {
                    "url": f"wss://{host}:{PORT}",
                    "pin": fingerprint,
                    "token": token,
                },
                separators=(",", ":"),
            )
            image_path = os.path.join(self.temp_dir.name, "pairing.png")
            save_pairing_qr(qr_payload, image_path)
            from PIL import Image

            with Image.open(image_path) as image:
                self.qr_image = ImageTk.PhotoImage(image.copy())
            self.qr_label.configure(image=self.qr_image)
            self.status.configure(text=f"Waiting for phone on {host}…")

            input_sink = WindowsInput()
            self.server = PairingServer(host, token, context, input_sink, self.events)
            self.stop_event = self.server._stopping
            threading.Thread(
                target=self._run_server, name="pc-connect-server", daemon=True
            ).start()
        except Exception as error:
            self.status.configure(text="Could not start the secure Wi-Fi server.")
            messagebox.showerror("PC Connect", str(error), parent=self.root)

    def _run_server(self) -> None:
        try:
            if self.server is None:
                raise RuntimeError("The server was not initialized.")
            asyncio.run(self.server.run())
        except Exception as error:
            self.events.put(("server-error", str(error)))

    def _respond_to_pairing(self, approved: bool) -> None:
        request = self.pending_pairing_request
        if request is None or self.server is None:
            return
        self.pending_pairing_request = None
        self.approval_panel.pack_forget()
        self.server.approve(request, approved)
        if approved:
            self.status.configure(text="Pairing approved. Connecting the phone…")
        else:
            self.status.configure(text="Pairing rejected. The phone cannot control this PC.")

    def _poll_events(self) -> None:
        try:
            while True:
                event_name, details = self.events.get_nowait()
                if event_name == "started":
                    self.status.configure(text=f"Waiting for phone on port {details}…")
                elif event_name == "connection-attempt":
                    self.status.configure(text="Phone reached the PC. Checking its pairing code…")
                elif event_name == "pairing-request":
                    self.pending_pairing_request = details
                    self.approval_message.configure(
                        text=f"Phone {details.device_id} is ready to pair and wants to control this PC."
                    )
                    self.approval_panel.pack(fill="x", pady=(16, 0))
                    self.approval_panel.lift()
                    self.status.configure(text="Approve or reject the phone in this window.")
                elif event_name == "pairing-rejected":
                    if self.pending_pairing_request is None:
                        self.status.configure(text=details)
                elif event_name == "pairing-timeout":
                    self.status.configure(text=details)
                elif event_name == "pairing-expired":
                    self.pending_pairing_request = None
                    self.approval_panel.pack_forget()
                    self.status.configure(text=details)
                elif event_name == "connected":
                    self.status.configure(text="Phone connected. This PC accepts its input.")
                elif event_name == "disconnected":
                    self.status.configure(text="Phone disconnected. Restart PC Connect to pair again.")
                elif event_name == "server-error":
                    self.status.configure(text="Connection stopped because of an error.")
                    messagebox.showerror("PC Connect", details, parent=self.root)
        except queue.Empty:
            pass
        if self.root.winfo_exists():
            self.root.after(100, self._poll_events)

    def close(self) -> None:
        if self.server is not None:
            self.server.stop()
        if self.temp_dir is not None:
            self.temp_dir.cleanup()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    PcConnectWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
