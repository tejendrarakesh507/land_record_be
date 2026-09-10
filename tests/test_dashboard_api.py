def test_dashboard_requires_auth(api):
    assert api.get("/api/dashboard").status_code == 401

def test_dashboard_shape_and_math(api, db_session, auth, seed_record, user_factory):
    reviewer = user_factory(role="reviewer", email="rev@t.co")
    seed_record(fields={}, owner_name="A", validation_status="validated",
                average_confidence=95.0, pipeline_ms=100)
    seed_record(fields={}, owner_name="B", validation_status="human_verified",
                average_confidence=85.0, pipeline_ms=200, reviewer="rev@t.co",
                reviewer_id=reviewer.id)
    seed_record(fields={}, owner_name="C", validation_status="needs_review",
                average_confidence=55.0)
    _, h = auth("operator")
    body = api.get("/api/dashboard", headers=h).json()
    assert body["totals"]["documents"] == 3
    assert body["totals"]["validated"] == 1 and body["totals"]["human_verified"] == 1
    assert body["average_confidence"] == 78.3          # (95+85+55)/3
    assert body["duplicates"] == 0
    assert body["avg_pipeline_ms"] == 150
    assert body["reviewer_workload"] == [{"reviewer": "rev@t.co", "reviews": 1}]
    assert len(body["trend"]) == 30
    assert sum(p["uploads"] for p in body["trend"]) == 3
    assert sum(b["count"] for b in body["confidence_histogram"]) == 3
    assert body["confidence_histogram"][5]["count"] == 1   # 55 -> bucket "50-59"
    assert len(body["recent_records"]) == 3
    assert body["audit_events"] >= 0

def test_dashboard_empty(api, db_session, auth):
    _, h = auth("operator")
    body = api.get("/api/dashboard", headers=h).json()
    assert body["totals"]["documents"] == 0
    assert body["average_confidence"] is None and body["avg_pipeline_ms"] is None
    assert body["confidence_histogram"][0]["count"] == 0
