"""Generate 5 known-good demo documents for the SIH demo (review-doc TODO #3).

Because V1 extraction is regex/keyword based, demos should use prepared
samples rather than arbitrary live uploads. Run from the project root:

    python samples/generate_samples.py

Creates samples/generated/ with:

  1. 01_clean_english.png    — clean printed record, all 10 fields (auto-pass)
  2. 02_transliterated.png   — Hindi-term labels (Bhoomidar/Khasra/Rakba/Intkal)
  3. 03_missing_fields.png   — missing district/mutation -> routed to review
  4. 04_noisy_rotated.png    — noise + 3deg skew -> preprocessing + low confidence
  5. 05_digital_pdf.pdf      — text-layer PDF (works even without Tesseract)

  plus expected_fields.json describing what each document contains.
"""

import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT_DIR = Path(__file__).resolve().parent / "generated"

FONT_CANDIDATES = [
    # Windows
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    # Linux / macOS
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]

# Devanagari-capable fonts (for the Hindi sample; rendering also needs
# Pillow built with libraqm for complex-script shaping).
DEVANAGARI_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\Nirmala.ttf",      # Windows Nirmala UI
    r"C:\Windows\Fonts\Mangal.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Devanagari Sangam MN.ttc",
]

# The official UP Bhulekh (upbhulekh.gov.in) download layout: header-block
# label pairs above a table whose header row holds the column names and the
# row beneath holds the values. Columns are separated by wide gaps (not
# pipes) so they survive OCR when the PDF is printed/scanned.
UP_KHATAUNI_LINES = [
    "भूमि अभिलेख की प्रतिलिपि (खातौनी)",
    "जनपद: प्रयागराज    तहसील: सदर    ग्राम: रामपुर",
    "खातौनी संख्या: 142    फसली वर्ष: 1430-1433",
    "--------------------------------------------------------------------------",
    "खाता सं.    खसरा सं.    खातेदार का नाम एवं पिता का नाम    भूमि का वर्ग    क्षेत्रफल (एकड़)    दाखिल खारिज",
    "42    123/16    रामलाखन सिंह    चाही    2.45    88",
    "--------------------------------------------------------------------------",
    "पंजीकरण दिनांक: 15/03/2021",
]

HINDI_LINES = [
    "उत्तर प्रदेश भू-अभिलेख - खातौनी उद्धरण",
    "",
    "भूमिदार: रमेश सिंह",
    "खसरा संख्या: 77/3",
    "खाता संख्या: 19",
    "क्षेत्रफल: 4.60 हेक्टेयर",   # रकबा also supported, but OCRs less reliably
    "ग्राम: दीनदयालपुर",
    "तहसील: फूलपुर",
    "जिला: प्रयागराज",
    "वर्गीकरण: चाही",
    "इंतकाल संख्या: 45",
    "पंजी दिनांक: 02/11/2020",
    "",
    "SIH26018 डेमो नमूना (Team Xero6)",
]

HEADER = "STATE RECORD OF RIGHTS  --  JAMABANDI EXTRACT"
FOOTER = "Generated sample document for SIH26018 demo (Team Xero6)"

