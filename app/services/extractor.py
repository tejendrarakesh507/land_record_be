"""Field extraction stage: OCR text -> structured land-record fields.

Honest scope note (matches the review doc): this V1 extractor is
regex/keyword based — *not* NLP/NER or layout-aware yet. To stay useful on
real-world documents it is:

* **Order-independent** — every field is matched on its own label anywhere in
  the text, so a different field order or layout doesn't break it.
* **Label-tolerant** — each field accepts many label spellings, including
  common transliterated Hindi terms (Bhoomidar, Khasra, Intkal, ...).
* **OCR-noise tolerant** — common OCR mistakes are normalized before
  matching (O/0 in labels, stray colons, doubled spaces, line breaks).
"""

import re
from dataclasses import dataclass
from typing import Optional

# --- field definitions ----------------------------------------------------------

#: Each entry: canonical key -> list of alternative label patterns.
#: Labels are matched case-insensitively, followed by a separator
#: (: - = or 2+ spaces) and then the value (rest of line, capped length).
#: Devanagari variants cover Hindi-language records (OCR'd with the `hin`
#: language pack); transliterated variants cover English-script records.
LABELS: dict[str, list[str]] = {
    "owner_name": [
        r"owner(?:\s*name)?",
        r"name\s*of\s*owner",
        r"bhoomidar",            # भूमिदार — transliterated: landholder
        r"भूमिदार",
        r"khasredar",
        r"खातेदार",
        r"pattadar",
        r"पट्टादार",
        r"land\s*owner",
        r"khatedar",             # Bihar/MP records
    ],
    "survey_number": [
        r"survey\s*(?:no|number)",
        r"khasra\s*(?:no|number)?",
        r"खसरा",
        r"plot\s*(?:no|number)",
        r"सर्वे",
        r"s\.?\s*no",
        r"gis\s*(?:no|number)",
    ],
    "khata_number": [
        r"khata\s*(?:no|number)?",
        r"खाता",
        r"khatauni\s*(?:no|number)?",
        r"खातौनी",
        r"account\s*(?:no|number)",
        r"jamabandi\s*(?:no|number)?",
    ],
    "area": [
        r"area",
        r"rakba",                # रकबा — area in Hindi land records
        r"रकबा",
        r"क्षेत्रफल",
        r"कुल\s*(?:क्षेत्रफल|रकबा|एरिया|क्षेत्र)",   # UP khatauni totals
        r"total\s*area",
        r"extent",
        r"measurements?",
    ],
    "village": [
        r"village",
        r"gram",
        r"ग्राम",
        r"gaon",
        r"गाँव",
    ],
    "tehsil": [
        r"tehsil",
        r"तहसील",
        r"taluk[a]?",
        r"tehasil",              # common misspelling in records
        r"mandal",
    ],
    "district": [
        r"district",
        r"zila",
        r"जिला",
        r"जनपद",                # UP records use जनपद, not जिला
        r"zilla",
        r"jila",
    ],
    "land_classification": [
        r"classification",
        r"वर्गीकरण",
        r"land\s*(?:type|use)",
        r"bhumi\s*(?:type|varg)",
        r"भूमि\s*का\s*वर्ग",
        r"भूमि\s*(?:प्रकार|उपयोग|वर्ग)",
        r"भू-वर्ग",
        r"type\s*of\s*(?:land|soil)",
        r"chasaba?",             # चसबा — cultivation class (rough OCR form)
        r"nature\s*of\s*land",
    ],
    "mutation_number": [
        r"mutation\s*(?:no|number|id)?",
        r"intkal\s*(?:no|number)?",   # इंतकाल
        r"इंतकाल",
        r"intkaal\s*(?:no|number)?",
        r"दाखिल\s*खारिज",           # UP khatauni mutation column
        r"vardi\s*(?:no|number)?",
    ],
    "registration_date": [
        r"registration\s*(?:date)?",
        r"date\s*of\s*registration",
        r"registered?\s*(?:date|on)",
        r"panji\s*(?:date)?",    # पंजी — register
        r"पंजी(?:\s*दिनांक)?",
        r"पंजीकरण(?:\s*दिनांक)?",
        r"registry\s*date",
    ],
}

#: Values longer than this after a label are almost certainly a sentence,
#: not a field value (protects against "Area is the total extent..." prose).
MAX_VALUE_CHARS = 60


# --- text normalization ------------------------------------------------------------

