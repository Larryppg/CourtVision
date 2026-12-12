"""Local, synthetic invitations only. Never use a real room or invitation here."""
from base64 import b64decode
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlencode

import cv2
import numpy as np

from src.apps.server.invite_qr import lan_qr


class InviteQRTest(TestCase):
    def test_lan_only_fragment_round_trip(self):
        for origin, room, token in [
            ("http://192.168.2.25:5173", "a1" * 16, "test_-" * 7 + "1"),
            ("https://10.2.3.4", "模拟 & #", "token?+=/#"),
            ("http://172.16.0.1", "room", "invite"),
            ("https://172.31.1.1:65535", "room", "invite"),
        ]:
            with self.subTest(origin=origin):
                uri = lan_qr(origin, origin.split("://")[1], room, token)
                self.assertTrue(uri and uri.startswith("data:image/png;base64,"))
                image = b64decode(uri.split(",")[1], validate=True)
                pixels = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_GRAYSCALE)
                url, _, _ = cv2.QRCodeDetector().detectAndDecode(pixels)
                self.assertEqual(url, origin + "/#" + urlencode(dict(room=room, invite=token)))

    def test_loopback_public_other_private_and_malformed_origins(self):
        invalid = [
            "http://127.0.0.1:5173", "http://localhost", "http://[::1]", "http://0.0.0.0",
            "http://169.254.1.2", "https://8.8.8.8", "https://example.com", "http://100.64.1.2",
            "http://172.15.255.255", "http://172.32.0.1", "http://192.169.0.1",
            "http://192.168.1.1.example.com", "http://10.1", "http://10.0.0.256",
            "http://10.0.0.1:0", "http://10.0.0.1:", "http://10.0.0.1:65536",
            "http://10.0.0.1:bad", "http://user@10.0.0.1", "http://10.0.0.1/path",
            "http://10.0.0.1?", "http://10.0.0.1#test", "http://10.0.0.1\n",
            "ftp://10.0.0.1", "http://[", "null", "",
        ]
        with patch.object(cv2, "QRCodeEncoder_create") as encoder:
            for origin in invalid:
                with self.subTest(origin=origin):
                    self.assertIsNone(lan_qr(origin, origin.partition("://")[2].split("/")[0], "r", "t"))
            for host in ("", "10.0.0.1", "10.0.0.2:5173", "10.0.0.1:8000"):
                self.assertIsNone(lan_qr("http://10.0.0.1:5173", host, "r", "t"))
            self.assertIsNone(lan_qr(None, None, "r", "t"))
            self.assertIsNone(lan_qr("http://10.0.0.1", "10.0.0.1", "r", ""))
            encoder.assert_not_called()

    def test_encoder_unavailable_and_png_failure_return_no_image(self):
        args = ("http://10.0.0.1", "10.0.0.1", "room", "synthetic")
        with patch.object(cv2, "QRCodeEncoder_create", side_effect=RuntimeError("not installed")):
            self.assertIsNone(lan_qr(*args))
        with patch.object(cv2, "imencode", return_value=(False, None)):
            self.assertIsNone(lan_qr(*args))
