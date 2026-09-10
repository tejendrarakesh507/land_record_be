import uuid
from types import SimpleNamespace
import pytest

def fake_ocr_result(text="Owner Name: Ramesh Kumar\nSurvey No: 123\nKhata No: 45\n"
                         "Area: 2.5 hectare\nVillage: Rampur\nTehsil: Sadar\nDistrict: Prayagraj"):
    words = [(w.strip(" :"), 92.0) for line in text.splitlines() for w in [line.split(":", 1)[0]]]
    return SimpleNamespace(text=text, words=words, engine="tesseract-demo", language="eng",
                           language_requested="eng+hin", language_fallback=True,
                           preprocessing=["grayscale"], pages=1)

@pytest.fixture()
def mock_ocr(monkeypatch):
    from app.services import pipeline
    def _mock(text=None):
        monkeypatch.setattr(pipeline.ocr, "ocr_bytes",
                            lambda data, ext: fake_ocr_result(text) if text else fake_ocr_result())
    return _mock

def test_upload_full_pipeline(api, db_session, auth, shared_pipeline_session, mock_ocr):
    import io
    from PIL import Image
    buf = io.BytesIO(); Image.new("RGB", (10, 10), "white").save(buf, "PNG")
    mock_ocr()
    _, h = auth("operator")
    r = api.post("/api/records/upload", headers=h,
                 files={"file": ("doc.png", buf.getvalue(), "image/png")})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["validation_status"] in {"validated", "needs_review"}
    assert body["ocr_engine"] == "tesseract-demo"
    assert body["fields"]["owner_name"]["value"] == "Ramesh Kumar"
    assert body["owner_name"] == "Ramesh Kumar" and body["survey_number"] == "123"
    assert body["pipeline_ms"] >= 0
    audit = api.get(f"/api/records/{body['id']}/audit", headers=h).json()
    events = [a["event"] for a in audit]
    assert "upload" in events and "ocr_completed" in events

def test_upload_rejects_spoofed_file(api, db_session, auth):
    _, h = auth("operator")
    r = api.post("/api/records/upload", headers=h,
                 files={"file": ("evil.pdf", b"MZ\x90\x00 windows exe bytes", "application/pdf")})
    assert r.status_code == 400

def small_png(size=4):
    import io
    from PIL import Image
    buf = io.BytesIO(); Image.new("RGB", (size, size), "white").save(buf, "PNG")
    return buf.getvalue()

def test_upload_rejects_oversize_content_length_header(api, auth):
    # declared body size beyond MAX_UPLOAD_MB + 1 MB multipart slack -> 413
    # before the body is parsed, no matter how small the actual payload is.
    _, h = auth("operator")
    r = api.post("/api/records/upload",
                 headers={**h, "content-length": str((int(10) + 2) * 1024 * 1024)},
                 files={"file": ("doc.png", small_png(), "image/png")})
    assert r.status_code == 413, r.text

def test_upload_capped_read(api, auth, monkeypatch):
    # the read itself is bounded (never unbounded without Content-Length):
    # shrink the cap so a larger body trips the 413. The read happens before
    # the magic-byte gate, so raw filler bytes are enough to reach it.
    from app.api.routes import records as records_route
    monkeypatch.setattr(records_route, "_UPLOAD_BYTES", 1024)
    _, h = auth("operator")
    r = api.post("/api/records/upload", headers=h,
                 files={"file": ("doc.png", b"0" * 2048, "image/png")})
    assert r.status_code == 413, r.text

def test_upload_ocr_unreadable(api, db_session, auth, shared_pipeline_session, monkeypatch):
    from app.services import pipeline
    def boom(data, ext):
        raise pipeline.ocr.OcrUnreadableError("scan too noisy")
    monkeypatch.setattr(pipeline.ocr, "ocr_bytes", boom)
    import io
    from PIL import Image
    buf = io.BytesIO(); Image.new("RGB", (10, 10), "white").save(buf, "PNG")
    _, h = auth("operator")
    r = api.post("/api/records/upload", headers=h,
                 files={"file": ("scan.png", buf.getvalue(), "image/png")})
    assert r.status_code == 422
    # the failure is recorded, not dropped
    from app.services.queries import filter_records
    failed = filter_records(db_session, status="failed_ocr").all()
    assert len(failed) == 1

def test_upload_with_rate_limiter_enabled(api, db_session, auth, shared_pipeline_session, mock_ocr, monkeypatch):
    # Regression: slowapi's post-check header injection needs the endpoint to
    # declare `response: Response` (as login does). Without it every upload
    # 500s whenever RATE_LIMIT_ENABLED=true — the production default.
    from app.core.rate_limit import limiter
    monkeypatch.setattr(limiter, "enabled", True)
    limiter.reset()
    import io
    from PIL import Image
    buf = io.BytesIO(); Image.new("RGB", (10, 10), "white").save(buf, "PNG")
    mock_ocr()
    _, h = auth("operator")
    r = api.post("/api/records/upload", headers=h,
                 files={"file": ("doc.png", buf.getvalue(), "image/png")})
    limiter.reset()
    assert r.status_code == 201, r.text
    assert r.headers.get("x-ratelimit-limit") is not None   # headers_enabled=True
