from statistics import mean, median

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.latency import LatencyRecord
from app.models.settings import StrategySettings
from app.services.clear_history import in_scoreboard
from app.timefmt import iso_utc

router = APIRouter(prefix="/api/latency", tags=["latency"])


def _percentile(values: list[int], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    index = (len(ordered) - 1) * (percentile / 100)
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = index - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


def _summary(values: list[int]) -> dict:
    if not values:
        return {
            "median_ms": None,
            "mean_ms": None,
            "p95_ms": None,
            "sample_count": 0,
        }
    return {
        "median_ms": float(median(values)),
        "mean_ms": float(mean(values)),
        "p95_ms": _percentile(values, 95),
        "sample_count": len(values),
    }


@router.get("/stats")
async def latency_stats(db: Session = Depends(get_db)):
    """Live fill latency only. Paper trades and skipped signals are excluded."""
    live_rows = [
        row
        for row in db.query(LatencyRecord).filter(LatencyRecord.is_live_fill == "yes").all()
        if in_scoreboard(row.source_trade_timestamp or row.created_at)
    ]
    full_fills = [
        row.detection_to_full_fill_ms
        for row in live_rows
        if row.detection_to_full_fill_ms is not None
    ]
    first_fills = [
        row.detection_to_first_fill_ms
        for row in live_rows
        if row.detection_to_first_fill_ms is not None
    ]
    price_diffs = [
        abs(row.actual_fill_price - row.source_price) * 100
        for row in live_rows
        if row.actual_fill_price is not None and row.source_price is not None
    ]

    settings = db.query(StrategySettings).filter_by(id="singleton").first()
    full_summary = _summary(full_fills)

    return {
        "status": "ok",
        "paper_mode": bool(settings.paper_mode) if settings else True,
        "live_trading_enabled": bool(settings.live_trading_enabled) if settings else False,
        "live_full_fill": full_summary,
        "live_first_fill": _summary(first_fills),
        "avg_source_to_fill_cents": (
            sum(price_diffs) / len(price_diffs) if price_diffs else None
        ),
        "message": (
            "No confirmed live fills. These metrics count only real-money "
            "exchange fills, from first detection to the confirmed fill."
            if full_summary["sample_count"] == 0
            else "Confirmed live fills only."
        ),
    }


@router.get("/events")
async def latency_events(db: Session = Depends(get_db)):
    rows = [
        row
        for row in db.query(LatencyRecord)
        .filter(LatencyRecord.is_live_fill == "yes")
        .order_by(LatencyRecord.created_at.desc())
        .all()
        if in_scoreboard(row.source_trade_timestamp or row.created_at)
    ][:100]
    return {
        "events": [
            {
                "id": row.id,
                "status": row.status,
                "reason_code": row.reason_code,
                "outcome": row.outcome,
                "source_price": row.source_price,
                "actual_fill_price": row.actual_fill_price,
                "detection_to_first_fill_ms": row.detection_to_first_fill_ms,
                "detection_to_full_fill_ms": row.detection_to_full_fill_ms,
                "first_detected_at": iso_utc(row.first_detected_at),
                "fully_filled_at": iso_utc(row.fully_filled_at),
            }
            for row in rows
        ],
        "status": "ok",
    }


@router.get("/events/{event_id}")
async def latency_event_detail(event_id: str, db: Session = Depends(get_db)):
    row = db.query(LatencyRecord).filter_by(id=event_id, is_live_fill="yes").first()
    if not row:
        return {"event": None, "status": "ok"}
    return {
        "event": {
            "id": row.id,
            "status": row.status,
            "reason_code": row.reason_code,
            "diagnostic_log": row.diagnostic_log,
            "detection_to_first_fill_ms": row.detection_to_first_fill_ms,
            "detection_to_full_fill_ms": row.detection_to_full_fill_ms,
        },
        "status": "ok",
    }
