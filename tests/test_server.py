import asyncio
import json
import os
import queue
import ssl
import tempfile
import threading
import time
import unittest
from pathlib import Path

import websockets
from cryptography.hazmat.primitives import serialization
from PIL import Image

from server.pc_connect import (
    EventRateLimiter,
    PairingServer,
    PairingRequest,
    PcConnectWindow,
    PotPlayerControlError,
    ProtocolError,
    POTPLAYER_SHORTCUTS,
    PLAYER_KEY_CODES,
    PLAYER_MODIFIER_CODES,
    WindowsInput,
    make_certificate,
    save_pairing_qr,
    validate_event,
)


class FakeWidget:
    def __init__(self) -> None:
        self.options: dict[str, object] = {}
        self.is_packed = False
        self.exists = True

    def configure(self, **options: object) -> None:
        self.options.update(options)

    def pack(self, **_options: object) -> None:
        self.is_packed = True

    def pack_forget(self) -> None:
        self.is_packed = False

    def lift(self) -> None:
        pass

    def winfo_exists(self) -> bool:
        return self.exists

    def after(self, _delay: int, _callback) -> None:
        pass


class ValidateEventTests(unittest.TestCase):
    def test_accepts_supported_mouse_and_keyboard_events(self):
        events = [
            {"type": "move", "dx": -12.5, "dy": 9},
            {"type": "scroll", "dy": -1},
            {"type": "click", "button": "right"},
            {"type": "text", "text": "Hi 🙂"},
            {"type": "key", "key": "ARROW_LEFT"},
        ]

        for event in events:
            with self.subTest(event=event):
                self.assertEqual(validate_event(json.dumps(event)), event)

    def test_rejects_unknown_events_and_buttons(self):
        for event in (
            {"type": "launch"},
            {"type": "click", "button": "unsupported"},
            {"type": "click", "button": []},
            {"type": "key", "key": "CONTROL"},
            {"type": "key", "key": []},
        ):
            with self.subTest(event=event):
                with self.assertRaises(ProtocolError):
                    validate_event(json.dumps(event))

    def test_rejects_non_finite_and_oversized_motion(self):
        for event in (
            {"type": "move", "dx": float("nan"), "dy": 0},
            {"type": "move", "dx": 501, "dy": 0},
            {"type": "scroll", "dy": float("inf")},
            {"type": "move", "dx": True, "dy": 0},
        ):
            with self.subTest(event=event):
                with self.assertRaises(ProtocolError):
                    validate_event(json.dumps(event))

    def test_rejects_oversized_text_and_control_characters(self):
        for value in ("x" * 101, "\x01"):
            with self.subTest(value_length=len(value)):
                with self.assertRaises(ProtocolError):
                    validate_event(json.dumps({"type": "text", "text": value}))

    def test_accepts_only_named_potplayer_actions(self):
        for action in POTPLAYER_SHORTCUTS:
            with self.subTest(action=action):
                self.assertEqual(
                    validate_event(json.dumps({"type": "potplayer", "action": action})),
                    {"type": "potplayer", "action": action},
                )

        for event in (
            {"type": "potplayer", "action": "run"},
            {"type": "potplayer", "action": ["play_pause"]},
            {"type": "potplayer", "key": "DELETE"},
        ):
            with self.subTest(event=event):
                with self.assertRaises(ProtocolError):
                    validate_event(json.dumps(event))


