"""OCR stage: PDF/image bytes -> text + per-word confidences.

Design goals (straight from the project review doc):

* Indic coverage — requests ``eng+hin`` by default and *resolves* the list
  against the language packs actually installed, recording any fallback so
  the audit trail always shows what really ran.
* Image preprocessing per the proposal's "Image preprocessing" row:
  grayscale -> denoise -> deskew -> Otsu binarization (implemented, not a
  placeholder; toggle with OCR_PREPROCESS=0).
* Clear failures — if Tesseract is missing we raise ``OcrUnavailableError``
  with install instructions; if a scan is unreadable we raise
  ``OcrUnreadableError``. Nothing fails silently.
"""

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from PIL import Image, ImageFilter

try:
    import pytesseract
except ImportError:  # pragma: no cover - only hit with a broken install
    pytesseract = None  # type: ignore[assignment]

from . import config

Image.MAX_IMAGE_PIXELS = 50_000_000  # decompression-bomb guard


# --- exceptions ---------------------------------------------------------------

class OcrError(Exception):
    """Base class so the API layer can map OCR problems to clean 4xx/5xx."""


class OcrUnavailableError(OcrError):
    """Tesseract binary or the Python wrapper is not installed."""


class OcrUnreadableError(OcrError):
    """OCR ran but produced no usable text (bad scan, wrong language...)."""


class UnsupportedFileError(OcrError):
    """File type we can't process."""


# --- result types --------------------------------------------------------------

@dataclass
class OcrResult:
    text: str
    """List of (word, confidence 0-100) tuples from the OCR engine."""
    words: list[tuple[str, float]] = field(default_factory=list)
    engine: str = "tesseract"
    language: str = "eng"
    language_requested: str = "eng"
    """True if some requested language packs were missing and we fell back."""
    language_fallback: bool = False
    preprocessing: list[str] = field(default_factory=list)
    pages: int = 1


# --- availability & language resolution -----------------------------------------

def _maybe_use_local_tessdata() -> None:
    """If ./tessdata contains traineddata files, point Tesseract at it.

    This lets ``scripts/fetch_indic_traineddata.py`` add Hindi etc. without a
    system-level install (Tesseract 4+ honours TESSDATA_PREFIX).
    """
    if config.LOCAL_TESSDATA_DIR.is_dir():
        if any(config.LOCAL_TESSDATA_DIR.glob("*.traineddata")):
            import os
            os.environ.setdefault(
                "TESSDATA_PREFIX", str(config.LOCAL_TESSDATA_DIR)
            )


_maybe_use_local_tessdata()


def _locate_tesseract() -> None:
    """Find the Tesseract binary even when PATH doesn't carry it.

    The Windows installer (UB-Mannheim/winget) does not always propagate
    its PATH entry to already-running terminals/launchers, which otherwise
    surfaces as a confusing "Tesseract not installed" on a machine where it
    clearly is. If ``tesseract`` isn't on PATH, probe the standard install
    locations (and a TESSERACT_CMD override) and point pytesseract at the
    binary directly.
    """
    import os
    import shutil

    if shutil.which("tesseract") or os.environ.get("TESSERACT_CMD"):
        return
    candidates = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            if pytesseract is not None:
                pytesseract.pytesseract.tesseract_cmd = path
            return


def is_available() -> bool:
    """True if the Tesseract binary + pytesseract wrapper are usable."""
    if pytesseract is None:
        return False
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


# Probe standard install locations when PATH doesn't carry the binary
# (must run after is_available is defined).
if not is_available():
    _locate_tesseract()


def available_languages() -> set[str]:
    """Language packs installed on this machine (e.g. {'eng', 'hin', 'osd'})."""
    if not is_available():
        return set()
    try:
        out = pytesseract.get_languages(config="")
        return {lang.strip() for lang in out if lang.strip() and lang != "osd"}
    except Exception:
        return set()


def resolve_languages(requested: Optional[str] = None) -> tuple[str, bool]:
    """Intersect requested languages with what's installed.

    Returns (resolved_spec, fallback_happened). Never raises — if Hindi is
    requested but missing we degrade to English and record it, because a
    half-successful OCR beats a crashed demo.
    """
    requested = requested or config.OCR_LANGUAGES
    wanted = [lang.strip() for lang in requested.replace(",", "+").split("+")
              if lang.strip()]
    installed = available_languages()
    if not installed:
        return "+".join(wanted) or "eng", False

    usable = [lang for lang in wanted if lang in installed]
    fallback = len(usable) < len(wanted)
    if not usable:
        usable = ["eng"] if "eng" in installed else sorted(installed)[:1]
        fallback = True
    return "+".join(usable), fallback