RECORDS = {
    "01_clean_english.png": {
        "description": "Clean printed record; expected to auto-validate.",
        "lines": [
            HEADER,
            "",
            "Owner Name: RAM LAKHAN YADAV",
            "Survey No: 123/16",
            "Khata No: 42",
            "Area: 2.45 Acres",
            "Village: Rampur",
            "Tehsil: Sadar",
            "District: Prayagraj",
            "Classification: Agricultural",
            "Mutation No: 88",
            "Registration Date: 15/03/2021",
            "",
            FOOTER,
        ],
        "expected": {
            "owner_name": "RAM LAKHAN YADAV", "survey_number": "123/16",
            "khata_number": "42", "area": "2.45 Acres", "village": "Rampur",
            "tehsil": "Sadar", "district": "Prayagraj",
            "classification": "Agricultural", "mutation": "88",
            "registration": "15/03/2021",
        },
    },
    "02_transliterated.png": {
        "description": "Hindi-term transliterated labels (Bhoomidar/Khasra/Rakba).",
        "lines": [
            "UP BHULEKH -- KHASRA VARSIK RECORD",
            "",
            "Bhoomidar: RAMESH SINGH",
            "Khasra No: 77/3",
            "Khatauni No: 19",
            "Rakba: 4.60 Hectares",
            "Gram: Deendayalpur",
            "Tehsil: Phulpur",
            "Zila: Prayagraj",
            "Classification: Chahi",
            "Intkal No: 45",
            "Panji Date: 02/11/2020",
            "",
            FOOTER,
        ],
        "expected": {
            "owner_name": "RAMESH SINGH", "survey_number": "77/3",
            "khata_number": "19", "area": "4.60 Hectares",
            "village": "Deendayalpur", "tehsil": "Phulpur",
            "district": "Prayagraj", "classification": "Chahi",
            "mutation": "45", "registration": "02/11/2020",
        },
    },
    "03_missing_fields.png": {
        "description": "Missing district/mutation -> demonstrates human-review routing.",
        "lines": [
            HEADER,
            "",
            "Owner Name: SITA DEVI",
            "Survey No: 55/2",
            "Khata No: 7",
            "Area: 1.20 Acres",
            "Village: Bharouli",
            "Tehsil: Karchhana",
            "Classification: Chahi",
            "",
            FOOTER,
        ],
        "expected": {
            "owner_name": "SITA DEVI", "survey_number": "55/2",
            "khata_number": "7", "area": "1.20 Acres",
            "village": "Bharouli", "tehsil": "Karchhana",
            "classification": "Chahi",
            "district": None, "mutation": None, "registration": None,
        },
    },
}


def load_font(size: int) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    print(f"  [warn] no system TTF font found; using PIL default bitmap font")
    return ImageFont.load_default()


def render_png(lines: list[str], path: Path, *, rotate_deg: float = 0.0,
               noise: bool = False) -> None:
    font = load_font(28)
    title_font = load_font(24)
    width = 900
    line_height = 46
    height = 90 + line_height * len(lines)
    img = Image.new("RGB", (width, height), color="white")
    draw = ImageDraw.Draw(img)

    y = 40
    for i, line in enumerate(lines):
        f = title_font if (i == 0 or line == FOOTER) else font
        draw.text((50, y), line, fill="black", font=f)
        y += line_height

    # Light table rule under the header, like a real extract.
    draw.line([(50, 96), (width - 50, 96)], fill="black", width=2)

    if noise:
        rng = random.Random(7)
        arr = img.load()
        for _ in range(width * height // 400):
            x, y = rng.randrange(width), rng.randrange(height)
            arr[x, y] = (0, 0, 0)
        img = img.filter(ImageFilter.GaussianBlur(0.6))

    if rotate_deg:
        img = img.rotate(rotate_deg, expand=False, fillcolor="white",
                         resample=Image.BICUBIC)

    img.save(path)


def render_pdf(lines: list[str], path: Path) -> None:
    """Digital-born PDF with a real text layer (no OCR needed).

    Latin text uses Helvetica; Devanagari lines are shaped with HarfBuzz
    via insert_htmlbox + a system Devanagari font (same route as the Hindi
    sample), so the text layer stays real, searchable text.
    """
    try:
        import pymupdf  # PyMuPDF (modern name)
    except ImportError:  # older PyMuPDF releases
        import fitz as pymupdf

    has_devanagari = any("ऀ" <= ch <= "ॿ" for line in lines for ch in line)
    dev_font = next((c for c in DEVANAGARI_FONT_CANDIDATES if Path(c).exists()), None)

    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)  # US Letter, points
    if has_devanagari and dev_font:
        fonts_dir = str(Path(dev_font).parent)
        html = "<div style='font-family: dev; font-size: 12px; line-height: 1.9'>" + \
            "<br>".join(line or "&nbsp;" for line in lines) + "</div>"
        css = f"@font-face {{font-family: dev; src: url({Path(dev_font).name});}}"
        page.insert_htmlbox(
            pymupdf.Rect(40, 50, 570, 760), html,
            css=css, archive=pymupdf.Archive(fonts_dir),
        )
    else:
        y = 72
        for line in lines:
            page.insert_text((54, y), line, fontname="helv", fontsize=13)
            y += 24
    doc.save(str(path))
    doc.close()


