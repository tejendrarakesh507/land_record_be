def _payload(owner="Ramesh Kumar"):
    return {n: {"value": v, "confidence": 90.0, "source": "ocr", "format_ok": True, "issue": None}
            for n, v in [("owner_name", owner), ("survey_number", "123"),
                         ("khata_number", "45"), ("area", "2.5 hectare"),
                         ("village", "Rampur"), ("tehsil", "Sadar"),
                         ("district", "Prayagraj")]}

def test_csv_export_respects_filters(api, db_session, auth, seed_record):
    seed_record(fields=_payload("Alpha"), owner_name="Alpha", validation_status="validated")
    seed_record(fields=_payload("Beta"), owner_name="Beta", validation_status="needs_review")
    _, h = auth("operator")
    r = api.get("/api/records/export", headers=h, params={"format": "csv", "status": "validated"})
    assert r.status_code == 200
    assert r.headers["content-disposition"].endswith('.csv"')
    body = r.content.decode("utf-8-sig")       # BOM stripped
    lines = body.strip().splitlines()
    assert lines[0].startswith("id,file_name,validation_status")
    assert len(lines) == 2 and "Alpha" in lines[1] and "Beta" not in lines[1]

def test_xlsx_export_opens(api, db_session, auth, seed_record):
    seed_record(fields=_payload(), owner_name="Ramesh Kumar")
    _, h = auth("operator")
    r = api.get("/api/records/export", headers=h, params={"format": "xlsx"})
    assert r.status_code == 200
    import io
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb.active
    assert [c.value for c in ws[1]][:4] == ["id", "file_name", "validation_status",
                                            "average_confidence"]
    assert ws.max_row == 2

def test_bad_format_400(api, auth):
    _, h = auth("operator")
    assert api.get("/api/records/export", headers=h,
                   params={"format": "pdf"}).status_code == 400

def test_formula_injection_neutralized(api, db_session, auth, seed_record):
    evil = '=HYPERLINK("http://evil","click")'
    seed_record(fields=_payload(evil), owner_name=evil)
    _, h = auth("operator")
    import csv as csv_mod
    r = api.get("/api/records/export", headers=h, params={"format": "csv"})
    assert r.status_code == 200
    body = r.content.decode("utf-8-sig")
    rows = list(csv_mod.reader(body.splitlines()))
    assert any(c.startswith("'=HYPERLINK") for row in rows for c in row)
    assert not any(c.startswith("=HYPERLINK") for row in rows for c in row)
    import io
    from openpyxl import load_workbook
    r = api.get("/api/records/export", headers=h, params={"format": "xlsx"})
    ws = load_workbook(io.BytesIO(r.content)).active
    v = ws.cell(row=2, column=5).value            # owner_name column
    assert isinstance(v, str) and v.startswith("'=HYPERLINK")
    assert not v.startswith("=HYPERLINK")
