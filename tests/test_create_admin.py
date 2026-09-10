def test_create_admin_idempotent(db_engine, monkeypatch, capsys):
    monkeypatch.setenv("ADMIN_EMAIL", "boss@t.co")
    monkeypatch.setenv("ADMIN_PASSWORD", "supersecret10")
    from sqlalchemy.orm import sessionmaker
    import scripts.create_admin as ca
    monkeypatch.setattr(ca, "SessionLocal", sessionmaker(bind=db_engine, expire_on_commit=False))
    assert ca.main() == 0
    assert "Admin ready" in capsys.readouterr().out
    assert ca.main() == 1                      # second run refuses


def test_create_admin_rejects_short_password(db_engine, monkeypatch, capsys):
    monkeypatch.setenv("ADMIN_EMAIL", "short@t.co")
    monkeypatch.setenv("ADMIN_PASSWORD", "short")
    from sqlalchemy.orm import sessionmaker
    import scripts.create_admin as ca
    monkeypatch.setattr(ca, "SessionLocal", sessionmaker(bind=db_engine, expire_on_commit=False))
    assert ca.main() == 1
    assert "at least 10" in capsys.readouterr().out
