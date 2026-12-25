# device-data-integration

Hospitals and suppliers keep their own product systems, and those have to match the official record of each medical device. This project copies device records from the FDA's public registry into an inventory system through its web API, and is built around one question: **what happens to the data when the receiving system keeps failing?**

Built with AI pair-programming (Claude Code); I reviewed and ran it.

## What it found

The same 2,595 real device records (compression sleeves for arms and legs) were sent three ways to a target that fails on about one request in five. Five runs each, with different random faults:

| Method | Records missing | Duplicate rows |
|---|---|---|
| Send once, no retry | 379 on average (354 to 401) | 0 |
| Retry when it fails | 0 | 159 on average (145 to 171) |
| **Retry with a stable key** | **0 in every run** | **0 in every run** |

The duplicates come from one kind of fault: the target saves the record, and then the connection drops before it can say so. The sender cannot tell this from a real failure, so it sends the record again. The fix is to send a key with each record that stays the same on every try, so the target can recognize a repeat.

## How it works

```
FDA registry --> source.py --> mapping.py + mapping.yaml --> loader.py --> target.py (stand-in inventory API)
                                      |                          |
                                rejected.json               failed records, with the reason
```

- **`mapping.yaml`** documents how each field maps, with notes, and the code runs from that same file, so the document cannot fall out of date. Records that break a rule (no name, a barcode whose check digit is wrong) are set aside with the reason.
- **`loader.py`** waits longer after each failure, respects the target's "come back later" answer, does not repeat requests that can never succeed, and lists every record it gave up on. It remembers what was saved, so a second run sends only what changed: 0 records when nothing changed, 10 when ten did.
- **`target.py`** is a local stand-in, not a real product. It fails on purpose: 5% "busy", 10% errors, 5% saved but the reply is lost, 2% slow. The rates are my choice, so the numbers above show the pattern, not how often a real system would lose data.

## Run it

```bash
pip install -r requirements.txt
pytest -q               # 11 tests, no internet needed
python run.py --smoke   # 100 records
python run.py           # the full comparison, about two minutes
```

## Limits

- The key is a fingerprint of the whole record, including the registry's version number. If a record went back to an earlier state without a new version number, the target would take it for a repeat.
- All 2,595 records passed the mapping rules, so the reject path is shown by the tests, not by this data.
- What was already sent is kept in memory during a run. A real deployment would store it.

Data: openFDA device registry (`https://api.fda.gov/device/udi.json`), public, no key.