def normalize_text(raw: str) -> str:
    """Make OCR output friendlier to regexes without touching the values.

    Only *label-adjacent* noise is fixed; field values pass through as OCR'd
    (they're later compared against the OCR word list for confidence).
    """
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    # Table pipes become wide gaps for the label-matching pass (the table
    # pairing step works on the raw text instead, where pipes survive).
    text = text.replace("|", "  ")
    # Tabs / many spaces -> double space (a "Label    Value" table becomes
    # "Label  Value", still matched via the 2+ space separator OR plain gap).
    text = re.sub(r"[ \t]{2,}", "  ", text)
    lines = []
    for line in text.split("\n"):
        # Drop table rule lines ("----", "|--|", "====").
        if re.fullmatch(r"[-=_|+~\s]+", line):
            continue
        lines.append(line.strip(" .|•"))
    return "\n".join(line for line in lines if line)


# --- extraction ----------------------------------------------------------------------

@dataclass
class Extraction:
    fields: dict[str, Optional[str]]

    def found(self) -> dict[str, str]:
        return {k: v for k, v in self.fields.items() if v}


def _build_field_regexes() -> dict[str, re.Pattern[str]]:
    """One regex per field trying all its label variants.

    A label may be followed by an optional "No./Number" (OCR often renders
    "No" as "N0" — both accepted), then a separator (: - = or a wide gap),
    then the value up to end-of-line / 2+ spaces / next label. Built once at
    import; reused for every document.
    """
    compiled: dict[str, re.Pattern[str]] = {}
    for key, labels in LABELS.items():
        label_alt = "|".join(labels)
        # Separator matches ("Owner Name: X"): a label may start anywhere a
        # whitespace run begins — titles/other text can precede it on the
        # same OCR line, and the required ":" separator is itself the
        # strong signal. (The gap fallback below stays strict.)
        pattern = (
            rf"(?:^|[ \t\n]+)(?:{label_alt})[ \t]*(?:[Nn][Oo0][. \t]*|number|संख्या|सं\.?|नं\.?|नम्बर|नंबर)?[ \t]*"
            rf"[:\-–=][ \t]*([^\n]{{1,{MAX_VALUE_CHARS}}}?)"
            rf"(?=[ \t]{{2,}}|\n|$)"        # end at wide gap / newline / EOL
        )
        compiled[key] = re.compile(pattern, re.IGNORECASE)
    return compiled


_FIELD_REGEXES = _build_field_regexes()

# Fallback when there's NO separator character — many Indian record formats
# print "Khasra No. 123/16" (label, then just spaces). We accept that, but
# require the value to look "field-ish" (short, not a full sentence).
# Whitespace is [ \t] throughout: no cross-line capture.
_GAP_REGEXES: dict[str, re.Pattern[str]] = {}
for _key, _labels in LABELS.items():
    _label_alt = "|".join(_labels)
    _GAP_REGEXES[_key] = re.compile(
        rf"(?:^|\n|[ \t]{{2,}})[ \t]*(?:{_label_alt})[ \t]*(?:[Nn][Oo0][. \t]*|number|संख्या|सं\.?|नं\.?|नम्बर|नंबर)?[ \t]+"
        rf"([^\n]{{1,{MAX_VALUE_CHARS}}}?)"
        rf"(?=[ \t]{{2,}}|\n|$)",
        re.IGNORECASE,
    )

#: Descriptive tail tolerated after a table-cell label, e.g. the khatauni
#: owner column header "खातेदार का नाम एवं पिता का नाम".
_CELL_TAIL = (r"(?:(?:का|की|एवं|और|पिता|पति|शिकायत|रखिश्तेवार|नाम|संख्या|\([^)]*\))"
              r"[.\s/]*)*(?:[.\s/ऀ-ःऺ-ॏ‌‍]*)")

#: One alternation of every label, used to reject gap-captured "values"
#: that are actually the next table column's header (e.g. a bare header row
#: "खाता सं. | खसरा सं. | ..." must not leak "खसरा सं" as a khata number).
_ANY_LABEL_START = re.compile(
    r"^\s*(?:" + "|".join(
        pattern for labels in LABELS.values() for pattern in labels
    ) + r")\s*(?:[Nn][Oo0][.\s]*|number|संख्या|सं\.?|नं\.?)?(\s|$|[:.\-–=])",
    re.IGNORECASE,
)

