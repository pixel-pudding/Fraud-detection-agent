"""Record real pipeline runs for the hosted copy of the dashboard.

The hosted build has no Python process behind it, so the same React
components replay runs captured here. The capture goes through the HTTP API
rather than calling the pipeline directly, which guarantees the recorded
payloads have exactly the shape the live ones do - if the API changes, this
file changes with it instead of drifting.

    python -m uvicorn pvfic.api.app:app --port 8000     # in another terminal
    python scripts/capture_runs.py
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8000/api"
OUT = Path(__file__).resolve().parents[1] / "frontend" / "public" / "runs.json"
RATES = [0.0, 0.1, 0.2, 0.4]
# One of each shape, so a visitor can compare a fraud case with a clean one.
WANTED = ["fan_in", "smurfing", "shared_device", "benign"]
MAX_LEDGER_ENTRIES = 14
MAX_TRANSACTIONS = 20


def get(path: str) -> dict:
    with urllib.request.urlopen(f"{BASE}{path}") as response:
        return json.load(response)


def post(path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload or {}).encode()
    request = urllib.request.Request(f"{BASE}{path}", data=data, method="POST",
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request) as response:
        return json.load(response)


def main() -> None:
    catalogue = get("/cases?limit=250")["cases"]
    chosen: list[dict] = []
    for typology in WANTED:
        match = next((c for c in catalogue if c.get("gold_typology") == typology), None)
        if match:
            chosen.append(match)
    if not chosen:
        sys.exit("no cases found - run `python -m pvfic gen` first")

    bundle: dict = {"cases": chosen, "runs": {}}
    for case in chosen:
        case_id = case["case_id"]
        for rate in RATES:
            run = post(f"/cases/{case_id}/demo", {"backend": "mock", "fault_rate": rate})
            run["ledger"]["entries"] = run["ledger"]["entries"][:MAX_LEDGER_ENTRIES]
            run["bank"]["transactions"] = run["bank"]["transactions"][:MAX_TRANSACTIONS]
            run["tamper"] = post(f"/cases/{case_id}/ledger/tamper")
            bundle["runs"][f"{case_id}|{rate}"] = run
            print(f"{case_id} @ {rate}: {run['stats']['findings']} published, "
                  f"{run['stats']['withheld']} refused, "
                  f"{run['stats']['violations']} unverified")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(bundle, separators=(",", ":")))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
