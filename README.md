# ID8NXT Morning Operations Dashboard

A zero-dependency, one-command full-stack dashboard built from the 30-day `service-usage.json` telemetry across 8 services.

## Run with one command
```bash
python3 server.py
```
Then open **http://localhost:8080**.

## Run tests
```bash
python3 -m unittest test_data_loader.py -v
```

## What was cleaned in the raw data (`241 → 239` rows)
1. **Case inconsistency + hidden duplicate:** Normalized `'Payments-API'` → `'payments-api'` (row 151, `2026-10-19`), which exposed a duplicate `(2026-10-19, payments-api, ap-south-1)` row that was then dropped.
2. **Exact duplicate record:** Dropped duplicate `(2026-10-12, payments-api, ap-south-1)` (kept first occurrence).
3. **Null latency:** Excluded 2 `p95_ms: null` records (`media-resize` on `2026-10-05`, `auth-api` on `2026-10-15`) from latency averages instead of coercing them to `0`.
4. **Negative spend:** Flagged and excluded `cost_usd: -130.28` (`search` on `2026-10-09`) from spend totals so billing credits/errors do not silently distort cost per million requests.
5. **Missing day:** Flagged `web-gateway` missing `2026-10-19` (`29/30` days present) in the Data Quality panel.

## Features
- **Decision KPIs:** Total Requests, Error Rate %, Avg p95 Latency, Total Spend & Cost / 1M Requests.
- **Interactive Filters:** Service dropdown, Region dropdown, Date Range picker, and instant Search.
- **Auto-detected Alerts:** Compares the last 7 days vs prior 7 days per service to surface worsening error rates, latency regressions, and spend spikes.
- **Transparent Data Quality Audit Panel:** Shows every raw anomaly handled and the exact action taken.

## What I'd change with more time
Persist cleaned telemetry + daily rollups in SQLite/PostgreSQL with an idempotent ingestion pipeline, add per-service SLO burn-rate thresholds, and surface p95 latency / spend trend sparklines alongside error rate.