#: A single table cell matched against a field: "खाता सं." -> khata_number.
_CELL_REGEXES: dict[str, re.Pattern[str]] = {
    key: re.compile(
        rf"^\s*(?:{'|'.join(labels)})\s*(?:[Nn][Oo0][.\s]*|number|संख्या|सं\.?|नं\.?)?\s*{_CELL_TAIL}$",
        re.IGNORECASE,
    )
    for key, labels in LABELS.items()
}


def _clean_value(value: str) -> Optional[str]:
    value = value.strip(" .:-–|,")
    # Drop trailing label fragments captured across a table cell boundary.
    value = re.sub(r"[ \t]{2,}.*$", "", value).strip()
    # Drop a leading label fragment caught inside the value, e.g. the
    # OCR-mangled "N0:" in "N0: 210/5". Colon-anchored so real values like
    # "K-42" or "15/03/2021" are untouched.
    value = re.sub(r"^[A-Za-z][A-Za-z0-9]{0,2}\s*:\s*", "", value).strip()
    # A *unit* parenthetical right after an area label is part of the value:
    # "Total area: (ha) 0.3120" means 0.3120 ha (UP Bhulekh printout). Strip
    # the unit and keep the number; other leading parens (e.g. a "(9)" column
    # number caught from a neighbouring table cell) stay disqualifying.
    value = re.sub(
        r"^\(\s*(?:ha|ho|hectares?|acres?|एकड़|एकड|हेक्टेयर|बीघा|वर्गमीटर)\s*\)\s*",
        "", value, flags=re.IGNORECASE,
    ).strip()
    # Parenthetical text is annotation, never a value (e.g. the "(एकड़)"
    # unit note in a khatauni table's क्षेत्रफल column header).
    if value.startswith("("):
        return None
    # "N/A", "-", "..." placeholders count as missing.
    if not value or value.lower() in {"n/a", "na", "nil", "none", "--", "-"}:
        return None
    # Reject junk single-char captures, but keep legit single digits
    # (khata/mutation numbers like "7" are real).
    if len(value) < 2 and not value.isdigit():
        return None
    return value


def _extract_table_pairs(raw_text: str) -> dict[str, str]:
    """Positional extraction for table-style documents (UP khatauni etc.).

    Government download templates print field names in a header row and the
    values in the row(s) beneath::

        खाता सं. | खसरा सं. | खातेदार का नाम | भूमि का वर्ग | क्षेत्रफल | दाखिल खारिज
        42      | 123/16   | रामलाखन ...   | चाही        | 2.45    | 88

    We find a line where >=2 pipe/gap-separated cells are recognizable field
    labels, then map the next line's cells positionally onto those fields.
    Returns {} when nothing matches (the caller falls back to label matching).
    """
    cell_split = re.compile(r"\s*\|\s*|[ \t]{2,}")
    for line, nxt in _adjacent_lines(raw_text):
        header = [c.strip() for c in cell_split.split(line) if c.strip()]
        if len(header) < 2:
            continue
        cells = [c.strip() for c in cell_split.split(nxt) if c.strip()]
        if len(cells) != len(header):
            continue

        row: dict[str, str] = {}
        for head, value in zip(header, cells):
            for key, cell_re in _CELL_REGEXES.items():
                if key not in row and cell_re.fullmatch(head):
                    cleaned = _clean_value(value)
                    if cleaned:
                        row[key] = cleaned
                    break
        # Only trust the pairing when at least half the columns looked like
        # real field labels — otherwise it's probably not a records table.
        recognized = sum(1 for h in header if any(
            cr.fullmatch(h) for cr in _CELL_REGEXES.values()
        ))
        if recognized >= 2 and recognized >= len(header) // 2:
            return row
    return {}


def _adjacent_lines(raw_text: str):
    """Yield (line, next_line) pairs over the raw (pipe-preserved) text."""
    lines = [ln.strip() for ln in raw_text.replace("\r\n", "\n").split("\n")]
    lines = [ln for ln in lines if ln]
    for i in range(len(lines) - 1):
        yield lines[i], lines[i + 1]


# --- UP Bhulekh portal download template (English + Hindi) ---------------------------

