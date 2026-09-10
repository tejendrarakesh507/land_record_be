"""OCR-module tests that need no Tesseract binary (preprocessing math +
language resolution fallbacks). Real-OCR tests are skipped automatically
when Tesseract isn't installed on the machine."""

import io

import numpy as np
import pytest
from PIL import Image

from app.services import ocr


# --- preprocessing (pure math, no Tesseract needed) -----------------------------

def make_image(text_rows=10, noise=False, angle=0.0, size=(400, 300)):
    img = Image.new("L", size, color=255)
    arr = np.asarray(img).copy()
    step = size[1] // (text_rows + 1)
    for i in range(1, text_rows + 1):
        y = i * step
        arr[y : y + max(2, step // 8), 40 : size[0] - 40] = 0  # fake text rows
    if noise:
        rng = np.random.default_rng(42)
        speck = rng.random(arr.shape) < 0.01
        arr[speck] = 0
    img = Image.fromarray(arr)
    if angle:
        img = img.rotate(angle, expand=False, fillcolor=255,
                         resample=Image.Resampling.BICUBIC)
    return img


def test_preprocess_returns_binarized_image_with_logged_steps():
    prepared, steps = ocr.preprocess(make_image())
    assert prepared.mode == "L"
    arr = np.asarray(prepared)
    assert set(np.unique(arr)).issubset({0, 255})  # binarized
    assert any(s.startswith("grayscale") for s in steps)
    assert any(s.startswith("binarize") for s in steps)


def test_preprocess_detects_and_corrects_skew():
    skewed = make_image(angle=3.0)
    prepared, steps = ocr.preprocess(skewed)
    assert any(s.startswith("deskew") for s in steps)
    # After correction, the deskew step should report roughly -3deg back.
    deskew = next(s for s in steps if s.startswith("deskew"))
    value = float(deskew.split(":")[1].replace("deg", ""))
    assert -4.5 <= value <= -1.5


def test_otsu_threshold_separates_bimodal_histogram():
    arr = np.full((100, 100), 255, dtype=np.uint8)
    arr[30:70, 30:70] = 40   # dark block
    arr[0:10, 0:10] = 100    # mid-dark speckle
    t = ocr.otsu_threshold(arr)
    assert 100 <= t < 255  # splits dark classes from the white background


# --- language resolution ------------------------------------------------------------

def test_resolve_languages_falls_back_when_hindi_missing(monkeypatch):
    monkeypatch.setattr(ocr, "available_languages", lambda: {"eng"})
    resolved, fallback = ocr.resolve_languages("eng+hin")
    assert resolved == "eng"
    assert fallback is True


def test_resolve_languages_keeps_both_when_available(monkeypatch):
    monkeypatch.setattr(ocr, "available_languages", lambda: {"eng", "hin"})
    resolved, fallback = ocr.resolve_languages("eng+hin")
    assert resolved == "eng+hin"
    assert fallback is False


def test_resolve_languages_never_crashes_when_none_installed(monkeypatch):
    monkeypatch.setattr(ocr, "available_languages", lambda: set())
    resolved, fallback = ocr.resolve_languages("eng+hin")
    assert resolved == "eng+hin"
    assert fallback is False


def test_ocr_image_raises_clear_error_when_tesseract_missing(monkeypatch):
    monkeypatch.setattr(ocr, "is_available", lambda: False)
    with pytest.raises(ocr.OcrUnavailableError, match="Tesseract OCR is not installed"):
        ocr.ocr_image(make_image())


def test_ocr_image_flags_unreadable_scan(monkeypatch):
    monkeypatch.setattr(ocr, "is_available", lambda: True)
    monkeypatch.setattr(
        ocr, "resolve_languages", lambda *a, **k: ("eng", False)
    )
    empty_data = {
        "text": ["", ""], "conf": [-1, -1],
        "left": [0, 0], "top": [0, 0], "width": [0, 0], "height": [0, 0],
        "line_num": [1, 1], "par_num": [1, 1],
    }
    monkeypatch.setattr(
        ocr.pytesseract, "image_to_data", lambda *a, **k: empty_data
    )
    with pytest.raises(ocr.OcrUnreadableError):
        ocr.ocr_image(make_image())


def test_reconstructed_text_preserves_column_gaps():
    """Wide visual gaps must become double spaces so tables survive OCR."""
    data = {
        "text": ["Khasra", "No.", "123/16", "Area", "2.45"],
        "conf": [90, 90, 90, 90, 90],
        "left": [10, 80, 130, 300, 360],
        "top": [10, 10, 10, 10, 10],
        "width": [60, 35, 50, 40, 35],
        "height": [20, 20, 20, 20, 20],
        "line_num": [1, 1, 1, 1, 1], "par_num": [1, 1, 1, 1, 1],
    }
    # gap between "123/16" (ends at 180) and "Area" (starts at 300) = 120px
    # > 0.6*20 -> double space; "Khasra"->"No." gap = 10 -> single space.
    text = ocr._reconstruct_text(data)
    assert text == "Khasra No. 123/16  Area 2.45"


def test_reconstructed_text_breaks_lines():
    data = {
        "text": ["Owner:", "RAM", "Village:", "Rampur"],
        "conf": [90, 90, 90, 90],
        "left": [10, 70, 10, 75],
        "top": [10, 10, 40, 40],
        "width": [50, 45, 55, 55],
        "height": [20, 20, 20, 20],
        "line_num": [1, 1, 2, 2], "par_num": [1, 1, 1, 1],
    }
    assert ocr._reconstruct_text(data) == "Owner: RAM\nVillage: Rampur"


# --- real OCR (only when Tesseract is installed) ------------------------------------

@pytest.mark.skipif(not ocr.is_available(), reason="Tesseract not installed")
def test_real_ocr_reads_printed_text():
    img = Image.new("RGB", (600, 120), color="white")
    from PIL import ImageDraw

    draw = ImageDraw.Draw(img)
    try:
        from PIL import ImageFont
        font = ImageFont.truetype("arial.ttf", 40)
    except OSError:
        font = None  # PIL default bitmap font
    draw.text((20, 20), "Khasra No 123/16", fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    result = ocr.ocr_bytes(buf.getvalue(), ".png")
    assert "123" in result.text
    assert any("123" in w for w, _ in result.words)
    assert all(0 <= c <= 100 for _, c in result.words)
