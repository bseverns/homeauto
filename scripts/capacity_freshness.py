"""Reassess schedule capacity evidence without changing producer artifacts."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def reassess_capacity(freshness, results, capacity_sources, now):
    freshness = dict(freshness)
    results = [dict(item) for item in results]
    if not isinstance(capacity_sources, list) or len(capacity_sources) != 2:
        capacity_sources = []
        freshness["status"] = "unknown"
        freshness["warnings"] = [*freshness.get("warnings", []), "capacity sources are unavailable"]
    window_ends = [(source.get("window") or {}).get("end") if isinstance(source, dict) else None for source in capacity_sources]
    if not window_ends or any(end is None for end in window_ends):
        valid_until = None
        freshness["status"] = "unknown"
        freshness["warnings"] = [
            *freshness.get("warnings", []), "capacity evidence window end is unknown"
        ]
        for item in results:
            if item.get("source_freshness") == "fresh":
                item["source_freshness"] = "unknown"
    else:
        try:
            parsed_ends = []
            for source, end in zip(capacity_sources, window_ends):
                declared_timezone = ZoneInfo(source["timezone"])
                parsed = datetime.fromisoformat(end.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=declared_timezone)
                parsed_ends.append(parsed)
            valid_until = min(parsed_ends)
        except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError):
            valid_until = None
            freshness["status"] = "unknown"
            freshness["warnings"] = [
                *freshness.get("warnings", []),
                "capacity evidence window end or timezone is invalid",
            ]
            for item in results:
                if item.get("source_freshness") == "fresh":
                    item["source_freshness"] = "unknown"
    checked = now or datetime.now(timezone.utc)
    if valid_until is not None and checked > valid_until:
        freshness["status"] = "stale"
        freshness["warnings"] = [*freshness.get("warnings", []), f"capacity evidence window ended at {valid_until.isoformat()}"]
    for source in capacity_sources:
        try:
            zone = ZoneInfo(source["timezone"])
            start = datetime.fromisoformat(source["window"]["start"].replace("Z", "+00:00"))
            generated = datetime.fromisoformat(source["generated_at"].replace("Z", "+00:00"))
            start = start if start.tzinfo else start.replace(tzinfo=zone)
            generated = generated if generated.tzinfo else generated.replace(tzinfo=zone)
            if checked < start or checked < generated:
                status, warning = "unknown", "capacity evidence is not yet current"
            elif (checked - generated).total_seconds() > 36 * 60 * 60:
                status, warning = "stale", "capacity evidence is more than 36 hours old"
            elif source["status"] != "fresh":
                status, warning = source["status"], "capacity source was not fresh"
            else:
                continue
        except (KeyError, TypeError, ValueError, AttributeError, ZoneInfoNotFoundError):
            status, warning = "unknown", "capacity evidence start, timestamp, or timezone is invalid"
        if freshness["status"] == "fresh" or status in {"stale", "historical"}:
            freshness["status"] = status
        freshness["warnings"] = [*freshness.get("warnings", []), warning]
    for item in results:
        if freshness["status"] != "fresh" or item.get("source_freshness") != "fresh":
            if item.get("source_freshness") == "fresh":
                item["source_freshness"] = freshness["status"]
            if item.get("fit_status") == "fits":
                item["fit_status"] = "capacity_unknown"
    return freshness, results
