import io
from uuid import UUID
from PIL import Image
from tests.test_upload_api import fake_ocr_result, mock_ocr  # noqa: F401 — fixture reuse

def png_bytes():
    buf = io.BytesIO(); Image.new("RGB", (12, 12), "white").save(buf, "PNG"); return buf.getvalue()

def test_bulk_uploads_and_processes(api, db_session, auth, shared_pipeline_session, monkeypatch):
    from app.models import AuditLog, Record
    from app.services import pipeline
    monkeypatch.setattr(pipeline.ocr, "ocr_bytes", lambda data, ext: fake_ocr_result())
    _, h = auth("operator")
    r = api.post("/api/records/bulk", headers=h, files=[
        ("files", ("a.png", png_bytes(), "image/png")),
        ("files", ("b.png", png_bytes(), "image/png")),
        ("files", ("bad.pdf", b"MZ spoofed", "application/pdf")),   # gate failure
    ])
    assert r.status_code == 202
    items = r.json()["items"]
    assert len(items) == 3
    assert [i["file_name"] for i in items] == ["a.png", "b.png", "bad.pdf"]  # input order

    # TestClient runs BackgroundTasks synchronously before the response returns,
    # so the rows are already final here (the JSON snapshot itself is pre-processing).
    rows = [db_session.get(Record, UUID(i["id"])) for i in items]
    statuses = [row.validation_status for row in rows]
    assert statuses.count("failed_ocr") == 1
    assert statuses.count("processing") == 0   # background tasks already ran (sync in tests)
    for row in rows:
        if row.validation_status != "failed_ocr":
            assert row.ocr_engine == "tesseract-demo"

    # the gate-failure file is never dropped and always audited
    failed = next(row for row in rows if row.validation_status == "failed_ocr")
    assert failed.file_type == "unknown" and failed.stored_path.endswith(".bin")
    events = sorted(a.event for a in db_session.query(AuditLog)
                    .filter(AuditLog.record_id == failed.id).all())
    assert events == ["ocr_failed", "upload"]

def test_bulk_requires_auth(api):
    assert api.post("/api/records/bulk", files=[("files", ("a.png", png_bytes(), "image/png"))
                                                ]).status_code == 401

def test_bulk_rejects_more_than_20_files(api, auth):
    _, h = auth("operator")
    r = api.post("/api/records/bulk", headers=h,
                 files=[("files", (f"f{i}.png", png_bytes(), "image/png")) for i in range(21)])
    assert r.status_code == 413
    assert "20 files" in r.json()["detail"]

def test_bulk_isolates_background_ocr_failure(api, db_session, auth, shared_pipeline_session,
                                              monkeypatch):
    # Starlette's BackgroundTasks runner aborts the remaining tasks on the first
    # exception, so one unreadable file must not take the rest of the batch with
    # it (spec §8: no silent "processing" zombies).
    from app.models import Record
    from app.services import pipeline

    calls = {"n": 0}
    def flaky(data, ext):
        calls["n"] += 1
        if calls["n"] == 2:   # file 2 of 3: magic-byte-valid PNG, but unreadable
            raise pipeline.ocr.OcrUnreadableError("scan too noisy")
        return fake_ocr_result()
    monkeypatch.setattr(pipeline.ocr, "ocr_bytes", flaky)

    _, h = auth("operator")
    r = api.post("/api/records/bulk", headers=h, files=[
        ("files", ("a.png", png_bytes(), "image/png")),
        ("files", ("bad.png", png_bytes(), "image/png")),
        ("files", ("c.png", png_bytes(), "image/png")),
    ])
    assert r.status_code == 202
    rows = [db_session.get(Record, UUID(i["id"])) for i in r.json()["items"]]
    statuses = [row.validation_status for row in rows]
    assert statuses.count("processing") == 0        # file 3 must not be orphaned
    assert statuses[1] == "failed_ocr"
    assert rows[0].ocr_engine == "tesseract-demo"
    assert rows[2].ocr_engine == "tesseract-demo"
    assert rows[1].ocr_engine is None

def test_pipeline_never_leaves_zombie_when_extractor_raises(api, db_session, auth,
                                                            shared_pipeline_session,
                                                            mock_ocr, monkeypatch):
    # spec §8: background failures are never silent — a non-OCR crash must still
    # terminal-state the record instead of leaving it in "processing" forever.
    from fastapi.testclient import TestClient
    from app.main import app as fastapi_app
    from app.models import AuditLog
    from app.services import pipeline
    from app.services.queries import filter_records

    mock_ocr()
    def boom(text):
        raise RuntimeError("extractor blew up")
    monkeypatch.setattr(pipeline.extractor, "extract_fields", boom)

    _, h = auth("operator")
    raw = TestClient(fastapi_app, raise_server_exceptions=False)
    r = raw.post("/api/records/upload", headers=h,
                 files={"file": ("doc.png", png_bytes(), "image/png")})
    # the catch-all in run_pipeline terminals the record and returns (no re-raise),
    # so the sync route surfaces the failure in-band instead of a 500.
    assert r.status_code == 201
    assert r.json()["validation_status"] == "failed_ocr"

    failed = filter_records(db_session, status="failed_ocr").all()
    assert len(failed) == 1
    audit = (db_session.query(AuditLog)
             .filter(AuditLog.record_id == failed[0].id,
                     AuditLog.event == "ocr_failed").one())
    assert "pipeline error" in audit.details["reason"]
    assert "RuntimeError" in audit.details["reason"]
