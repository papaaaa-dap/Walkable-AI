import io
import json
import ssl
import tempfile
import threading
import unittest
from http.client import HTTPSConnection
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
import qrcode
from PIL import Image

from analisis_langsung import assess
from mobile import certificate, make_server
from mobile_data import location


class Mobile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.enterContext(patch("mobile_data.ARCHIVE", self.home / "arsip"))
        ip = "127.0.0.1"
        cert, key = certificate(ip, self.home)
        server = self.server = make_server(ip, 0, cert, key)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        ctx = ssl.create_default_context(cafile=str(cert))
        ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
        self.http = HTTPSConnection(ip, server.server_port, context=ctx, timeout=5)
        self.addCleanup(self.http.close)
        self.auth = {"X-Device":"a"*48, "X-Session":server.token}

    def call(self, path, body=None, code=200, **headers):
        self.http.request("POST" if body is not None else "GET", path, body, {**self.auth, **headers})
        response = self.http.getresponse()
        data = response.read()
        self.assertEqual(response.status, code, data[:150])
        return data

    def test_qr_dan_akses(self):
        img = qrcode.make(self.server.url, box_size=7, border=4).get_image().convert("L")
        url, _, _ = cv2.QRCodeDetector().detectAndDecode(np.asarray(img))
        self.assertEqual(url, self.server.url)
        self.assertNotIn(self.server.token.encode(), self.call("/"))
        self.call("/api/session", code=401, **{"X-Session":"expired"})
        self.call("/api/session", code=401, **{"X-Device":"../data"})
        self.assertFalse(self.server.connected.is_set())
        self.call("/api/session")
        self.assertTrue(self.server.connected.is_set())
        self.call("/../.mobile-tls/127.0.0.1.key", code=404)
        self.call("/api/gallery", b"not a photo", code=400)
        for gps in ("NaN,0,1", "23,188,4", "-7,112,-1"):
            with self.assertRaises(ValueError):
                location(gps)

    def test_arsip_dan_privasi(self):
        image = Image.new("RGB",(160,120), "white")
        output = io.BytesIO()
        image.save(output, format="JPEG")
        labels = np.zeros((120,160),np.uint8)
        labels[:,22:142] = 11
        model = assess(image, labels, [dict(kategori="Motor",kotak=[45,30,78,95])])
        with patch("mobile_data.analyze", return_value=model):
            data = json.loads(self.call("/api/live", output.getvalue()))
            self.assertEqual(data["obstacles"], 1)
            self.assertEqual(data["boxes"][0]["color"], "#2563EB")
            self.assertFalse((self.home / "arsip").exists())
            saved = json.loads(self.call("/api/camera", output.getvalue(), **{"X-Location":"-7.1,112.2,6"}))
        self.assertEqual(saved["gps"]["accuracy"],6)
        self.assertEqual(json.loads(self.call("/api/history")), [saved])
        self.assertTrue(self.call("/api/photo/"+saved["id"]).startswith(b"\xff\xd8"))
        self.assertTrue(self.call("/api/report/all").startswith(b"%PDF-"))
        self.auth["X-Device"] = "b"*48
        self.assertEqual(json.loads(self.call("/api/history")), [])
        self.call("/api/photo/"+saved["id"], code=404)
        self.call("/api/report/"+saved["id"], code=404)

    def test_upload_dan_rekam_video(self):
        video_path = self.home / "uji.mp4"
        writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"mp4v"), 4, (160, 120))
        frame = np.full((120, 160, 3), 255, dtype=np.uint8)
        for _ in range(8):
            writer.write(frame)
        writer.release()
        payload = video_path.read_bytes()
        labels = np.zeros((120, 160), np.uint8)
        labels[:, 22:142] = 11
        model = assess(Image.new("RGB", (160, 120), "white"), labels, [dict(kategori="Motor", kotak=[45, 30, 78, 95])])
        with patch("mobile_data.analyze", return_value=model):
            saved = json.loads(self.call("/api/video-gallery", payload, **{"Content-Type": "video/mp4"}))
            rec = json.loads(self.call("/api/video-record", payload, **{"Content-Type": "video/mp4"}))
        self.assertEqual(saved["media_type"], "video")
        self.assertEqual(saved["source"], "video-gallery")
        self.assertEqual(rec["source"], "video-record")
        self.assertEqual(saved["condition"], "Deteksi berhasil")
        self.assertIn("Motor", saved["hazards"])
        self.assertTrue(self.call("/api/photo/" + saved["id"]).startswith(b"\xff\xd8"))
        self.assertTrue(self.call("/api/report/" + saved["id"]).startswith(b"%PDF-"))


if __name__ == "__main__":
    unittest.main()
