#!/usr/bin/env python3
"""
server.py -- One-command Operations Dashboard server (zero external dependencies).
Run: python3 server.py
Open: http://localhost:8080
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from data_loader import detect_alerts, load_and_clean, summarize_rows

STATIC_DIR = Path(__file__).resolve().parent / "static"
DATASET = load_and_clean()


def filter_rows(params: dict[str, list[str]]):
    service = (params.get("service", [""])[0] or "").strip().lower()
    region = (params.get("region", [""])[0] or "").strip().lower()
    start = (params.get("start", [""])[0] or "").strip()
    end = (params.get("end", [""])[0] or "").strip()
    q = (params.get("q", [""])[0] or "").strip().lower()

    rows = DATASET["rows"]
    if service and service != "all":
        rows = [r for r in rows if r["service"] == service]
    if region and region != "all":
        rows = [r for r in rows if r["region"] == region]
    if start:
        rows = [r for r in rows if r["date"] >= start]
    if end:
        rows = [r for r in rows if r["date"] <= end]
    if q:
        rows = [
            r for r in rows
            if q in r["service"] or q in r["region"] or q in r["date"]
        ]
    return rows


def build_payload(params: dict[str, list[str]]) -> dict:
    rows = filter_rows(params)
    by_day: dict[str, list[dict]] = defaultdict(list)
    by_svc: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_day[r["date"]].append(r)
        by_svc[r["service"]].append(r)

    daily = []
    for d in sorted(by_day):
        s = summarize_rows(by_day[d])
        s["date"] = d
        daily.append(s)

    services_summary = []
    for svc in sorted(by_svc):
        s = summarize_rows(by_svc[svc])
        s["service"] = svc
        s["region"] = by_svc[svc][0]["region"]
        services_summary.append(s)

    return {
        "summary": summarize_rows(rows),
        "daily": daily,
        "services_summary": services_summary,
        "rows": rows,
        "meta": {
            "services": DATASET["services"],
            "regions": DATASET["regions"],
            "dates": DATASET["dates"],
            "raw_count": DATASET["raw_count"],
            "cleaned_count": DATASET["cleaned_count"],
        },
        "alerts": detect_alerts(DATASET["rows"], DATASET["dates"]),
        "issues": DATASET["issues"],
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/usage":
            payload = build_payload(parse_qs(parsed.query))
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/health":
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        target = STATIC_DIR / "index.html"
        if target.exists():
            body = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, fmt, *args):
        return


def main():
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"ID8NXT Ops Dashboard running at http://localhost:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
