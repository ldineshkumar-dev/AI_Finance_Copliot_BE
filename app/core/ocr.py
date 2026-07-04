"""PaddleOCR wrapper: turns a document file (image or PDF -- PaddleOCR handles both natively)
into per-page text lines with per-line recognition confidence.

Deliberately dumb: this module knows nothing about invoices or any other document type.
components/invoices/service.py is what turns these lines into structured header/line-item
fields. Kept behind the OcrEngine protocol so that service's tests can inject a fake engine
instead of loading real PaddleOCR models (which are large and slow to load) for every test run.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol


@dataclass(frozen=True)
class OcrLine:
    text: str
    confidence: float


@dataclass(frozen=True)
class OcrPage:
    lines: list[OcrLine]
    raw: dict  # JSON-safe summary of the engine's own result, persisted to documents.ocr_payload


class OcrEngine(Protocol):
    def run(self, file_path: str) -> list[OcrPage]: ...


def _json_safe_page(res) -> dict:
    """PaddleOCR's result objects carry numpy arrays and other non-JSON types (polygons,
    preprocessing metadata); only keep the text/score pairs worth persisting in
    documents.ocr_payload.
    """
    texts = list(res.get("rec_texts") or [])
    scores = res.get("rec_scores")
    if hasattr(scores, "tolist"):
        scores = scores.tolist()
    return {"rec_texts": texts, "rec_scores": list(scores or [])}


class PaddleOcrEngine:
    """Loads PaddleOCR's model weights lazily on first `.run()` call, not at import or
    construction time -- constructing `PaddleOCR(...)` is what actually pulls model weights,
    so a module-level singleton (see get_ocr_engine) only pays that cost once per process.
    """

    def __init__(self, lang: str = "en") -> None:
        self._lang = lang
        self._pipeline = None

    def _get_pipeline(self):
        if self._pipeline is None:
            from paddleocr import PaddleOCR

            # enable_mkldnn=False: PaddlePaddle 3.x's oneDNN + PIR execution path hits an
            # unimplemented conversion for this pipeline's text-detection model on CPU
            # ("ConvertPirAttribute2RuntimeAttribute not support ArrayAttribute<DoubleAttribute>").
            # Plain CPU inference (no oneDNN) avoids it; revisit once upstream fixes this.
            self._pipeline = PaddleOCR(lang=self._lang, enable_mkldnn=False)
        return self._pipeline

    def run(self, file_path: str) -> list[OcrPage]:
        pipeline = self._get_pipeline()
        results = pipeline.predict(str(file_path))

        pages: list[OcrPage] = []
        for res in results:
            texts = res.get("rec_texts") or []
            scores = res.get("rec_scores")
            if hasattr(scores, "tolist"):
                scores = scores.tolist()
            scores = list(scores or [])

            lines = [
                OcrLine(text=str(text), confidence=float(score))
                for text, score in zip(texts, scores)
            ]
            pages.append(OcrPage(lines=lines, raw=_json_safe_page(res)))
        return pages


@lru_cache
def get_ocr_engine() -> OcrEngine:
    return PaddleOcrEngine()
