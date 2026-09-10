PNG = bytes.fromhex("89504e470d0a1a0a0000000d494844520000000100000001080600000"
                    "01f15c4890000000d49444154789c626001000000ffff030000060005"
                    "57bfabd40000000049454e44ae426082")

def test_list_requires_auth(api):
    assert api.get("/api/records").status_code == 401

def test_list_and_detail(api, db_session, auth, seed_record):
    _, h = auth("operator")
    rec = seed_record()
    r = api.get("/api/records", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1 and body["items"][0]["file_name"] == "doc.pdf"
    assert "raw_text" not in body["items"][0]  # list stays lean
    r2 = api.get(f"/api/records/{rec.id}", headers=h)
    assert r2.status_code == 200
    assert api.get(f"/api/records/{rec.id}/audit", headers=h).status_code == 200
    assert api.get("/api/records/" + "0" * 8 + "-0000-0000-0000-000000000000",
                   headers=h).status_code == 404

def test_filters_and_pagination(api, db_session, auth, seed_record):
    _, h = auth("operator")
    a = seed_record(status="needs_review", owner_name="Alpha Singh")
    seed_record(status="validated", owner_name="Beta Verma", village="Nowhere")
    assert api.get("/api/records", headers=h,
                   params={"status": "validated"}).json()["total"] == 1
    assert api.get("/api/records", headers=h, params={"q": "beta"}).json()["total"] == 1
    # "Rampur" (record a) matches case-insensitively; record b's village "Nowhere" excludes it
    assert api.get("/api/records", headers=h, params={"q": "rampur"}).json()["total"] == 1
    page = api.get("/api/records", headers=h, params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 2 and len(page["items"]) == 1
    assert api.get("/api/records", headers=h, params={"limit": 0}).status_code == 422

def test_duplicates_only_filter(api, db_session, auth, seed_record):
    _, h = auth("operator")
    a = seed_record()
    seed_record(duplicate_of_id=a.id)
    body = api.get("/api/records", headers=h, params={"duplicates_only": True}).json()
    assert body["total"] == 1 and body["items"][0]["duplicate_of_id"] == str(a.id)

def test_filegates(api, db_session, auth):
    from app.services import filegates
    assert filegates.validate_upload("x.png", PNG) == ".png"
    import pytest
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        filegates.validate_upload("x.exe", PNG)
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        filegates.validate_upload("fake.pdf", PNG)   # PNG bytes, PDF name
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        filegates.validate_upload("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * (11 * 1024 * 1024))
    assert e.value.status_code == 413
