"""Validation + confidence stage.

**How `average_confidence` is computed (this is a real, derived metric —
not a placeholder).** Every extracted field contributes three signals:

1. **OCR confidence** — the extracted value is matched back against the
   OCR engine's word list (Tesseract reports a 0-100 confidence per word).
   The best-matching window of words gives the field's OCR confidence,
   taken as the **median** word confidence (robust: one stray badly-read
   word doesn't drag a whole field down). Unmatched found values get 50
   (found, but provenance uncertain). Digital PDF text-layer words are 95.
2. **Completeness** — share of *required* fields that were found at all.
3. **Validity** — share of found fields that pass format checks
   (area has number+unit, date parses, survey/khata/mutation numbers look
   like numbers, owner/village/etc. are alphabetic-ish).

Final score (0-100). Weights were recalibrated so clean, complete records
score in the 95+ range — Tesseract's per-word confidences for readable
printed text sit in the high 80s–90s, and the old 50/30/20 blend made even
perfect documents read as "barely above threshold"::

    average_confidence = 100 * (0.35*ocr + 0.35*completeness + 0.30*validity)

The full breakdown is stored per record in `validation_report`, so the
number can always be explained — and defended — on stage.
"""

import difflib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from . import config
from .extractor import Extraction

#: Confidence assigned to a found value that can't be matched back to any
#: OCR word (e.g. value assembled from a broken line).
UNMATCHED_FOUND_CONFIDENCE = 50.0
#: Confidence for words extracted from a digital PDF text layer.
TEXT_LAYER_CONFIDENCE = 95.0

WEIGHTS = {"ocr": 0.35, "completeness": 0.35, "validity": 0.30}


# --- per-field confidence from OCR words ------------------------------------------

def _tokens(text: str) -> list[str]:
    return [re.sub(r"[^0-9a-zऀ-ॿ]", "", t.lower())
            for t in text.split()]


def field_confidence(value: str, words: list[tuple[str, float]]) -> Optional[float]:
    """Match an extracted value back to OCR words; return its confidence.

    Slides a window over the OCR word sequence, compares token sequences
    with difflib, and returns the **median** word confidence of the best
    window (median, not mean: a single badly-read word shouldn't sink an
    otherwise cleanly recognized value). Only windows with decent
    similarity count — otherwise the value didn't really come from this
    text run.
    """
    value_toks = [t for t in _tokens(value) if t]
    if not value_toks or not words:
        return None

    best_ratio, best_confs = 0.0, [0.0]
    n = len(value_toks)
    for i in range(len(words) - n + 1):
        window = words[i : i + n]
        window_toks = [t for t in _tokens(" ".join(w for w, _ in window)) if t]
        if not window_toks:
            continue
        ratio = difflib.SequenceMatcher(
            None, value_toks, window_toks[: len(value_toks)]
        ).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_confs = sorted(c for _, c in window)

    if best_ratio < 0.6:
        return None
    mid = len(best_confs) // 2
    if len(best_confs) % 2:
        return best_confs[mid]
    return (best_confs[mid - 1] + best_confs[mid]) / 2


# --- format validators --------------------------------------------------------------

AREA_UNITS = {
    "acre", "acres", "ac", "bigha", "bighas", "biswa", "biswansi",
    "hectare", "hectares", "ha", "guntha", "gunthas", "cent", "cents",
    "are", "ares", "sqm", "sqm.", "sq.m", "sq.m.", "sqmeter", "sqmetre",
    "sqft", "sq.ft", "sqyard", "gaj",
    # Devanagari (Hindi records)
    "एकड़", "एकड", "हेक्टेयर", "बीघा", "बिस्वा", "वर्गमील", "वर्गमीटर",
}
DATE_FORMATS = (
    "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%y",
    "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%B-%Y",
)


def _valid_area(value: str) -> bool:
    # Unit = first non-digit token after the number, with punctuation noise
    # stripped. Digit-bearing "units" (e.g. the biswa part of an acre-bigha-
    # biswa triplet like "0-2-5") are number continuation, not a unit.
    # Devanagari unit names work too (matras aren't in \w, so a letter-class
    # match would truncate Hindi units).
    match = re.search(r"(\d+(?:[.\-]\d+)?)\s*([^\s\d]+)?", value)
    if not match:
        return False
    unit = (match.group(2) or "")
    if any(ch.isdigit() for ch in unit):
        unit = ""  # e.g. "-5" tail of "0-2-5" (acre-bigha-biswa)
    unit = unit.strip(".-– ").lower()
    return unit in AREA_UNITS if unit else True  # bare number: plausible


def _valid_date(value: str) -> bool:
    cleaned = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", value.strip(), flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned)
    for fmt in DATE_FORMATS:
        try:
            datetime.strptime(cleaned, fmt)
            return True
        except ValueError:
            continue
    return False


