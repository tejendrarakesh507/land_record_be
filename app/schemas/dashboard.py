from datetime import datetime
from typing import Any
from pydantic import BaseModel

class RecentRecord(BaseModel):
    id: str; file_name: str; validation_status: str | None
    average_confidence: float | None; created_at: datetime | None

class TrendPoint(BaseModel):
    date: str; uploads: int; avg_confidence: float | None

class HistogramBucket(BaseModel):
    bucket: str; count: int

class ReviewerWorkload(BaseModel):
    reviewer: str; reviews: int

class DashboardOut(BaseModel):
    totals: dict[str, int]
    average_confidence: float | None
    confidence_breakdown: dict[str, float]
    by_language: dict[str, int]
    audit_events: int
    recent_records: list[RecentRecord]
    trend: list[TrendPoint]
    confidence_histogram: list[HistogramBucket]
    reviewer_workload: list[ReviewerWorkload]
    duplicates: int
    avg_pipeline_ms: int | None
