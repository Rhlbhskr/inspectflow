"""CPU OCR adapters. Coordinates are normalized to the processed page."""
from functools import lru_cache
from threading import Lock

import cv2
import numpy as np

from inspectflow_cli.extract import recognize

LOCK = Lock()


@lru_cache(maxsize=2)
def pipeline(language):
    try:
        from paddleocr import PaddleOCR
    except ImportError as error:
        raise RuntimeError("Install the backend [ocr] extra to use PaddleOCR.") from error
    recognizer = {"en": "en_PP-OCRv5_mobile_rec", "ar": "arabic_PP-OCRv5_mobile_rec"}[language]
    return PaddleOCR(device="cpu", cpu_threads=2, enable_mkldnn=False,
                     text_detection_model_name="PP-OCRv5_mobile_det", text_recognition_model_name=recognizer,
                     use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False)


def paddle_recognize(image, language):
    preferred = {"eng": ["en"], "ara": ["ar"], "eng+ara": ["en", "ar"]}[language]
    frame = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
    height, width = frame.shape[:2]
    regions = {}
    with LOCK:
        for code in preferred:
            predictions = list(pipeline(code).predict(frame))
            for result in predictions:
                payload = result.json["res"]
                for value, score, polygon in zip(payload["rec_texts"], payload["rec_scores"], payload["rec_polys"], strict=True):
                    if not value.strip() or float(score) < 0.35:
                        continue
                    is_arabic = any("\u0600" <= char <= "\u06ff" for char in value)
                    if len(preferred) == 2 and ((code == "ar") != is_arabic):
                        continue
                    points = [[min(1., max(0., float(x) / width)), min(1., max(0., float(y) / height))] for x, y in polygon]
                    if len(points) != 4:
                        continue
                    key = (round(min(point[1] for point in points), 2), round(min(point[0] for point in points), 2))
                    candidate = {"text": value, "confidence": float(score) * 100, "points": points}
                    if key not in regions or regions[key]["confidence"] < candidate["confidence"]:
                        regions[key] = candidate
    values = [regions[key] for key in sorted(regions)]
    overall = sum(region["confidence"] for region in values) / len(values) if values else 0.0
    return "\n".join(region["text"] for region in values), overall, values


def engine_for(settings):
    return paddle_recognize if settings.ocr_engine == "paddle" else recognize

