"""Three ways to send the same records: no retry, plain retry, and retry with a stable key."""
import hashlib
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import httpx

RETRY = {429, 500, 502, 503, 504}


def fingerprint(product: dict) -> str:
    """Changes when any field changes. Used as the key, and to skip records that are already up to date."""
    return hashlib.sha256(json.dumps(product, sort_keys=True).encode()).hexdigest()


@dataclass
class Report:
    sent: int = 0
    unchanged: int = 0
    requests: int = 0
    failed: list[dict] = field(default_factory=list)  # the dead-letter list: what a person has to look at
    seconds: float = 0.0


def send(client: httpx.Client, product: dict, attempts: int, use_key: bool, base_wait: float) -> tuple[int, str | None]:
    """Returns (requests made, error or None)."""
    headers = {"Idempotency-Key": fingerprint(product)} if use_key else {}
    error = None
    for attempt in range(1, attempts + 1):
        wait = base_wait * 2 ** (attempt - 1)
        try:
            reply = client.post("/products", json=product, headers=headers)
            if reply.is_success:
                return attempt, None
            error = f"{reply.status_code} {reply.text[:200]}"
            if reply.status_code not in RETRY:  # for example 422: sending it again cannot help
                return attempt, error
            wait = max(wait, float(reply.headers.get("Retry-After", 0)))
        except httpx.TransportError as problem:
            error = type(problem).__name__
        if attempt < attempts:
            time.sleep(wait * random.uniform(0.5, 1.5))  # spread out, so callers do not all come back at once
    return attempts, error


def load(url: str, products: list[dict], *, attempts: int = 6, use_key: bool = True, already: dict | None = None,
         workers: int = 8, base_wait: float = 0.02) -> Report:
    """`already` maps device_id to the fingerprint last sent. It is updated only after a confirmed save."""
    already = {} if already is None else already
    todo = [p for p in products if already.get(p["device_id"]) != fingerprint(p)]
    report = Report(unchanged=len(products) - len(todo))
    began = time.perf_counter()
    with httpx.Client(base_url=url, timeout=10) as client, ThreadPoolExecutor(workers) as pool:
        results = pool.map(lambda p: (p, *send(client, p, attempts, use_key, base_wait)), todo)
        for product, requests, error in results:
            report.requests += requests
            if error:
                report.failed.append({"device_id": product["device_id"], "error": error})
            else:
                report.sent += 1
                already[product["device_id"]] = fingerprint(product)
    report.seconds = round(time.perf_counter() - began, 2)
    return report
