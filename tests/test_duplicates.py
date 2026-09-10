from app.services import duplicates

def test_normalize_key():
    assert duplicates.normalize_key(" 123 ", " Rampur  Kalan ", "SADAR") == ("123", "rampur kalan", "sadar")
    assert duplicates.normalize_key("", "Rampur", "Sadar") is None
    assert duplicates.normalize_key("1", None, "Sadar") is None

def test_first_record_is_not_duplicate(db_session, user_factory, seed_record):
    rec = seed_record()
    assert duplicates.find_duplicate(db_session, rec) is None

def test_second_same_key_flags_earliest_original(db_session, user_factory, seed_record):
    first = seed_record(survey_number="123", village="Rampur", tehsil="Sadar")
    second = seed_record(survey_number=" 123 ", village="rampur", tehsil="SADAR")
    dup = duplicates.find_duplicate(db_session, second)
    assert dup is not None and dup.id == first.id
    duplicates.flag_duplicate(db_session, second, first)
    db_session.commit()
    assert second.duplicate_of_id == first.id
    from app.models import AuditLog
    ev = db_session.query(AuditLog).filter(AuditLog.event == "duplicate_flagged").one()
    assert ev.details["duplicate_id"] == str(second.id)

def test_failed_records_ignored(db_session, seed_record):
    first = seed_record(survey_number="9", village="V", tehsil="T", status="failed_ocr")
    second = seed_record(survey_number="9", village="V", tehsil="T")
    assert duplicates.find_duplicate(db_session, second) is None

def test_ragged_whitespace_still_matches(db_session, seed_record):
    first = seed_record(survey_number="123", village=" Rampur  Kalan ", tehsil="Sadar")
    second = seed_record(survey_number="123", village="rampur kalan", tehsil="Sadar")
    assert duplicates.find_duplicate(db_session, second) is not None
    assert duplicates.find_duplicate(db_session, second).id == first.id

def test_like_wildcards_not_interpreted(db_session, seed_record):
    seed_record(survey_number="1_2", village="V", tehsil="T")
    needle = seed_record(survey_number="1x2", village="V", tehsil="T")
    assert duplicates.find_duplicate(db_session, needle) is None