#: The upbhulekh.gov.in khatauni is a numbered-column table:
#: "(2) Name/name of father-husband..." / "(2) नाम/पिता-पति-संरक्षक..." with
#: values in rows beneath ("1) Amit Kumar Srivastava / ..." /
#: "1) राजवीर सिंह / धर्मपाल सिंह / ..."). Generic label matching can't pair
#: those — this parser does, positionally, for both portal languages.
_UPBHULEKH_MARKERS = (
    re.compile(r"bhulekh|khatauni|खातौनी|खतौनी", re.IGNORECASE),
    re.compile(r"account\s*(?:no|number)|खाता\s*(?:संख्या|सं०)", re.IGNORECASE),
)
#: Holders-table header, EN: "(2) Name/name of father-husband...", HI:
#: "(2) नाम/पिता-पति-संरक्षक-प्रबंधक का नाम".
_UPB_NAME_HEADER = re.compile(
    r"name\s*/\s*name\s+of\s+father|नाम\s*/\s*पिता", re.IGNORECASE
)
#: An entry row's holder: "1) Amit Kumar Srivastava / ..." / "1) राजवीर सिंह /
#: ...". The serial marker ("N)", "N.", "N}") can sit mid-line (OCR sometimes
#: prefixes the row with a neighbouring column's khasra number), so it is
#: searched, not anchored. The name must start with a letter (Latin or
#: Devanagari) — that skips the numeric cells ("1) 1/2", "1) 0.3120")
#: sharing the row.
_UPB_ENTRY_NAME = re.compile(
    r"(?:^|[\s|])\s*\(?\d{1,2}\s*\)?\s*[).:>}]?\s+"
    r"([A-Zऀ-ॿ][A-Za-zऀ-ॿ.' ]{3,50}?)(?=\s*/\s|\s{2,}|\||$)"
)
#: Khasra/gata number: short "78/2" style. Lookarounds reject dates
#: (12/02/2019), case numbers (2019/314) and parts of longer chains.
_UPB_KHASRA = re.compile(r"(?<![\d/])(\d{1,3}/\d{1,3})(?![\d/])")
#: "Case No. 2019/314" / "वाद सं० 2019/541" — a revenue suit is the
#: दाखिल खारिज equivalent.
_UPB_CASE = re.compile(
    r"(?:case|वाद)\s*(?:no\.?|number|सं०?\.?|संख्या)?\s*[:\-]?\s*(\d{3,4}/\d{2,4})",
    re.IGNORECASE,
)
#: Standalone suit-number line (OCR often splits "Case No." from its value).
_UPB_CASE_LINE = re.compile(r"^(1[89]\d{2}|20\d{2})/\d{2,4}$")
#: "Total area: (ha) 0.3120" (English portal).
_UPB_TOTAL_AREA = re.compile(
    r"total\s+area\s*:?\s*\(?\s*ha\s*\.?\s*\)?\s*:?\s*([\d.]+)", re.IGNORECASE
)
#: "कुल क्षेत्रफल : 4.60" — Hindi totals (when the number is digits; the
#: portal also spells it out in words, handled by the line fallback below).
_UPB_KUL_AREA = re.compile(r"कुल\s*क्षेत्रफल\s*:?\s*([0-9][0-9.]*)")
#: A bare decimal on its own line — the Hindi table's area column, split
#: off by OCR: "0.4280".
_UPB_AREA_LINE = re.compile(r"^\s*([0-9]+\.[0-9]+)\s*$", re.MULTILINE)
#: Order-date hint: "Order dt" / "आदेश दिनांक". The date itself may sit a
#: line below the hint (and after other columns), so we take the first
#: date-looking token in a window after the hint instead of requiring it
#: adjacent.
_UPB_ORDER_HINT = re.compile(
    r"order\s+(?:dt\.?|dated|date)|आदेश\s*दिनांक", re.IGNORECASE
)
_UPB_DATE = re.compile(r"\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{2,4}")