def status() -> dict:
    """For the /health endpoint."""
    langs = sorted(available_languages())
    version = None
    if is_available():
        try:
            version = str(pytesseract.get_tesseract_version())
        except Exception:
            pass
    return {
        "available": is_available(),
        "engine": "tesseract",
        "version": version,
        "languages": langs,
        "default_request": config.OCR_LANGUAGES,
        "hint": (
            None
            if is_available()
            else "Tesseract not found. Install it (see README) or run "
                 "scripts/fetch_indic_traineddata.py for Indic packs."
        ),
    }


# --- preprocessing ---------------------------------------------------------------

def _to_grayscale(img: Image.Image) -> Image.Image:
    return img.convert("L")


def _denoise(gray: Image.Image) -> Image.Image:
    """3x3 median filter — removes speckle noise common in scanned records."""
    return gray.filter(ImageFilter.MedianFilter(size=3))


def estimate_skew(gray_img: Image.Image, max_angle: float = 7.0) -> float:
    """Estimate text skew via the horizontal-projection method.

    Straight text rows produce a high-variance ink profile; rotated text
    smears the profile flat. We try angles in 0.5deg steps on a downscaled
    copy (fast) and return the angle whose projection varies most.
    """
    target_w = 800
    if gray_img.width > target_w:
        scale = target_w / gray_img.width
        small = gray_img.resize((target_w, max(1, int(gray_img.height * scale))))
    else:
        small = gray_img

    arr = np.asarray(small, dtype=np.float32)
    best_angle, best_score = 0.0, -1.0
    for angle in np.arange(-max_angle, max_angle + 0.1, 0.5):
        rotated = small.rotate(float(angle),
                               resample=Image.Resampling.BILINEAR,
                               fillcolor=255)
        profile = np.asarray(rotated, dtype=np.float32).sum(axis=1)
        score = float(profile.var())
        if score > best_score:
            best_score, best_angle = score, float(angle)
    # The winning trial angle is itself the correction: applying it produced
    # the sharpest (best-aligned) text rows on the downscaled copy.
    return round(best_angle, 1)


def otsu_threshold(arr: np.ndarray) -> int:
    """Classic Otsu threshold entirely in numpy (no OpenCV dependency)."""
    hist, _ = np.histogram(arr, bins=256, range=(0, 256))
    hist = hist.astype(np.float64)
    total = hist.sum()
    sum_all = (np.arange(256) * hist).sum()

    sum_b = 0.0
    w_b = 0.0
    best_var, threshold = -1.0, 127

    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        mean_b = sum_b / w_b
        mean_f = (sum_all - sum_b) / w_f
        var_between = w_b * w_f * (mean_b - mean_f) ** 2
        if var_between > best_var:
            best_var, threshold = var_between, t
    return int(threshold)


def preprocess(img: Image.Image) -> tuple[Image.Image, list[str]]:
    """Run the preprocessing chain; returns (image, steps_applied).

    Steps: grayscale -> optional upscale of tiny scans -> median denoise ->
    deskew -> Otsu binarization. Each applied step is named in the result so
    it can be logged to the audit trail.
    """
    steps: list[str] = []
    out = img

    out = _to_grayscale(out)
    steps.append("grayscale")

    if out.width < 900:  # tiny phone photos benefit from upscaling
        scale = 1200 / out.width
        out = out.resize((1200, int(out.height * scale)),
                         Image.Resampling.LANCZOS)
        steps.append(f"upscale:{scale:.1f}x")

    out = _denoise(out)
    steps.append("denoise")

    skew = estimate_skew(out)
    if abs(skew) >= 0.6:  # ignore sub-degree jitter
        out = out.rotate(skew, resample=Image.Resampling.BILINEAR,
                         fillcolor=255, expand=True)
        steps.append(f"deskew:{skew:+.1f}deg")

    arr = np.asarray(out)
    threshold = otsu_threshold(arr)
    arr = np.where(arr > threshold, 255, 0).astype(np.uint8)
    out = Image.fromarray(arr)
    steps.append(f"binarize:otsu({threshold})")

    return out, steps


