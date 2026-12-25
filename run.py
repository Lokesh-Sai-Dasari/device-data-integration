"""python run.py [--smoke]   Sync real device records into a target that keeps failing, and count the damage."""
import argparse
import collections
import json
from pathlib import Path

import httpx

from sync import loader, mapping, source, target


def audit(url: str, expected: set[str]) -> dict:
    """Compare what the target holds with what it should hold."""
    held = collections.Counter(httpx.get(url + "/products/ids", timeout=30).json())
    return {"stored_rows": sum(held.values()), "missing": len(expected - held.keys()),
            "duplicate_rows": sum(n - 1 for n in held.values())}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true", help="100 records, one seed")
    parser.add_argument("--product-code", default="JOW", help="FDA product code; JOW is compression sleeves for limbs")
    args = parser.parse_args()
    records = source.fetch(args.product_code, Path("data"), 100 if args.smoke else None)
    rules, products, rejected = mapping.load_rules(), {}, []
    for record in records:
        try:
            product = mapping.apply(record, rules)
            products[product["device_id"]] = product
        except mapping.MappingError as error:
            rejected.append({"key": record.get("public_device_record_key"), "error": str(error)})
    rows, expected = list(products.values()), set(products)
    methods = {"no retry": dict(attempts=1, use_key=False), "plain retry": dict(use_key=False),
               "retry with key": dict(use_key=True)}
    seeds = [1] if args.smoke else [1, 2, 3, 4, 5]
    out = Path("out_smoke" if args.smoke else "out"); out.mkdir(exist_ok=True)
    result = {"source_records": len(records), "mapped": len(rows), "rejected_by_mapping": len(rejected),
              "rejection_reasons": dict(collections.Counter(r["error"].split(":")[0] for r in rejected)), "runs": []}
    for name, options in methods.items():
        for seed in seeds:
            app = target.create_app(target.FAULTS, seed)
            with target.Running(app) as url:
                report = loader.load(url, rows, **options)
                result["runs"].append({"method": name, "seed": seed, **audit(url, expected),
                                       "requests": report.requests, "failed": len(report.failed),
                                       "faults": dict(app.state.injected), "seconds": report.seconds})
                print(result["runs"][-1])
    # A normal day: nothing changed, then ten records changed.
    state: dict = {}
    with target.Running(target.create_app(target.FAULTS, 99)) as url:
        loader.load(url, rows, already=state)
        same = loader.load(url, rows, already=state)
        changed = [{**p, "source_version": p["source_version"] + 1} if i < 10 else p for i, p in enumerate(rows)]
        ten = loader.load(url, changed, already=state)
        result["second_run"] = {"sent_when_nothing_changed": same.sent, "sent_when_ten_changed": ten.sent,
                                **audit(url, expected)}
    # No faults at all, to see what the safety costs.
    with target.Running(target.create_app()) as url:
        clean = loader.load(url, rows)
        result["no_faults"] = {"records_per_second": round(len(rows) / clean.seconds), "failed": len(clean.failed)}
        result["target_refusals"] = clean.failed[:20]
    (out / "metrics.json").write_text(json.dumps(result, indent=2))
    (out / "rejected.json").write_text(json.dumps(rejected, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k != "runs"}, indent=2))


if __name__ == "__main__":
    main()
