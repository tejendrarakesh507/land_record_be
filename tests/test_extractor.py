"""Extractor tests: the review doc's open question #2 — what happens with a
different field order / layout / labels? These tests pin down the answer:
each field is matched independently, so order never matters."""

from app.services.extractor import extract_fields


def test_standard_colon_layout():
    text = """
Owner Name: RAM LAKHAN YADAV
Khasra No: 123/16
Khata No: 42
Area: 2.45 Acres
Village: Rampur
Tehsil: Sadar
District: Prayagraj
Classification: Agricultural
Mutation No: 88
Registration Date: 15/03/2021
"""
    fields = extract_fields(text).fields
    assert fields["owner_name"] == "RAM LAKHAN YADAV"
    assert fields["survey_number"] == "123/16"
    assert fields["khata_number"] == "42"
    assert fields["area"] == "2.45 Acres"
    assert fields["village"] == "Rampur"
    assert fields["tehsil"] == "Sadar"
    assert fields["district"] == "Prayagraj"
    assert fields["land_classification"] == "Agricultural"
    assert fields["mutation_number"] == "88"
    assert fields["registration_date"] == "15/03/2021"


def test_field_order_does_not_matter():
    """Same fields, completely shuffled — extraction must be identical."""
    text = """
District: Prayagraj
Registration Date: 15/03/2021
Owner Name: SITA DEVI
Area: 1.20 Hectares
Village: Bharouli
Survey No: 55/2
Tehsil: Karchhana
Khata No: 7
Mutation No: 12
Classification: Chahi
"""
    fields = extract_fields(text).fields
    assert fields["owner_name"] == "SITA DEVI"
    assert fields["survey_number"] == "55/2"
    assert fields["district"] == "Prayagraj"
    assert fields["area"] == "1.20 Hectares"
    assert fields["village"] == "Bharouli"


def test_dash_and_equals_separators():
    text = """
Owner Name - MOHAMMAD IRFAN
Khasra No - 901/4
Area = 0.75 Acres
Village - Saidabad
"""
    fields = extract_fields(text).fields
    assert fields["owner_name"] == "MOHAMMAD IRFAN"
    assert fields["survey_number"] == "901/4"
    assert fields["area"] == "0.75 Acres"
    assert fields["village"] == "Saidabad"


def test_gap_layout_without_separator():
    """Many Indian record formats print 'Khasra No. 123/16' with no colon."""
    text = """
Khasra No. 123/16
Owner Name RAM LAKHAN
Area 3.10 Acres
Village Rampur
"""
    fields = extract_fields(text).fields
    assert fields["survey_number"] == "123/16"
    assert fields["owner_name"] == "RAM LAKHAN"
    assert fields["area"] == "3.10 Acres"
    assert fields["village"] == "Rampur"


def test_transliterated_hindi_labels():
    text = """
Bhoomidar: RAMESH SINGH
Khasra: 77/3
Khatauni: 19
Rakba: 4.60 Hectares
Gram: Deendayalpur
Tehsil: Phulpur
Zila: Prayagraj
Intkal No: 45
Panji Date: 02/11/2020
"""
    fields = extract_fields(text).fields
    assert fields["owner_name"] == "RAMESH SINGH"
    assert fields["survey_number"] == "77/3"
    assert fields["khata_number"] == "19"
    assert fields["area"] == "4.60 Hectares"
    assert fields["village"] == "Deendayalpur"
    assert fields["tehsil"] == "Phulpur"
    assert fields["district"] == "Prayagraj"
    assert fields["mutation_number"] == "45"
    assert fields["registration_date"] == "02/11/2020"


def test_label_and_value_on_separate_lines():
    """Wrapped output where the value lands on the next line."""
    text = """
Owner Name:
RAM LAKHAN YADAV
Khasra No:
123/16
"""
    fields = extract_fields(text).fields
    assert fields["owner_name"] == "RAM LAKHAN YADAV"
    assert fields["survey_number"] == "123/16"


def test_missing_fields_return_none():
    fields = extract_fields("Owner Name: XYZ\nVillage: Rampur").fields
    assert fields["owner_name"] == "XYZ"
    assert fields["village"] == "Rampur"
    assert fields["survey_number"] is None
    assert fields["district"] is None


def test_na_placeholder_treated_as_missing():
    text = "Owner Name: RAM\nDistrict: N/A"
    fields = extract_fields(text).fields
    assert fields["district"] is None


def test_single_digit_values_are_kept():
    """Khata/mutation numbers can legitimately be one digit."""
    text = "Owner Name: SITA DEVI\nKhata No: 7\nMutation No: 3"
    fields = extract_fields(text).fields
    assert fields["khata_number"] == "7"
    assert fields["mutation_number"] == "3"


