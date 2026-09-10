import pytest


def _sample_tree(tmp_path, monkeypatch):
    """samples/generated/ with one sample, plus a sibling escape target."""
    from app.api.routes import samples as samples_route
    gen = tmp_path / "samples" / "generated"
    gen.mkdir(parents=True)
    (gen / "01_clean.png").write_bytes(b"x")
    (tmp_path / "samples" / "generated_notes.txt").write_bytes(b"secret")
    monkeypatch.setattr(samples_route, "SAMPLES_DIR", gen)
    return samples_route


def test_guard_rejects_path_escape(tmp_path, monkeypatch):
    sr = _sample_tree(tmp_path, monkeypatch)
    # '..\\generated_notes.txt' is the differential case: the old string-prefix
    # guard SERVED it (prefix '...\\generated' matches '...\\generated_notes.txt').
    for bad in ("..\\generated_notes.txt", "../generated_notes.txt",
                "..\\x.png", "../x.png"):
        with pytest.raises(sr.HTTPException) as ei:
            sr._safe_sample_path(bad)
        assert ei.value.status_code == 404


def test_guard_allows_only_real_samples(tmp_path, monkeypatch):
    sr = _sample_tree(tmp_path, monkeypatch)
    assert sr._safe_sample_path("01_clean.png") == (sr.SAMPLES_DIR / "01_clean.png").resolve()
    with pytest.raises(sr.HTTPException) as ei:
        sr._safe_sample_path("generated_notes.txt")   # inside dir but absent -> 404
    assert ei.value.status_code == 404


def test_samples_require_auth(api):
    assert api.get("/api/samples").status_code == 401


def test_samples_listing_and_traversal_guard(api, db_session, auth, monkeypatch):
    # Point SAMPLES_DIR at a real tmp dir with one file.
    import pathlib
    import tempfile

    from app.api.routes import samples as samples_route
    with tempfile.TemporaryDirectory() as td:
        real = pathlib.Path(td)
        (real / "01_clean.png").write_bytes(b"x")
        monkeypatch.setattr(samples_route, "SAMPLES_DIR", real)
        _, h = auth("operator")
        body = api.get("/api/samples", headers=h).json()
        assert body == [{"name": "01_clean.png", "size_kb": 0}]
        ok = api.get("/api/samples/01_clean.png", headers=h)
        assert ok.status_code == 200
        traversal = api.get("/api/samples/..%2F..%2Fsecret.txt", headers=h)
        assert traversal.status_code == 404