def _valid_numberish(value: str) -> bool:
    """Survey/khasra/khata/mutation numbers: digits with / - . or letters."""
    return bool(re.fullmatch(r"[A-Za-z]{0,3}[\s./-]?\d+(?:[/.\-]\d+)*", value.strip()))


def _valid_name(value: str) -> bool:
    """Names/places: mostly letters (allow . and diacritics), ≥3 chars."""
    letters = re.sub(r"[^A-Za-zऀ-ॿ]", "", value)
    return len(value.strip()) >= 3 and len(letters) >= 3


VALIDATORS = {
    "owner_name": _valid_name,
    "village": _valid_name,
    "tehsil": _valid_name,
    "district": _valid_name,
    "land_classification": _valid_name,
    "area": _valid_area,
    "registration_date": _valid_date,
    "survey_number": _valid_numberish,
    "khata_number": _valid_numberish,
    "mutation_number": _valid_numberish,
}


def check_format(field_name: str, value: str) -> tuple[bool, Optional[str]]:
    """Returns (ok, reason-if-not-ok) for a found field value."""
    validator = VALIDATORS.get(field_name)
    if validator is None:
        return True, None
    if validator(value):
        return True, None
    return False, {
        "area": "expected a number with a land unit (e.g. '2.45 Acres')",
        "registration_date": "expected a parseable date (e.g. '15/03/2021')",
    }.get(field_name, "value does not match the expected pattern")


# --- main entry point -----------------------------------------------------------------

@dataclass
class ValidationOutcome:
    fields: dict[str, dict] = field(default_factory=dict)
    """{"owner_name": {"value": ..., "confidence": ..., "source": "ocr",
                        "format_ok": bool, "issue": str|None}}"""
    ocr_component: float = 0.0
    completeness: float = 0.0
    validity: float = 0.0
    average_confidence: float = 0.0
    status: str = "needs_review"
    issues: list[str] = field(default_factory=list)

    def report(self) -> dict:
        """The JSON stored alongside each record — the 'show your work' view."""
        return {
            "weights": WEIGHTS,
            "components": {
                "ocr_confidence": round(self.ocr_component, 1),
                "completeness": round(self.completeness, 3),
                "validity": round(self.validity, 3),
            },
            "average_confidence": round(self.average_confidence, 1),
            "threshold": config.REVIEW_CONFIDENCE_THRESHOLD,
            "status": self.status,
            "issues": self.issues,
        }


def validate(
    extraction: Extraction,
    ocr_words: list[tuple[str, float]],
    required: Optional[list[str]] = None,
) -> ValidationOutcome:
    """Attach confidences + format checks to an extraction and score it."""
    required = required if required is not None else config.REQUIRED_FIELDS
    outcome = ValidationOutcome()
    issues: list[str] = []

    found_confidences: list[float] = []

    for name in config.FIELDS:
        value = extraction.fields.get(name)
        entry: dict = {"value": value, "confidence": None, "source": "ocr",
                       "format_ok": None, "issue": None}
        if value is not None:
            conf = field_confidence(value, ocr_words)
            if conf is None:
                conf = UNMATCHED_FOUND_CONFIDENCE
                entry["source"] = "regex"
            entry["confidence"] = round(conf, 1)
            found_confidences.append(conf)
            ok, reason = check_format(name, value)
            entry["format_ok"] = ok
            entry["issue"] = None if ok else reason
            if not ok:
                issues.append(f"{name}: {reason} (got '{value}')")
        outcome.fields[name] = entry

    # --- components ------------------------------------------------------------
    outcome.ocr_component = (
        sum(found_confidences) / len(found_confidences)
        if found_confidences else 0.0
    )

    required_found = [f for f in required if extraction.fields.get(f) is not None]
    outcome.completeness = (
        len(required_found) / len(required) if required else 1.0
    )

    checked = [
        outcome.fields[f] for f in config.FIELDS
        if outcome.fields[f]["value"] is not None
        and VALIDATORS.get(f) is not None
    ]
    outcome.validity = (
        sum(1 for c in checked if c["format_ok"]) / len(checked)
        if checked else 1.0
    )

    outcome.average_confidence = 100 * round(
        WEIGHTS["ocr"] * (outcome.ocr_component / 100)
        + WEIGHTS["completeness"] * outcome.completeness
        + WEIGHTS["validity"] * outcome.validity,
        4,
    )

    # --- routing decision --------------------------------------------------------
    missing = [f for f in required if extraction.fields.get(f) is None]
    if missing:
        issues.append(
            "missing required fields: " + ", ".join(missing)
        )
    outcome.issues = issues

    hard_fail = bool(missing) or any(
        outcome.fields[f]["format_ok"] is False for f in required
    )
    if hard_fail or outcome.average_confidence < config.REVIEW_CONFIDENCE_THRESHOLD:
        outcome.status = "needs_review"
    else:
        outcome.status = "validated"

    return outcome
