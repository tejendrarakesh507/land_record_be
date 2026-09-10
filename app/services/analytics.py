from datetime import datetime, timedelta, timezone
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.models import AuditLog, Record

STATUSES = ["validated", "needs_review", "human_verified", "failed_ocr", "processing"]

def dashboard_data(db: Session) -> dict:
    records = db.query(Record).order_by(Record.created_at.desc()).all()
    totals = {"documents": len(records)}
    totals.update({s: 0 for s in STATUSES})
    scored = [r for r in records if r.average_confidence is not None]
    avg_conf = sum(r.average_confidence for r in scored) / len(scored) if scored else None

    by_language: dict[str, int] = {}
    breakdown = {"ocr_confidence": 0.0, "completeness": 0.0, "validity": 0.0}
    reports = 0
    for r in records:
        totals[r.validation_status] = totals.get(r.validation_status, 0) + 1
        if r.ocr_language:
            by_language[r.ocr_language] = by_language.get(r.ocr_language, 0) + 1
        if r.validation_report:
            comps = (r.validation_report or {}).get("components", {})
            if comps:
                for k in breakdown:
                    breakdown[k] += comps.get(k, 0.0)
                reports += 1
    if reports:
        breakdown = {k: round(v / reports, 1) for k, v in breakdown.items()}

    # 30-day trend, zero-filled
    today = datetime.now(timezone.utc).date()
    days = [(today - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    per_day = {d: [0, 0.0, 0] for d in days}  # uploads, conf_sum, conf_n
    for r in records:
        if r.created_at is None:
            continue
        key = r.created_at.date().isoformat()
        if key in per_day:
            per_day[key][0] += 1
            if r.average_confidence is not None:
                per_day[key][1] += r.average_confidence
                per_day[key][2] += 1
    trend = [{"date": d, "uploads": v[0],
              "avg_confidence": round(v[1] / v[2], 1) if v[2] else None}
             for d, v in per_day.items()]

    hist = {f"{i * 10}-{i * 10 + 9 if i < 9 else 100}": 0 for i in range(10)}
    for r in scored:
        idx = min(int(r.average_confidence // 10), 9)
        hist[f"{idx * 10}-{idx * 10 + 9 if idx < 9 else 100}"] += 1

    workload: dict[str, int] = {}
    for r in records:
        if r.validation_status == "human_verified" and r.reviewer:
            workload[r.reviewer] = workload.get(r.reviewer, 0) + 1

    ms = [r.pipeline_ms for r in records if r.pipeline_ms is not None]

    return {
        "totals": totals,
        "average_confidence": round(avg_conf, 1) if avg_conf is not None else None,
        "confidence_breakdown": breakdown,
        "by_language": by_language,
        "audit_events": db.query(func.count(AuditLog.id)).scalar() or 0,
        "recent_records": [{"id": str(r.id), "file_name": r.file_name,
                            "validation_status": r.validation_status,
                            "average_confidence": (round(r.average_confidence, 1)
                                                   if r.average_confidence is not None else None),
                            "created_at": r.created_at} for r in records[:5]],
        "trend": trend,
        "confidence_histogram": [{"bucket": b, "count": c} for b, c in hist.items()],
        "reviewer_workload": [{"reviewer": k, "reviews": v}
                              for k, v in sorted(workload.items(), key=lambda kv: -kv[1])],
        "duplicates": sum(1 for r in records if r.duplicate_of_id is not None),
        "avg_pipeline_ms": round(sum(ms) / len(ms)) if ms else None,
    }