class PotPlayerHotkeyTests(unittest.TestCase):
    def test_requested_video_position_chords_match_ctrl_numpad_shortcuts(self):
        self.assertEqual(POTPLAYER_SHORTCUTS["video_position_up"], (("CTRL",), "NUMPAD8"))
        self.assertEqual(POTPLAYER_SHORTCUTS["video_position_down"], (("CTRL",), "NUMPAD2"))
        self.assertEqual(POTPLAYER_SHORTCUTS["video_position_reset"], (("CTRL",), "NUMPAD5"))

    def test_sends_modifier_key_and_releases_in_reverse_order(self):
        input_device = WindowsInput.__new__(WindowsInput)
        input_device._find_potplayer_window = lambda: ("potplayer-window", 1234)
        input_device._activate_potplayer = lambda _window, _process_id: None
        input_device._keyboard = lambda *, code=0, scan_code=0, flags=0: (code, flags)
        sent_inputs: list[tuple[int, int]] = []
        input_device._send = lambda *events: sent_inputs.extend(events)

        input_device.send_potplayer_action("video_position_up")

        self.assertEqual(
            sent_inputs,
            [
                (PLAYER_MODIFIER_CODES["CTRL"], 0),
                (PLAYER_KEY_CODES["NUMPAD8"], 0),
                (PLAYER_KEY_CODES["NUMPAD8"], 0x0002),
                (PLAYER_MODIFIER_CODES["CTRL"], 0x0002),
            ],
        )

    def test_fails_visibly_when_potplayer_is_not_running(self):
        input_device = WindowsInput.__new__(WindowsInput)
        input_device._find_potplayer_window = lambda: None

        with self.assertRaisesRegex(PotPlayerControlError, "PotPlayer is not running"):
            input_device.send_potplayer_action("play_pause")


class EventRateLimiterTests(unittest.TestCase):
    def test_limits_events_per_interval_and_resets(self):
        limiter = EventRateLimiter(limit=2, interval=1.0)
        started = time.monotonic()
        self.assertTrue(limiter.allow(now=started))
        self.assertTrue(limiter.allow(now=started + 0.1))
        self.assertFalse(limiter.allow(now=started + 0.2))
        self.assertTrue(limiter.allow(now=started + 1.0))


class CertificateTests(unittest.TestCase):
    def test_certificate_has_a_valid_hex_sha256_fingerprint(self):
        certificate, private_key, fingerprint = make_certificate("192.168.1.42")

        self.assertTrue(certificate.startswith(b"-----BEGIN CERTIFICATE-----"))
        self.assertTrue(private_key.startswith(b"-----BEGIN PRIVATE KEY-----"))
        self.assertEqual(len(fingerprint), 64)
        self.assertEqual(fingerprint.lower(), fingerprint)
        self.assertTrue(all(character in "0123456789abcdef" for character in fingerprint))


