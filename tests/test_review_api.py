FIELDS_PAYLOAD = {
    "owner_name": {"value": "Ramesh Kumar", "confidence": 88.0, "source": "ocr", "format_ok": True, "issue": None},
    "survey_number": {"value": "12", "confidence": 91.0, "source": "ocr", "format_ok": True, "issue": None},
    "village": {"value": "Rampur", "confidence": 90.0, "source": "ocr", "format_ok": True, "issue": None},
}

def test_operator_forbidden(api, db_session, auth, seed_record):
    rec = seed_record(fields=FIELDS_PAYLOAD)
    _, h = auth("operator")
    r = api.patch(f"/api/records/{rec.id}/review", headers=h,
                  json={"decision": "approve", "fields": {}})
    assert r.status_code == 403

def test_review_correction_rescores_and_audits(api, db_session, auth, seed_record):
    rec = seed_record(fields=FIELDS_PAYLOAD, average_confidence=70.0,
                      validation_status="needs_review")
    user, h = auth("reviewer")
    r = api.patch(f"/api/records/{rec.id}/review", headers=h,
                  json={"decision": "correct",
                        "fields": {"village": "Rampur Kalan"},
                        "comment": "Fixed against register"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["validation_status"] == "human_verified"
    assert body["fields"]["village"]["value"] == "Rampur Kalan"
    assert body["fields"]["village"]["source"] == "human"
    assert body["reviewer_id"] == str(user.id) and body["reviewer"] == user.email
    assert body["reviewed_at"] is not None
    assert body["village"] == "Rampur Kalan"           # denormalized column updated
    audit = api.get(f"/api/records/{rec.id}/audit", headers=h).json()
    review_ev = [a for a in audit if a["event"] == "review"][-1]
    assert review_ev["actor_email"] == user.email
    assert review_ev["details"]["changes"] == [{"field": "village", "before": "Rampur",
                                                "after": "Rampur Kalan"}]
    assert review_ev["details"]["decision"] == "correct"
    assert review_ev["details"]["comment"] == "Fixed against register"
    assert review_ev["details"]["status_after"] == "human_verified"
    assert review_ev["details"]["average_confidence_after"] == round(body["average_confidence"], 1)

def test_reject_routes_back_to_review(api, db_session, auth, seed_record):
    rec = seed_record(fields=FIELDS_PAYLOAD, validation_status="needs_review")
    _, h = auth("reviewer")
    r = api.patch(f"/api/records/{rec.id}/review", headers=h,
                  json={"decision": "reject", "fields": {}})
    assert r.json()["validation_status"] == "needs_review"

def test_unknown_field_rejected(api, db_session, auth, seed_record):
    rec = seed_record(fields=FIELDS_PAYLOAD)
    _, h = auth("admin")
    r = api.patch(f"/api/records/{rec.id}/review", headers=h,
                  json={"decision": "approve", "fields": {"bogus": "x"}})
    assert r.status_code == 400 and "bogus" in r.json()["detail"]
    assert "owner_name" in r.json()["detail"]           # valid fields listed

def test_record_without_fields_rejected(api, db_session, auth, seed_record):
    rec = seed_record(fields=None)
    _, h = auth("reviewer")
    r = api.patch(f"/api/records/{rec.id}/review", headers=h,
                  json={"decision": "approve", "fields": {}})
    assert r.status_code == 400
