# Results

Command: `python run.py`, run on 2026-12-25 on a Windows 11 laptop (Intel i7-11800H, Python 3.12.4). The sender and the target ran on the same machine and talked over HTTP. Tests: `pytest -q`, 11 passed.

Source: 2,595 registry records with FDA product code JOW. Mapped: 2,595. Set aside by the mapping: 0.

| Method | Seed | Missing | Duplicate rows | Requests | Reported as failed | Seconds |
|---|---|---|---|---|---|---|
| no retry | 1 / 2 / 3 / 4 / 5 | 397 / 354 / 368 / 375 / 401 | 0 in all | 2,595 in all | 516 / 482 / 508 / 513 / 514 | 3.3 to 3.8 |
| plain retry | 1 / 2 / 3 / 4 / 5 | 0 in all | 151 / 155 / 171 / 171 / 145 | 3,237 / 3,191 / 3,220 / 3,259 / 3,235 | 0 / 0 / 1 / 0 / 1 | 6.2 to 6.9 |
| retry with key | 1 / 2 / 3 / 4 / 5 | 0 in all | 0 in all | 3,237 / 3,191 / 3,221 / 3,259 / 3,236 | 0 in all | 6.3 to 6.9 |

"No retry" reports more failures than there are missing records, because the records whose reply was lost had in fact been saved.

After a full load with faults: a second run with nothing changed sent 0 records; with ten records changed it sent 10, and the target still held 2,595 rows with none missing or duplicated. With no faults the loader sent 739 records per second.