def _extract_upbhulekh(raw_text: str) -> dict[str, str]:
    """Extract from the upbhulekh.gov.in khatauni layout (EN + HI portals).

    Returns {} unless the text carries both template markers, so ordinary
    records never take this path. Values found here override generic label
    matches — a template-specific parse is the stronger signal.
    """
    if not all(marker.search(raw_text) for marker in _UPBHULEKH_MARKERS):
        return {}

    out: dict[str, str] = {}
    lines = [ln.strip() for ln in raw_text.replace("\r\n", "\n").split("\n")]
    lines = [ln for ln in lines if ln]

    # Owner: first "N) ..." entry row under the holders-table header. Its
    # first segment is the holder; the rest (after " / ") is father/guardian.
    header_idx = None
    for i, ln in enumerate(lines):
        if _UPB_NAME_HEADER.search(ln):
            header_idx = i
            break
    if header_idx is not None:
        for cand in lines[header_idx + 1 : header_idx + 8]:
            m = _UPB_ENTRY_NAME.search(cand)
            if not m:
                continue
            name = re.split(r"\s{2,}|\s*/\s*|\|", m.group(1))[0]
            name = re.sub(r"[\s.]*\d+\s*$", "", name).strip(" .:-|,")
            if len(name) >= 4 and name[0].isalpha():
                out["owner_name"] = name
            break  # serial-1 holder only — the primary account holder

    # Khasra/gata: the short d/d token that repeats most often across the
    # holders and transfer tables (single sightings are usually share
    # fractions like "1/2"; ties keep first-seen order, and the khasra
    # column precedes the share column in every row).
    counts: dict[str, int] = {}
    for tok in _UPB_KHASRA.findall(raw_text):
        counts[tok] = counts.get(tok, 0) + 1
    ranked = sorted(counts, key=lambda tok: -counts[tok])
    if ranked and counts[ranked[0]] >= 2:
        out["survey_number"] = ranked[0]

    # Area, most specific first: English totals line ("Total area: (ha)"),
    # Hindi totals line ("कुल क्षेत्रफल : 4.60"), then the bare decimal the
    # Hindi table emits on its own line. The portal's areas are hectares.
    m = _UPB_TOTAL_AREA.search(raw_text) or _UPB_KUL_AREA.search(raw_text)
    if m:
        out["area"] = f"{m.group(1)} ha"
    else:
        m = _UPB_AREA_LINE.search(raw_text)
        if m:
            out["area"] = f"{m.group(1)} ha"

    # Mutation (revenue suit) number: "Case No. 2019/314" / "वाद सं० 2019/541",
    # else a standalone suit-number line.
    m = _UPB_CASE.search(raw_text)
    if not m:
        for ln in lines:
            if _UPB_CASE_LINE.match(ln):
                m = re.match(r"(.+)", ln)
                break
    if m:
        out["mutation_number"] = m.group(1).replace(" ", "")

    # Order date: first date-looking token within a window after the hint.
    m = _UPB_ORDER_HINT.search(raw_text)
    if m:
        d = _UPB_DATE.search(raw_text, m.end(), m.end() + 300)
        if d:
            out["registration_date"] = re.sub(r"\s*([./-])\s*", r"\1", d.group(0))

    return out


def extract_fields(text: str) -> Extraction:
    """Extract all fields from OCR text.

    Two strategies, most-specific first:

    1. **Label matching** — each field matched independently on its own
       label anywhere in the text, so field order/layout doesn't matter.
    2. **Table pairing** — header row of labels + value row beneath it
       (UP khatauni download template).

    Precedence per field: a separator-style label match ("Owner Name: X")
    beats a table cell, which beats a loose gap-style match ("Owner Name
    X") — gap matches are the noisiest, and in table documents the header
    cells themselves can look like gap matches.
    """
    normalized = normalize_text(text)
    fields: dict[str, Optional[str]] = {}
    table_pairs = _extract_table_pairs(text)

    # Pre-join wrapped lines: "Owner Name:\nRAM LAKHAN YADAV" -> one line.
    # A line that ends right after a label separator gets its value from
    # the next line.
    joined = re.sub(
        r"(:|\-|–|=)\s*\n\s*", r"\1 ", normalized
    )

    for key, regex in _FIELD_REGEXES.items():
        match = regex.search(joined)
        if match:
            fields[key] = _clean_value(match.group(1))
        elif key in table_pairs:
            fields[key] = table_pairs[key]
        else:
            gap_match = _GAP_REGEXES[key].search(joined)
            if gap_match:
                candidate = _clean_value(gap_match.group(1))
                # A gap "value" that is itself another label is almost
                # certainly a table header cell, not a value.
                if candidate and _ANY_LABEL_START.match(candidate):
                    candidate = None
                fields[key] = candidate
            else:
                fields[key] = None

    # Anything still missing: try the table pairing as a last resort.
    for key, value in table_pairs.items():
        if fields.get(key) is None:
            fields[key] = value

    # Template-specific parse (UP Bhulekh portal, EN + HI) wins outright: it
    # understands the numbered-column layout generic matching cannot.
    for key, value in _extract_upbhulekh(text).items():
        fields[key] = value

    return Extraction(fields=fields)