def render_hindi_png(lines: list[str], path: Path) -> bool:
    """Render the Devanagari sample via PyMuPDF's HarfBuzz shaping.

    Pillow is skipped deliberately: its Windows wheels don't always ship
    libraqm, and without it Devanagari renders with broken conjuncts (which
    would demo badly). MuPDF shapes complex scripts natively. Returns False
    (and skips the sample) when no Devanagari font is available.
    """
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf

    font_path = None
    for candidate in DEVANAGARI_FONT_CANDIDATES:
        if Path(candidate).exists():
            font_path = candidate
            break
    if font_path is None:
        print("  [skip] 06_hindi: no Devanagari font found on this machine")
        return False

    fonts_dir = str(Path(font_path).parent)
    html = "<div style='font-family: dev; font-size: 16px; line-height: 2.1'>" + \
        "<br>".join(line or "&nbsp;" for line in lines) + "</div>"
    css = f"@font-face {{font-family: dev; src: url({Path(font_path).name});}}"

    doc = pymupdf.open()
    page = doc.new_page(width=650, height=880)
    archive = pymupdf.Archive(fonts_dir)
    try:
        page.insert_htmlbox(
            pymupdf.Rect(30, 20, 620, 860), html, css=css, archive=archive
        )
    except Exception as exc:
        print(f"  [skip] 06_hindi: Devanagari shaping failed ({exc})")
        return False
    pix = page.get_pixmap(dpi=300)
    img = Image.open(__import__("io").BytesIO(pix.tobytes("png")))
    img.save(path)
    return True


