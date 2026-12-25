"""Read the FDA's public device registry (openFDA). No key needed."""
import json
from pathlib import Path

import httpx

URL = "https://api.fda.gov/device/udi.json"


def fetch(product_code: str, folder: Path, limit: int | None = None) -> list[dict]:
    path = folder / f"devices_{product_code}{'_smoke' if limit else ''}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    records, size = [], min(1000, limit or 1000)
    while True:
        reply = httpx.get(URL, timeout=90, params={"search": f"product_codes.code:{product_code}", "limit": size,
                                                   "skip": len(records), "sort": "public_device_record_key:asc"})
        reply.raise_for_status()
        body = reply.json()
        records += body["results"]
        if limit or len(records) >= body["meta"]["results"]["total"]:
            break
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records), encoding="utf-8")
    return records
