"""
data_loader.py -- Cleans and audits ID8NXT's 30-day service-usage.json dataset.

Explicitly detects and handles rough edges:
  1. Inconsistent service casing (e.g. 'Payments-API' -> 'payments-api')
  2. Duplicate (date, service, region) entries (keeps first, records duplicate)
  3. Null p95_ms values (excluded from latency averages, never coerced to 0)
  4. Negative cost_usd entries (excluded from cost totals, flagged as billing credit/error)
  5. Missing calendar days per service (flagged transparently)
  6. Automatic trend anomaly detection (last 7 days vs prior 7 days)
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

DATA_PATH = Path(__file__).resolve().parent / "data" / "service-usage.json"


def load_and_clean(path: Path = DATA_PATH) -> dict[str, Any]:
    raw_rows = json.loads(path.read_text(encoding="utf-8"))
    issues: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()
    cleaned: list[dict[str, Any]] = []

    all_dates = sorted({str(r.get("date", "")).strip() for r in raw_rows if r.get("date")})

    for idx, row in enumerate(raw_rows):
        date = str(row.get("date", "")).strip()
        raw_service = str(row.get("service", "")).strip()
        service = raw_service.lower()
        region = str(row.get("region", "")).strip().lower()

        if raw_service != service:
            issues.append({
                "type": "case_normalization",
                "date": date,
                "service": service,
                "detail": f"Normalized service name '{raw_service}' -> '{service}' (row {idx}).",
                "action": "Normalized to lowercase",
            })

        key = (date, service, region)
        if key in seen_keys:
            issues.append({
                "type": "duplicate_row",
                "date": date,
                "service": service,
                "detail": f"Duplicate entry for ({date}, {service}, {region}) dropped (row {idx}).",
                "action": "Dropped duplicate (kept first)",
            })
            continue
        seen_keys.add(key)

        requests = int(row["requests"]) if row.get("requests") is not None else 0
        errors = int(row["errors"]) if row.get("errors") is not None else 0
        raw_p95 = row.get("p95_ms")
        p95_ms: float | None = float(raw_p95) if isinstance(raw_p95, (int, float)) else None
        if p95_ms is None:
            issues.append({
                "type": "null_latency",
                "date": date,
                "service": service,
                "detail": f"Missing p95_ms for {service} ({region}) on {date}.",
                "action": "Excluded from p95 average (not treated as 0)",
            })

        raw_cost = row.get("cost_usd")
        cost_usd: float | None = float(raw_cost) if isinstance(raw_cost, (int, float)) else None
        if cost_usd is not None and cost_usd < 0:
            issues.append({
                "type": "negative_cost",
                "date": date,
                "service": service,
                "detail": f"Negative cost_usd ({cost_usd:.2f}) for {service} ({region}) on {date}.",
                "action": "Excluded from spend total & flagged",
            })
            cost_usd = None

        error_rate_pct = (errors / requests * 100.0) if requests > 0 else 0.0
        cleaned.append({
            "date": date,
            "service": service,
            "region": region,
            "requests": requests,
            "errors": errors,
            "error_rate_pct": round(error_rate_pct, 3),
            "p95_ms": p95_ms,
            "cost_usd": round(cost_usd, 2) if cost_usd is not None else None,
        })

    # Detect missing dates per service
    by_service_dates: dict[str, set[str]] = defaultdict(set)
    for r in cleaned:
        by_service_dates[r["service"]].add(r["date"])
    date_set = set(all_dates)
    for svc, present in sorted(by_service_dates.items()):
        missing = sorted(date_set - present)
        if missing:
            issues.append({
                "type": "missing_date",
                "date": ", ".join(missing),
                "service": svc,
                "detail": f"{svc} is missing {len(missing)} day(s): {', '.join(missing)}.",
                "action": "Flagged in coverage report",
            })

    cleaned.sort(key=lambda r: (r["date"], r["service"], r["region"]))
    return {
        "rows": cleaned,
        "raw_count": len(raw_rows),
        "cleaned_count": len(cleaned),
        "services": sorted({r["service"] for r in cleaned}),
        "regions": sorted({r["region"] for r in cleaned}),
        "dates": all_dates,
        "issues": issues,
    }


def summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total_req = sum(r["requests"] for r in rows)
    total_err = sum(r["errors"] for r in rows)
    cost_vals = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    p95_vals = [r["p95_ms"] for r in rows if r["p95_ms"] is not None]
    return {
        "total_requests": total_req,
        "total_errors": total_err,
        "error_rate_pct": round((total_err / total_req * 100.0) if total_req > 0 else 0.0, 3),
        "total_cost_usd": round(sum(cost_vals), 2),
        "avg_p95_ms": round(sum(p95_vals) / len(p95_vals), 1) if p95_vals else None,
        "cost_per_million_req": round((sum(cost_vals) / total_req * 1_000_000) if total_req > 0 else 0.0, 2),
        "row_count": len(rows),
    }


def detect_alerts(rows: list[dict[str, Any]], all_dates: list[str]) -> list[dict[str, Any]]:
    """Compare last 7 days vs prior 7 days per service to surface worsening services."""
    if len(all_dates) < 14:
        return []
    recent_dates = set(all_dates[-7:])
    prior_dates = set(all_dates[-14:-7])

    by_svc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_svc[r["service"]].append(r)

    alerts: list[dict[str, Any]] = []
    for svc, srows in sorted(by_svc.items()):
        rec = summarize_rows([r for r in srows if r["date"] in recent_dates])
        pri = summarize_rows([r for r in srows if r["date"] in prior_dates])
        if pri["error_rate_pct"] > 0 and rec["error_rate_pct"] > pri["error_rate_pct"] * 1.25:
            delta_pct = (rec["error_rate_pct"] / pri["error_rate_pct"] - 1) * 100
            alerts.append({
                "severity": "high" if delta_pct >= 50 else "medium",
                "service": svc,
                "metric": "error_rate",
                "message": f"{svc} error rate jumped +{delta_pct:.0f}% (from {pri['error_rate_pct']:.2f}% to {rec['error_rate_pct']:.2f}%) in the last 7 days.",
            })
        if pri["avg_p95_ms"] and rec["avg_p95_ms"] and rec["avg_p95_ms"] > pri["avg_p95_ms"] * 1.2:
            delta_pct = (rec["avg_p95_ms"] / pri["avg_p95_ms"] - 1) * 100
            alerts.append({
                "severity": "high" if delta_pct >= 40 else "medium",
                "service": svc,
                "metric": "p95_ms",
                "message": f"{svc} p95 latency slowed +{delta_pct:.0f}% ({pri['avg_p95_ms']:.0f}ms → {rec['avg_p95_ms']:.0f}ms) in the last 7 days.",
            })
        if pri["total_cost_usd"] > 0 and rec["total_cost_usd"] > pri["total_cost_usd"] * 1.2:
            delta_pct = (rec["total_cost_usd"] / pri["total_cost_usd"] - 1) * 100
            alerts.append({
                "severity": "medium",
                "service": svc,
                "metric": "cost_usd",
                "message": f"{svc} 7-day spend rose +{delta_pct:.0f}% (${pri['total_cost_usd']:.0f} → ${rec['total_cost_usd']:.0f}).",
            })

    alerts.sort(key=lambda a: (0 if a["severity"] == "high" else 1, a["service"]))
    return alerts