def test_devanagari_hindi_labels():
    """Hindi-language records OCR'd with the hin pack extract the same fields."""
    text = """
उत्तर प्रदेश भू-अभिलेख - खातौनी उद्धरण
भूमिदार: रमेश सिंह
खसरा संख्या: 77/3
खाता संख्या: 19
रकबा: 4.60 हेक्टेयर
ग्राम: दीनदयालपुर
तहसील: फूलपुर
जिला: प्रयागराज
वर्गीकरण: चाही
इंतकाल संख्या: 45
पंजी दिनांक: 02/11/2020
"""
    fields = extract_fields(text).fields
    assert fields["owner_name"] == "रमेश सिंह"
    assert fields["survey_number"] == "77/3"
    assert fields["khata_number"] == "19"
    assert fields["area"] == "4.60 हेक्टेयर"
    assert fields["village"] == "दीनदयालपुर"
    assert fields["tehsil"] == "फूलपुर"
    assert fields["district"] == "प्रयागराज"
    assert fields["land_classification"] == "चाही"
    assert fields["mutation_number"] == "45"
    assert fields["registration_date"] == "02/11/2020"


def test_devanagari_gap_layout_without_colon():
    text = "भूमिदार रमेश सिंह\nखसरा संख्या 77/3"
    fields = extract_fields(text).fields
    assert fields["owner_name"] == "रमेश सिंह"
    assert fields["survey_number"] == "77/3"


def test_up_khatauni_official_template():
    """The UP Bhulekh download format: header block pairs + a pipe table
    with labels in the header row and values in the row beneath."""
    text = """
भूमि अभिलेख की प्रतिलिपि (खातौनी)
जनपद: प्रयागराज | तहसील: सदर | ग्राम: रामपुर
खातौनी संख्या: 142 | फसली वर्ष: 1430-1433
------------------------------------------------
खाता सं. | खसरा सं. | खातेदार का नाम एवं पिता का नाम | भूमि का वर्ग | क्षेत्रफल (एकड़) | दाखिल खारिज
42 | 123/16 | रामलाखन पुत्र हरिओम | चाही | 2.45 | 88
------------------------------------------------
पंजीकरण दिनांक: 15/03/2021
"""
    fields = extract_fields(text).fields
    # header block pairs
    assert fields["district"] == "प्रयागराज"   # जनपद = district in UP records
    assert fields["tehsil"] == "सदर"
    assert fields["village"] == "रामपुर"
    assert fields["khata_number"] == "142"      # खातौनी संख्या (separator match)
    # table columns (positional pairing)
    assert fields["survey_number"] == "123/16"
    assert fields["owner_name"] == "रामलाखन पुत्र हरिओम"
    assert fields["land_classification"] == "चाही"
    assert fields["area"] == "2.45"
    assert fields["mutation_number"] == "88"
    # footer pair
    assert fields["registration_date"] == "15/03/2021"


def test_up_khatauni_table_without_header_block():
    """Table pairing alone (no 'Label: value' header block at all)."""
    text = """
खाता सं. | खसरा सं. | खातेदार का नाम | क्षेत्रफल | दाखिल खारिज
7 | 55/2 | सीता देवी | 1-20 | 12
"""
    fields = extract_fields(text).fields
    assert fields["khata_number"] == "7"
    assert fields["survey_number"] == "55/2"
    assert fields["owner_name"] == "सीता देवी"
    assert fields["area"] == "1-20"
    assert fields["mutation_number"] == "12"


def test_table_header_row_alone_does_not_pollute():
    """A header row with no data row must not leak column titles as values."""
    text = "खाता सं. | खसरा सं. | क्षेत्रफल (एकड़)\n(no data follows)"
    fields = extract_fields(text).fields
    assert fields["khata_number"] is None
    assert fields["survey_number"] is None
    assert fields["area"] is None


def test_ocr_noise_in_labels():
    """'N0.' (zero for O) and doubled spaces survive real OCR runs."""
    text = """
Khasra N0: 210/5
Owner  Name:  GYAN PRAKASH
"""
    fields = extract_fields(text).fields
    assert fields["owner_name"] == "GYAN PRAKASH"
    assert fields["survey_number"] == "210/5"  # 'N0:' noise stripped


def test_two_column_table_layout():
    """Label and value separated by wide whitespace (tabular PDF export)."""
    text = """
Name of Owner          RAM LAKHAN YADAV
Survey No              123/16
Area                   2.45 Acres
Village                Rampur
District               Prayagraj
"""
    fields = extract_fields(text).fields
    assert fields["owner_name"] == "RAM LAKHAN YADAV"
    assert fields["survey_number"] == "123/16"
    assert fields["area"] == "2.45 Acres"
    assert fields["village"] == "Rampur"
    assert fields["district"] == "Prayagraj"