# --- OCR core ---------------------------------------------------------------------

def _reconstruct_text(data: dict) -> str:
    """Rebuild page text from word coordinates, preserving layout.

    Tesseract's plain `image_to_string` collapses wide column gaps to a
    single space, which destroys table structure. Here, a horizontal gap
    wider than the word height (a real column break — normal inter-word
    spaces are ~0.3em, column gaps are 1.5em+) becomes a double space, and
    line/paragraph numbers become newlines — so downstream table/label
    parsing sees the layout.
    """
    rows = zip(
        data["text"], data["conf"], data["left"], data["top"],
        data["width"], data["height"], data["line_num"], data["par_num"],
    )
    out: list[str] = []
    prev_par = prev_line = None
    prev_right = None
    for token, conf, left, top, width, height, line_num, par_num in rows:
        token = (token or "").strip()
        try:
            conf_val = float(conf)
        except (TypeError, ValueError):
            continue
        if not token or conf_val < 0:
            continue
        if prev_par is not None and (par_num != prev_par or line_num != prev_line):
            out.append("\n")
            prev_right = None
        elif prev_right is not None:
            gap = left - prev_right
            out.append("  " if gap > 1.0 * max(height, 1) else " ")
        out.append(token)
        prev_par, prev_line, prev_right = par_num, line_num, left + width
    return "".join(out)


def _ocr_pass(
    img: Image.Image, language: str, config: str = ""
) -> tuple[str, list[tuple[str, float]], float]:
    """One Tesseract pass; returns (text, (word, conf) pairs, mean conf).

    Word confidences come from Tesseract's LSTM recognizer (image_to_data);
    rows with confidence -1 are layout placeholders, not words, and are
    filtered out. The text is reconstructed from word positions so column
    gaps survive (see _reconstruct_text).
    """
    data = pytesseract.image_to_data(
        img, lang=language, config=config, output_type=pytesseract.Output.DICT
    )
    words: list[tuple[str, float]] = []
    for token, conf in zip(data["text"], data["conf"]):
        token = token.strip()
        try:
            conf_val = float(conf)
        except (TypeError, ValueError):
            continue
        if token and conf_val >= 0:
            words.append((token, conf_val))
    text = _reconstruct_text(data)
    return text, words, _mean_word_confidence(words)


def _ocr_image(img: Image.Image, language: str) -> tuple[str, list[tuple[str, float]]]:
    """Single default-pass OCR (kept for callers that want exactly one pass)."""
    text, words, _ = _ocr_pass(img, language)
    return text, words


def _ocr_image_best(
    img: Image.Image, prepped: Image.Image, language: str
) -> tuple[str, list[tuple[str, float]], str]:
    """Best-of-two OCR passes; returns (text, words, audit note).

    The two passes cover the two kinds of input this pipeline really gets:

    * the scan-oriented pass — full preprocessing chain (denoise + Otsu
      binarize) with Tesseract's default page segmentation. Best for actual
      scans/photos of paper.
    * the raw pass — no binarization, ``--psm 6`` (treat page as one uniform
      block). Crisp digital screenshots/renders (e.g. the upbhulekh portal
      download) already have perfect contrast; Otsu *destroys* them (measured:
      mean word confidence 91 -> 76 on a real khatauni screenshot, which is
      where misreads like "Amit" -> "Armit" come from).

    We keep whichever pass Tesseract itself was more confident about (mean
    word confidence) and record both scores in the audit note — the choice
    is measurable, not a guess.
    """
    scan_text, scan_words, scan_conf = _ocr_pass(prepped, language)
    raw_text, raw_words, raw_conf = _ocr_pass(img, language, config="--psm 6")
    if raw_conf > scan_conf:
        return (raw_text, raw_words,
                f"best-of-2: raw+psm6 won ({raw_conf:.1f} vs {scan_conf:.1f})")
    return (scan_text, scan_words,
            f"best-of-2: scan chain won ({scan_conf:.1f} vs {raw_conf:.1f})")


def _mean_word_confidence(words: list[tuple[str, float]]) -> float:
    if not words:
        return 0.0
    return sum(conf for _, conf in words) / len(words)


