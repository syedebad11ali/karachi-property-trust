"""LIVE OCR / PDF reading check against the project's own sample documents (dev tool; needs the system `tesseract` binary, pytesseract, Pillow, pdfplumber,
`pdftoppm`; no network). It is NOT the browser's Tesseract.js / PDF.js (those cannot run here): it uses the real Tesseract engine and an independent PDF
text extractor on the real sample files, then scripts/live-ocr-evaluate.mjs pushes the text through the project's real extraction and verification code.

    python scripts/live_ocr_check.py /tmp/live_texts.json && node scripts/live-ocr-evaluate.mjs /tmp/live_texts.json
"""
from __future__ import annotations

import difflib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pdfplumber
import pytesseract
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "public" / "assets" / "samples"
FIX = ROOT / "tests" / "fixtures"
EXTRA = {"photo_style": ROOT / "tests" / "manual" / "photo_style", "quality_checks": ROOT / "tests" / "manual" / "quality_checks"}


def ocr(img: Image.Image) -> str:
    return pytesseract.image_to_string(img.convert("RGB"), lang="eng", config="--psm 3")


def similarity(a: str, b: str) -> float:
    norm = lambda s: " ".join(s.split())
    return difflib.SequenceMatcher(None, norm(a), norm(b), autojunk=False).ratio()


def main(out_path: str) -> int:
    rows = []
    for img in sorted(list(SAMPLES.glob("*.png")) + list(SAMPLES.glob("*.jpg"))):
        text = ocr(Image.open(img))
        ref = FIX / "ocr_text" / f"{img.stem}.txt"
        rows.append({"base": img.stem, "lane": "ocr-image", "text": text, "similarity_to_captured": similarity(text, ref.read_text(encoding="utf-8")) if ref.exists() else None})
    for pdf in sorted(SAMPLES.glob("*.pdf")):
        with pdfplumber.open(pdf) as doc:
            text = "\n".join((p.extract_text() or "") for p in doc.pages)
        ref = FIX / "pdf_text" / f"{pdf.stem}.txt"
        rows.append({"base": pdf.stem, "lane": "pdf-text-layer", "text": text, "similarity_to_captured": similarity(text, ref.read_text(encoding="utf-8")) if ref.exists() else None})
        with tempfile.TemporaryDirectory() as tmp:   # the scanned-PDF path: rasterise the page, then OCR it
            subprocess.run(["pdftoppm", "-r", "150", "-png", "-f", "1", "-l", "1", str(pdf), str(Path(tmp) / "p")], check=True, capture_output=True)
            page = sorted(Path(tmp).glob("p*.png"))[0]
            rows.append({"base": pdf.stem, "lane": "pdf-scanned-ocr", "text": ocr(Image.open(page)), "similarity_to_captured": None})
    for group, folder in EXTRA.items():
        for img in sorted(folder.glob("*")):
            if img.suffix.lower() in (".png", ".jpg", ".jpeg"):
                rows.append({"base": img.stem, "lane": f"ocr-{group}", "text": ocr(Image.open(img)), "similarity_to_captured": None})
    Path(out_path).write_text(json.dumps({"engine": str(pytesseract.get_tesseract_version()), "rows": rows}), encoding="utf-8")
    print(f"wrote {len(rows)} readings with Tesseract {pytesseract.get_tesseract_version()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "live_texts.json"))