class PairingQrTests(unittest.TestCase):
    def test_saves_pairing_code_as_a_png(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            image_path = Path(temporary_directory) / "pairing.png"

            save_pairing_qr('{"url":"wss://192.168.1.42:8765"}', str(image_path))

            self.assertTrue(image_path.is_file())
            with Image.open(image_path) as image:
                self.assertEqual(image.format, "PNG")
                self.assertGreater(image.width, 0)
                self.assertGreater(image.height, 0)


class PairingServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_time_secret_requires_pc_approval_before_input(self):
        events: queue.Queue[tuple[str, object]] = queue.Queue()
        received_inputs: queue.Queue[dict[str, object]] = queue.Queue()

        class InputSink:
            def handle(self, event):
                if event.get("action") == "play_pause":
                    raise PotPlayerControlError(
                        "PotPlayer is not running. Open a video in PotPlayer and try again."
                    )
                received_inputs.put(event)

        with tempfile.TemporaryDirectory() as temporary_directory:
            certificate, private_key, _ = make_certificate("127.0.0.1")
            certificate_path = Path(temporary_directory) / "certificate.pem"
            private_key_path = Path(temporary_directory) / "private-key.pem"
            certificate_path.write_bytes(certificate)
            private_key_path.write_bytes(private_key)
            ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ssl_context.load_cert_chain(certificate_path, private_key_path)

            server = PairingServer(
                "127.0.0.1",
                "ab" * 32,
                ssl_context,
                InputSink(),
                events,
                port=0,
            )
            server_task = asyncio.create_task(server.run())
            try:
                status, port = await asyncio.to_thread(events.get, True, 5)
                self.assertEqual(status, "started")
                client_context = ssl._create_unverified_context()
                async with websockets.connect(
                    f"wss://127.0.0.1:{port}",
                    ssl=client_context,
                ) as client:
                    await client.send(json.dumps({"type": "pair", "token": "wrong"}))
                    with self.assertRaises(websockets.exceptions.ConnectionClosed):
                        await client.recv()
                    self.assertEqual(events.get_nowait(), ("connection-attempt", None))
                    rejected_name, rejected_message = events.get_nowait()
                    self.assertEqual(rejected_name, "pairing-rejected")
                    self.assertIn("current QR code", rejected_message)
                    self.assertFalse(server._approval_pending)

                async with websockets.connect(
                    f"wss://127.0.0.1:{port}",
                    ssl=client_context,
                ) as client:
                    await client.send(json.dumps({"type": "pair", "token": "ab" * 32}))
                    self.assertEqual(
                        await asyncio.to_thread(events.get, True, 5),
                        ("connection-attempt", None),
                    )
                    request_name, request = await asyncio.to_thread(events.get, True, 5)
                    self.assertEqual(request_name, "pairing-request")
                    server.approve(request, True)
                    self.assertEqual(json.loads(await client.recv()), {"type": "paired"})
                    await client.send(
                        json.dumps(
                            {"type": "potplayer", "action": "play_pause"}
                        )
                    )
                    player_error = json.loads(await client.recv())
                    self.assertEqual(player_error["type"], "player_error")
                    self.assertIn("PotPlayer is not running", player_error["message"])
                    await client.send(json.dumps({"type": "move", "dx": 2, "dy": -3}))
                    self.assertEqual(
                        await asyncio.to_thread(received_inputs.get, True, 5),
                        {"type": "move", "dx": 2.0, "dy": -3.0},
                    )
            finally:
                server.stop()
                await asyncio.wait_for(server_task, timeout=5)


class PairingApprovalUiTests(unittest.TestCase):
    def test_pairing_request_shows_persistent_approve_and_reject_controls(self):
        approval = PcConnectWindow.__new__(PcConnectWindow)
        approval.events = queue.Queue()
        approval.root = FakeWidget()
        approval.status = FakeWidget()
        approval.approval_panel = FakeWidget()
        approval.approval_message = FakeWidget()
        approval.pending_pairing_request = None
        approval.server = object()

        request = PairingRequest("a1b2c3d4", threading.Event())
        approval.events.put(("pairing-request", request))

        approval._poll_events()

        self.assertIs(approval.pending_pairing_request, request)
        self.assertTrue(approval.approval_panel.is_packed)
        self.assertIn("a1b2c3d4", approval.approval_message.options["text"])
        self.assertEqual(
            approval.status.options["text"],
            "Approve or reject the phone in this window.",
        )
        self.assertFalse(request.decision.is_set())

    def test_approval_click_answers_the_waiting_pairing_request(self):
        approval = PcConnectWindow.__new__(PcConnectWindow)
        approval.approval_panel = FakeWidget()
        approval.status = FakeWidget()
        request = PairingRequest("a1b2c3d4", threading.Event())
        approval.pending_pairing_request = request

        class FakeServer:
            decision: tuple[PairingRequest, bool] | None = None

            def approve(self, pairing_request: PairingRequest, approved: bool) -> None:
                self.decision = (pairing_request, approved)
                pairing_request.approved = approved
                pairing_request.decision.set()

        server = FakeServer()
        approval.server = server

        approval._respond_to_pairing(True)

        self.assertEqual(server.decision, (request, True))
        self.assertTrue(request.decision.is_set())
        self.assertFalse(approval.approval_panel.is_packed)
        self.assertIsNone(approval.pending_pairing_request)
        self.assertEqual(approval.status.options["text"], "Pairing approved. Connecting the phone…")


if __name__ == "__main__":
    unittest.main()