def ocr_image(img: Image.Image, languages: Optional[str] = None) -> OcrResult:
    """OCR a single PIL image with preprocessing and language resolution."""
    if not is_available():
        raise OcrUnavailableError(
            "Tesseract OCR is not installed on this machine. "
            "Windows: install from https://github.com/UB-Mannheim/tesseract/wiki "
            "(tick Hindi in the language selection). "
            "macOS: 'brew install tesseract tesseract-lang'. "
            "Linux: 'sudo apt install tesseract-ocr tesseract-ocr-hin'."
        )

    resolved, fallback = resolve_languages(languages)
    if config.OCR_PREPROCESS:
        prepared, steps = preprocess(img)
        text, words, note = _ocr_image_best(img, prepared, resolved)
        steps.append(note)
    else:
        steps = ["disabled"]
        text, words = _ocr_image(img, resolved)

    if not words or _mean_word_confidence(words) < config.OCR_MIN_TEXT_CONFIDENCE:
        raise OcrUnreadableError(
            "OCR could not read usable text from this document "
            f"(mean word confidence {_mean_word_confidence(words):.0f}/100). "
            "Try a clearer, higher-resolution scan, or check that the OCR "
            "language matches the document language."
        )

    return OcrResult(
        text=text,
        words=words,
        engine="tesseract",
        language=resolved,
        language_requested=languages or config.OCR_LANGUAGES,
        language_fallback=fallback,
        preprocessing=steps,
    )


# --- entry point used by the API ----------------------------------------------------

def ocr_bytes(data: bytes, file_type: str) -> OcrResult:
    """OCR raw uploaded bytes (PNG/JPEG/TIFF/BMP/WEBP or PDF)."""
    ext = file_type.lower().lstrip(".")
    if ext == "pdf":
        return _ocr_pdf(data)

    try:
        img = Image.open(__import__("io").BytesIO(data))
        img.load()
    except Exception as exc:
        raise OcrUnreadableError(
            f"Could not decode image file ({exc}). Is it a valid "
            f".{ext} file?"
        ) from exc
    return ocr_image(img)


def _ocr_pdf(data: bytes) -> OcrResult:
    """Render PDF pages with PyMuPDF, OCR each page.

    Digital-born PDFs often carry a real text layer — when a page has one we
    use it directly (confidence 95, since digital text is more reliable than
    OCR) and only rasterize pages that don't.
    """
    import io

    try:
        import pymupdf  # PyMuPDF (modern name)
    except ImportError:  # older PyMuPDF releases
        import fitz as pymupdf

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise OcrUnreadableError(
            f"Could not open PDF ({exc})."
        ) from exc

    if not is_available():
        # Text-layer-only mode keeps digital PDFs working without Tesseract.
        texts, words, any_text = [], [], False
        for page in doc:
            page_text = page.get_text().strip()
            if page_text:
                any_text = True
                texts.append(page_text)
                words.extend((w, 95.0) for w in page_text.split())
        if any_text:
            return OcrResult(
                text="\n".join(texts), words=words, engine="pdf-text-layer",
                language="n/a", language_requested=config.OCR_LANGUAGES,
                preprocessing=["none: digital text layer"],
                pages=len(doc),
            )
        raise OcrUnavailableError(
            "This PDF has no text layer, so it needs Tesseract OCR — "
            "which is not installed. See README for install steps."
        )

    resolved, fallback = resolve_languages()
    all_text, all_words, steps = [], [], []
    for page in doc:
        page_text = page.get_text().strip()
        if page_text:  # digital text beats OCR
            all_text.append(page_text)
            all_words.extend((w, 95.0) for w in page_text.split())
            continue
        pix = page.get_pixmap(dpi=config.OCR_DPI)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        if config.OCR_PREPROCESS:
            prepared, page_steps = preprocess(img)
            text, words, note = _ocr_image_best(img, prepared, resolved)
            steps.extend(page_steps + [note])
        else:
            text, words = _ocr_image(img, resolved)
        all_text.append(text)
        all_words.extend(words)

    if not all_words or _mean_word_confidence(all_words) < config.OCR_MIN_TEXT_CONFIDENCE:
        raise OcrUnreadableError(
            "OCR could not read usable text from this PDF "
            f"(mean word confidence {_mean_word_confidence(all_words):.0f}/100)."
        )

    return OcrResult(
        text="\n".join(all_text),
        words=all_words,
        engine="tesseract+pdf",
        language=resolved,
        language_requested=config.OCR_LANGUAGES,
        language_fallback=fallback,
        preprocessing=steps or ["none: digital text layer"],
        pages=len(doc),
    )
