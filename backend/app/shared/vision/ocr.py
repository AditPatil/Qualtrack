"""Optional local OCR for uploaded images."""

import os
from importlib.util import find_spec
import re
from threading import Lock
from typing import BinaryIO, NamedTuple

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.core.paths import MODELS_DIR

MODEL_DIR = MODELS_DIR / "paddleocr"
EASYOCR_MODEL_DIR = MODELS_DIR / "easyocr"
EASYOCR_WEIGHTS = ("craft_mlt_25k.pth", "english_g2.pth")
DETECTION_MODEL = "PP-OCRv6_medium_det"
RECOGNITION_MODEL = "PP-OCRv6_medium_rec"
MODEL_FILES = ("inference.json", "inference.pdiparams", "inference.yml")
MAX_OCR_PIXELS = 24_000_000
LOW_CONFIDENCE = 0.75
TEXT_REQUEST = re.compile(
    r"\b(?:ocr|transcrib\w*|(?:part|serial|model|lot|batch)\s+(?:number|no\b|code)"
    r"|(?:read|extract|recognize|translate|copy)\b[^.!?]{0,50}\b"
    r"(?:text|label|sticker|markings?|writing|numbers?)"
    r"|what\s+(?:does|is)\b[^.!?]{0,45}\b(?:say|written|printed|text)\b)",
    re.IGNORECASE,
)

_reader = None
_easy_reader = None
_reader_lock = Lock()


class OCRLine(NamedTuple):
    text: str
    confidence: float
    box: list[list[int]]


def requests_image_text(query: str) -> bool:
    return bool(TEXT_REQUEST.search(query))


def paddle_models_available():
    return all((MODEL_DIR / model / filename).is_file()
               for model in (DETECTION_MODEL, RECOGNITION_MODEL) for filename in MODEL_FILES)


def easyocr_models_available():
    return all((EASYOCR_MODEL_DIR / weight).is_file() for weight in EASYOCR_WEIGHTS)


def available_ocr_models():
    models = []
    if find_spec("paddleocr") and paddle_models_available():
        models.append({"id": "paddleocr", "label": "PaddleOCR v6"})
    if find_spec("easyocr") and easyocr_models_available():
        models.append({"id": "easyocr", "label": "EasyOCR"})
    return models


def read_image_text(source: str | BinaryIO, engine="paddleocr") -> list[OCRLine]:
    global _reader, _easy_reader

    with Image.open(source) as image:
        if image.width * image.height > MAX_OCR_PIXELS:
            raise ValueError("Image is too large for local OCR")
        rgb = np.asarray(ImageOps.exif_transpose(image).convert("RGB"))
    pixels = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    with _reader_lock:
        if engine == "easyocr":
            if _easy_reader is None:
                if not easyocr_models_available():
                    raise FileNotFoundError("EasyOCR model files are missing.")
                import easyocr

                _easy_reader = easyocr.Reader(
                    ["en"], gpu=False, verbose=False, download_enabled=False,
                    model_storage_directory=str(EASYOCR_MODEL_DIR),
                    user_network_directory=str(EASYOCR_MODEL_DIR),
                )
            return [
                OCRLine(text.strip(), float(confidence),
                        [[round(float(x)), round(float(y))] for x, y in box])
                for box, text, confidence in _easy_reader.readtext(pixels)
                if text.strip()
            ]
        if engine != "paddleocr":
            raise ValueError("Unsupported OCR model.")
        if _reader is None:
            detection_dir = MODEL_DIR / DETECTION_MODEL
            recognition_dir = MODEL_DIR / RECOGNITION_MODEL
            for directory in (detection_dir, recognition_dir):
                if not all((directory / name).is_file() for name in MODEL_FILES):
                    raise FileNotFoundError(f"PaddleOCR model files are missing from {directory}")

            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
            from paddleocr import PaddleOCR

            _reader = PaddleOCR(
                text_detection_model_name=DETECTION_MODEL,
                text_detection_model_dir=str(detection_dir),
                text_recognition_model_name=RECOGNITION_MODEL,
                text_recognition_model_dir=str(recognition_dir),
                device="cpu",
                enable_mkldnn=False,
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=False,
            )
        results = _reader.predict(pixels)

    return [
        OCRLine(
            text.strip(),
            float(confidence),
            [[int(x), int(y)] for x, y in box],
        )
        for result in results
        for text, confidence, box in zip(result["rec_texts"], result["rec_scores"], result["rec_polys"])
        if text.strip()
    ]


def format_ocr_lines(lines: list[OCRLine]) -> str:
    return "\n".join(
        line.text + (" [uncertain]" if line.confidence < LOW_CONFIDENCE else "")
        for line in lines
    )
