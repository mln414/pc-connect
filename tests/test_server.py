import asyncio
import json
import os
import queue
import ssl
import tempfile
import time
import unittest
from pathlib import Path

import websockets
from cryptography.hazmat.primitives import serialization
from PIL import Image

from server.pc_connect import (
    EventRateLimiter,
    PairingServer,
    ProtocolError,
    make_certificate,
    save_pairing_qr,
    validate_event,
)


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
                    self.assertTrue(events.empty())
                    self.assertFalse(server._approval_pending)

                async with websockets.connect(
                    f"wss://127.0.0.1:{port}",
                    ssl=client_context,
                ) as client:
                    await client.send(json.dumps({"type": "pair", "token": "ab" * 32}))
                    request_name, request = await asyncio.to_thread(events.get, True, 5)
                    self.assertEqual(request_name, "pairing-request")
                    server.approve(request, True)
                    self.assertEqual(json.loads(await client.recv()), {"type": "paired"})
                    await client.send(json.dumps({"type": "move", "dx": 2, "dy": -3}))
                    self.assertEqual(
                        await asyncio.to_thread(received_inputs.get, True, 5),
                        {"type": "move", "dx": 2.0, "dy": -3.0},
                    )
            finally:
                server.stop()
                await asyncio.wait_for(server_task, timeout=5)


if __name__ == "__main__":
    unittest.main()
