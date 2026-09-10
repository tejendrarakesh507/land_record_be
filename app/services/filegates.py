"""Upload gates: extension + magic bytes + size (spec §6 item 7)."""
from pathlib import Path
import filetype
from fastapi import HTTPException
from app.core.config import ALLOWED_EXTENSIONS, MAX_UPLOAD_MB

_EXT_TO_MIME = {
    ".png": {"image/png"}, ".jpg": {"image/jpeg"}, ".jpeg": {"image/jpeg"},
    ".tif": {"image/tiff"}, ".tiff": {"image/tiff"}, ".bmp": {"image/bmp"},
    ".webp": {"image/webp"}, ".pdf": {"application/pdf"},
}

def validate_upload(filename: str, data: bytes) -> str:
    ext = Path(filename or "upload").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"Unsupported file type '{ext or '(none)'}'. Allowed: "
                                 + ", ".join(sorted(ALLOWED_EXTENSIONS)))
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File exceeds the {MAX_UPLOAD_MB:g} MB limit "
                                 f"({len(data) / 1024 / 1024:.1f} MB).")
    kind = filetype.guess(data)
    allowed_mimes = _EXT_TO_MIME.get(ext)
    if allowed_mimes is None:
        # defensive: ext passed the ALLOWED_EXTENSIONS gate but is missing from
        # the mime map — refuse rather than raise KeyError (500).
        raise HTTPException(400, f"Unsupported file type '{ext}'. Allowed: "
                                 + ", ".join(sorted(ALLOWED_EXTENSIONS)))
    if kind is None or kind.mime not in allowed_mimes:
        raise HTTPException(400, "File content does not match its extension "
                                 "(failed magic-byte check).")
    return ext
