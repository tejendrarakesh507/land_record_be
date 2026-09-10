"""Download Tesseract language packs (e.g. Hindi) into ./tessdata — no
system install needed. The backend automatically picks this folder up via
TESSDATA_PREFIX (see app/ocr.py).

Usage (from the project root):

    python scripts/fetch_indic_traineddata.py            # hindi (default)
    python scripts/fetch_indic_traineddata.py hin tel mar # multiple packs

Packs come from the official tessdata_fast repo:
https://github.com/tesseract-ocr/tessdata_fast
"""

import sys
import urllib.request
from pathlib import Path

BASE_URL = "https://github.com/tesseract-ocr/tessdata_fast/raw/main"
TESSDATA_DIR = Path(__file__).resolve().parent.parent / "tessdata"

DEFAULT_LANGS = ["hin"]


def main() -> int:
    langs = sys.argv[1:] or DEFAULT_LANGS
    # TESSDATA_PREFIX *replaces* the system tessdata dir, so a pack-only
    # folder would hide the system 'eng' — always fetch eng alongside.
    if "eng" not in langs:
        langs = ["eng", *langs]
    TESSDATA_DIR.mkdir(parents=True, exist_ok=True)

    for lang in langs:
        dest = TESSDATA_DIR / f"{lang}.traineddata"
        if dest.exists():
            print(f"[skip] {dest} already exists")
            continue
        url = f"{BASE_URL}/{lang}.traineddata"
        print(f"[down] {url} ...")
        try:
            urllib.request.urlretrieve(url, dest)
        except Exception as exc:
            print(f"[error] could not download '{lang}': {exc}")
            if dest.exists():
                dest.unlink()
            return 1
        size_kb = dest.stat().st_size // 1024
        print(f"[ok]   {dest} ({size_kb} KB)")

    print(
        "\nDone. The backend detects ./tessdata automatically on startup.\n"
        "Verify with:  curl http://localhost:8000/health  (languages list)\n"
        "Then upload a Hindi document — the audit trail will show "
        "ocr_language 'hin'."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
