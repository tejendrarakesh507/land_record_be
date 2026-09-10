"""Shim: ported V1 modules import `config` as a sibling module.
Re-export everything from the real config so the port is byte-identical."""
from app.core.config import *  # noqa: F401,F403
from app.core.config import (APP_NAME, APP_VERSION, BASE_DIR, DATA_DIR, UPLOAD_DIR,  # noqa: F401
                             LOCAL_TESSDATA_DIR, ALLOWED_EXTENSIONS, FIELDS, REQUIRED_FIELDS,
                             MAX_UPLOAD_MB, OCR_LANGUAGES, OCR_PREPROCESS, OCR_DPI,
                             OCR_MIN_TEXT_CONFIDENCE, REVIEW_CONFIDENCE_THRESHOLD, ensure_dirs)
