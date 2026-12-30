"""Opt-in tests against the installed, unmocked models and CPU OCR."""
from io import BytesIO
import os
from pathlib import Path
import unittest
import time
import threading
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.features.qualtrack.chat.index import ComplaintIndex
from app.main import create_app
from app.runtime.model_runtime import qualtrack_runtime, vision_runtime
from app.shared.vision.ocr import read_image_text
from test_system_boundaries import API, tracker


def label_image():
    image = Image.new("RGB", (1000, 300), "white")
    draw = ImageDraw.Draw(image)
    windows_font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf"
    font = ImageFont.truetype(str(windows_font) if windows_font.is_file() else "DejaVuSans.ttf", 100)
    draw.text((70, 80), "BATTERY 12345", fill="black", font=font)
    stream = BytesIO()
    image.save(stream, format="JPEG", quality=95)
    return stream.getvalue()


class LiveModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(create_app())
        cls.client.__enter__()
        cls.addClassCleanup(cls.client.__exit__, None, None, None)
        response = cls.client.post(API + "/complaints/import", files={"file": ("fixture.xlsx", tracker(6))})
        if response.status_code != 201:
            raise RuntimeError(response.text)

    def test_01_qwen_count_and_shop_scope(self):
        token = str(uuid4())
        session = API + f"/chat/sessions/{token}"
        response = self.client.post(session)
        self.assertEqual(response.status_code, 200, response.text)
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            state = self.client.post(session + "/heartbeat").json()
            if state.get("status") in {"ready", "failed"}:
                break
            time.sleep(2)
        try:
            self.assertEqual(state.get("status"), "ready", state)
            response = self.client.post(API + "/chat", json={"session_id": token,
                                        "question": "How many complaints are there in the current shop? Give the total count.",
                                        "filters": {"shop": "nexon"}})
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            self.assertEqual(result.get("total"), 1, result)
            self.assertEqual(result.get("filters", {}).get("shop"), "nexon")
            self.assertTrue(result.get("answer"))
        finally:
            self.client.post(session + "/end")

    def test_02_live_attachment_question(self):
        token = str(uuid4())
        session = API + f"/chat/sessions/{token}"
        self.assertEqual(self.client.post(session).status_code, 200)
        stop = threading.Event()

        def heartbeat():
            while not stop.wait(8):
                self.client.post(session + "/heartbeat")

        renew = threading.Thread(target=heartbeat, daemon=True)
        renew.start()
        try:
            csv = b"Part,Count\nBattery,4\nBattery,2\nConnector,3\n"
            uploaded = self.client.post(session + "/attachments", files={"file": ("parts.csv", csv)})
            self.assertEqual(uploaded.status_code, 201, uploaded.text)
            document = uploaded.json()["id"]
            response = self.client.post(API + "/chat", json={"session_id": token, "attachment_ids": [document],
                                        "question": "What is the sum of the Count column in the attached CSV?"})
            self.assertEqual(response.status_code, 200, response.text)
            answer = response.json()
            self.assertIn("9", answer.get("answer", ""), answer)
            self.assertTrue(any(source.get("filename") == "parts.csv" for source in answer.get("attachment_sources", [])), answer)
        finally:
            stop.set()
            renew.join(10)
            self.client.post(session + "/end")
            qualtrack_runtime.select(False)

    def test_03_embedding_similarity(self):
        index = ComplaintIndex()
        rows = [{"id": 1, "search_text": "Battery loses electrical charge overnight"},
                {"id": 2, "search_text": "Door paint scratches on body panel"}]
        scores = index.semantic_scores("Battery discharge and electrical power loss", rows)
        self.assertGreater(scores[1], scores[2], scores)
        self.assertAlmostEqual(index.semantic_scores("Battery discharge and electrical power loss", rows)[1], scores[1], places=5)

    def test_04_local_ocr(self):
        lines = read_image_text(BytesIO(label_image()))
        text = " ".join(line.text for line in lines).upper()
        self.assertIn("BATTERY", text)
        self.assertIn("12345", text)

    def test_05_vision_runtime(self):
        result = vision_runtime.call("ask_image", label_image(), "image/jpeg",
                                     "Transcribe the printed text in this image exactly.", [])
        self.assertIn("BATTERY", result.upper())
        self.assertIn("12345", result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