def render_up_khatauni_pdf(lines: list[str], path: Path) -> bool:
    """Image-based PDF that mimics a downloaded-then-scanned khatauni.

    Devanagari PDF *text layers* generated with embedded fonts extract as
    garbled Unicode (shaped glyph ids don't round-trip through the font's
    cmap), so we rasterize the shaped page to an image and embed that.
    The backend then reads it the way it reads real scans — via OCR.
    """
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf

    font_path = next((c for c in DEVANAGARI_FONT_CANDIDATES if Path(c).exists()), None)
    if font_path is None:
        print("  [skip] 07_up_khatauni: no Devanagari font found")
        return False

    import html as html_mod
    html = "<div style='font-family: dev; font-size: 16px; line-height: 2.4'>" + \
        "<br>".join(html_mod.escape(line).replace("    ", "&emsp;&emsp;") or "&nbsp;"
                    for line in lines) + "</div>"
    css = f"@font-face {{font-family: dev; src: url({Path(font_path).name});}}"

    doc = pymupdf.open()
    page = doc.new_page(width=1250, height=1000)
    try:
        page.insert_htmlbox(
            pymupdf.Rect(30, 24, 1220, 980), html,
            css=css, archive=pymupdf.Archive(str(Path(font_path).parent)),
        )
    except Exception as exc:
        print(f"  [skip] 07_up_khatauni: shaping failed ({exc})")
        return False
    pix = page.get_pixmap(dpi=300)
    # Embed as a grayscale JPEG (a 300dpi lossless embed would be ~37 MB —
    # real scans are compressed, and so is this one).
    img = Image.open(__import__("io").BytesIO(pix.tobytes("png"))).convert("L")
    buf = __import__("io").BytesIO()
    img.save(buf, format="JPEG", quality=82)
    scan = pymupdf.open()
    scan_page = scan.new_page(width=1250, height=1000)
    scan_page.insert_image(pymupdf.Rect(0, 0, 1250, 1000), stream=buf.getvalue())
    scan.save(str(path))
    return True


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict] = {}

    for name, spec in RECORDS.items():
        path = OUT_DIR / name
        render_png(spec["lines"], path)
        manifest[name] = {
            "description": spec["description"],
            "expected_fields": spec["expected"],
            "expected_pipeline_result": (
                "validated (auto-pass)"
                if name.startswith("01") else "validated (auto-pass)"
            ),
        }
        print(f"  wrote {path}")

    # 4. Noisy + skewed scan -> preprocessing demo, lower confidence.
    noisy_lines = RECORDS["01_clean_english.png"]["lines"]
    noisy_path = OUT_DIR / "04_noisy_rotated.png"
    render_png(noisy_lines, noisy_path, rotate_deg=3.0, noise=True)
    manifest["04_noisy_rotated.png"] = {
        "description": "Noisy, 3deg-skewed scan of record 01; preprocessing "
                       "(denoise/deskew/binarize) demo + lower confidence.",
        "expected_fields": RECORDS["01_clean_english.png"]["expected"],
        "expected_pipeline_result": "needs_review (lower OCR confidence)",
    }
    print(f"  wrote {noisy_path}")

    # 5. Digital PDF with a text layer.
    pdf_lines = [
        "RECORD OF RIGHTS -- COMPUTER GENERATED EXTRACT",
        "",
        "Owner Name: MOHAMMAD IRFAN",
        "Survey No: 901/4",
        "Khata No: 14",
        "Area: 0.75 Acres",
        "Village: Saidabad",
        "Tehsil: Sadar",
        "District: Prayagraj",
        "Classification: Agricultural",
        "Mutation No: 31",
        "Registration Date: 08/01/2022",
    ]
    pdf_path = OUT_DIR / "05_digital_pdf.pdf"
    render_pdf(pdf_lines, pdf_path)
    manifest["05_digital_pdf.pdf"] = {
        "description": "Digital-born PDF with a real text layer (works even "
                       "without Tesseract installed).",
        "expected_fields": {
            "owner_name": "MOHAMMAD IRFAN", "survey_number": "901/4",
            "khata_number": "14", "area": "0.75 Acres",
            "village": "Saidabad", "tehsil": "Sadar",
            "district": "Prayagraj", "classification": "Agricultural",
            "mutation": "31", "registration": "08/01/2022",
        },
        "expected_pipeline_result": "validated (auto-pass)",
    }
    print(f"  wrote {pdf_path}")

    # 6. Hindi (Devanagari) record — exercises the `hin` language pack.
    hindi_path = OUT_DIR / "06_hindi_devanagari.png"
    if render_hindi_png(HINDI_LINES, hindi_path):
        manifest["06_hindi_devanagari.png"] = {
            "description": "Hindi (Devanagari) record — OCR'd with the "
                           "'hin' pack; extractor handles Devanagari labels.",
            "expected_fields": {
                "owner_name": "रमेश सिंह", "survey_number": "77/3",
                "khata_number": "19", "area": "4.60 हेक्टेयर",
                "village": "दीनदयालपुर", "tehsil": "फूलपुर",
                "district": "प्रयागराज", "classification": "चाही",
                "mutation": "45", "registration": "02/11/2020",
            },
            "note": "If OCR misreads a Devanagari label (e.g. रकबा as "
                    "'Thal'), the record correctly routes to needs_review — "
                    "that's the human-in-the-loop design working.",
            "expected_pipeline_result": "validated (auto-pass)",
        }
        print(f"  wrote {hindi_path}")

    # 7. UP khatauni (official upbhulekh.gov.in download template layout).
    up_path = OUT_DIR / "07_up_khatauni.pdf"
    if render_up_khatauni_pdf(UP_KHATAUNI_LINES, up_path):
        manifest["07_up_khatauni.pdf"] = {
        "description": "UP Bhulekh khatauni download layout: header-block "
                       "pairs (जनपद/तहसील/ग्राम) + column table with "
                       "labels in the header row, values beneath. Image-"
                       "based PDF (JPEG scan), read via OCR.",
        "expected_fields": {
            "owner_name": "रामलाखन सिंह", "survey_number": "123/16",
            "khata_number": "142", "area": "2.45", "village": "रामपुर",
            "tehsil": "सदर", "district": "प्रयागराज",
            "classification": "चाही", "mutation": "88",
            "registration": "15/03/2021",
        },
        "expected_pipeline_result": "validated (auto-pass)",
    }
        print(f"  wrote {up_path}")

    manifest_path = OUT_DIR / "expected_fields.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"  wrote {manifest_path}")
    print("\nDemo flow:")
    print("  1. Start the server:  uvicorn app.main:app --reload")
    print("  2. Open http://localhost:8000/docs")
    print("  3. POST /api/records/upload with each file in samples/generated/")
    print("  4. GET  /api/dashboard  |  GET /api/records/{id}/map")


if __name__ == "__main__":
    main()