def test_upbhulekh_english_portal_template():
    """The English upbhulekh.gov.in khatauni download (numbered columns,
    values in the rows beneath). Mirrors the OCR layout of a real download:
    the entry row is prefixed by the khasra column and the name is the first
    segment before the father's name."""
    text = """
Bhulekh - Khatauni
Revenue Council, Uttar Pradesh
Download PDF Quote Khatauni (unattested copy)
District: Prayagraj  Tehsil: Phulpur  Village: Jhunsi
Village code: 231405  Cropped years: 1428-1433 (July 01, 2020 to June 30, 2026)  Account number: 00115
Details of commencement of
account holding
(1)  (2) Name/name of father-husband-  (3) Name of court/  (4) Year | (5)Gata(Unique | (6) Totalarea|
guardian-manager/caste code/base No.0 | computerized suit number  Code)  of Gata(HO)
(5) details
78/2  1) Amit Kumar Srivastava / Anand  Court of Tehsildar  1426f  78/2  0.3120}  1) 1/1  1) 0.3120  7.80
Srivastava / Ni. Gram  Phulpur / Case No.  (2314050007800201)
2019/314
Total gate: One  Total area: (ha) 0.3120  Total land revenue: Rs 7.80
Court of Tehsildar Phulpur, Order dt 12/02/2019 Case 2019/314 (Inheritance)
"""
    fields = extract_fields(text).fields
    assert fields["district"] == "Prayagraj"          # header pairs
    assert fields["tehsil"] == "Phulpur"
    assert fields["village"] == "Jhunsi"
    assert fields["khata_number"] == "00115"          # "Account number:"
    assert fields["owner_name"] == "Amit Kumar Srivastava"  # entry row, first segment
    assert fields["survey_number"] == "78/2"          # repeated short d/d token
    assert fields["area"] == "0.3120 ha"              # Total area line + unit
    assert fields["mutation_number"] == "2019/314"    # revenue suit number
    assert fields["registration_date"] == "12/02/2019"  # Order dt line


def test_upbhulekh_parser_needs_both_template_markers():
    """A generic record mentioning an account number must not take the
    template path (it also needs the Bhulekh/Khatauni banner)."""
    text = """
RECORD OF RIGHTS
Owner Name: RAM LAKHAN YADAV
Account number: 42
"""
    fields = extract_fields(text).fields
    assert fields["owner_name"] == "RAM LAKHAN YADAV"
    assert fields["khata_number"] == "42"


def test_area_unit_parenthetical_is_part_of_value():
    """"Total area: (ha) 0.3120" — the unit paren is not annotation here."""
    text = "Total area: (ha) 0.3120"
    assert extract_fields(text).fields["area"] == "0.3120"


def test_upbhulekh_hindi_portal_template():
    """The Hindi upbhulekh.gov.in khatauni (numbered Devanagari columns).
    Mirrors the OCR layout of a real download: entry rows prefixed by the
    khasra column, totals spelled out in Devanagari words, area decimal on
    its own line, order date a line below its hint."""
    text = """
भूलेख - खतौनी
राजस्व परिषद, उत्तर प्रदेश
उद्धरण खतौनी (अप्रमाणित प्रति)
जनपद : मेरठ  तहसील : मवाना  ग्राम : फतेहपुर
ग्राम कोड : 112340  फसली वर्ष : 1428-1433 (01 जुलाई, 2020 से 30 जून, 2026)  खाता संख्या : 00319
खातेदार का विवरण  खातेदारी प्रारम्भ होने का विवरण  भूमि का विवरण  खातेदार का अंश
(1) खसरा/ | (2) नाम/पिता-पति-संरक्षक-प्रबंधक का नाम / जाति कोड  (3) न्यायालय का नाम /  (4) वर्ष  (5) गाटा (यूनिक कोड)
गाटा संख्या | / आधार नं० (अन्तिम चार अंक) अथवा पैन नं० (6-9 स्थान | कम्प्यूटरीकृत वाद संख्या अथवा
के अंक) / पता / जन्मतिथि (अवयस्क हेतु)  आदेश संख्या / आदेश का दिनांक / जोत का आधार
210/2 | 1) राजवीर सिंह / धर्मपाल सिंह / नि.ग्राम  बैनामा पंजीकरण संख्या  1426फ  210/2  0.4280|  1) 1/2  1) 0.2140  9.80
2) सुखबीर सिंह / धर्मपाल सिंह / नि.ग्राम  1092/2019  (1123400021000201)  2) 1/2  2) 0.2140
0.4280
कुल क्षेत्रफल : शून्य दशमलव चार दो आठ शून्य (हेक्टेयर)  कुल भू-राजस्व : 9.80 रुपये
न्यायालय नायब तहसीलदार मवाना, आदेश दिनांक  1) हरस्वरूप / रामनाथ / नि.ग्राम (पूर्ण अंश)  210/2  0.4280
18/09/2019 वाद सं० 2019/541
"""
    fields = extract_fields(text).fields
    assert fields["district"] == "मेरठ"            # जनपद pair
    assert fields["village"] == "फतेहपुर"
    assert fields["khata_number"] == "00319"        # खाता संख्या pair
    assert fields["owner_name"] == "राजवीर सिंह"    # entry row, first segment
    assert fields["survey_number"] == "210/2"       # most-repeated short d/d
    assert fields["area"] == "0.4280 ha"            # standalone decimal line
    assert fields["mutation_number"] == "2019/541"  # वाद सं०
    assert fields["registration_date"] == "18/09/2019"  # date after आदेश दिनांक
