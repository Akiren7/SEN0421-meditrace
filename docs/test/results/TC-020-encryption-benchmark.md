---
tc: TC-020
req: [REQ-020]
level: system
result: PASS
date: 2026-12-12
commit: 03893c2
executed_by: Bahadır Duran
---

# TC-020 — Encryption overhead of the Encrypted Data Layer (REQ-020), full benchmark

## Environment

| Item | Value |
| --- | --- |
| Machine | HP Victus 16-s0xxx laptop, AMD Ryzen 5 7640HS (6 cores / 12 threads, up to 4.3 GHz), 15.3 GB RAM, AC power, power plan "High performance" |
| OS | Windows 11 Home 10.0.26300 |
| Python | 3.12.10 (venv), `cryptography` 50.0.2 with OpenSSL 4.0.3, SQLAlchemy 2.1.8 |
| Code under test | `backend/app/storage/crypto.py` (`FieldCipher`, AES-256-GCM, random 96-bit nonce, associated data per row) and `backend/app/storage/repository.py` (`add_reading`, `list_readings`) of `main` 03893c2 |
| Database | SQLite in-memory, one database per side, single thread (no concurrency in this benchmark) |
| Node | not used |

Run on 12.12.2026, 15:55 local time, with no load test running (a first run at 15:49 gave the same picture; the numbers below are from the final script, see Deviations 2).

## Procedure

```powershell
python tools/perf/crypto_benchmark.py --ops 10000
```

For each of 10 000 operations (after 200 warm-up operations that are discarded), timed with `time.perf_counter_ns()`:

1. `FieldCipher.encrypt_json` / `decrypt_json` of one reading's vital-sign blob (`{"dia_bp", "hr", "spo2", "sys_bp"}`) with the repository's associated data — the cryptographic work per reading;
2. **write:** `Repository.add_reading(...)` + `commit()` of one reading — once with the real `FieldCipher`, once with `PlaintextCipher` (same interface, returns the bytes unchanged; exists only in the benchmark);
3. **read:** `Repository.list_readings(patient, limit=1)` (query + decryption of one reading) on both databases.

Encrypted and plaintext operations alternate op by op, and their order flips every iteration (see Deviations 2). Percentiles: nearest rank.

## Acceptance criterion

SRS v2.1, REQ-020: "Benchmark of 10 000 single-reading writes and 10 000 reads with and without encryption on the CI runner: the difference between encrypted and plaintext operation is ≤ 20 ms at p95 for both reads and writes."

## Results

All values in **microseconds (µs)** per operation, 10 000 operations each. Raw data: [`TC-020-encryption-benchmark.csv`](TC-020-encryption-benchmark.csv) (every timing), summary [`TC-020-encryption-benchmark.json`](TC-020-encryption-benchmark.json).

| Operation | mean | p50 | **p95** | p99 | max |
| --- | --- | --- | --- | --- | --- |
| `encrypt_json` (one reading) | 3.49 | 3.2 | **5.3** | 7.5 | 48.4 |
| `decrypt_json` (one reading) | 2.94 | 2.7 | **4.4** | 5.9 | 129.1 |
| Write, plaintext | 200.43 | 175.7 | **333.2** | 443.2 | 1 873.6 |
| Write, encrypted | 209.36 | 183.8 | **346.5** | 458.3 | 1 897.6 |
| Read, plaintext | 246.35 | 210.7 | **413.9** | 568.6 | 16 136.1 |
| Read, encrypted | 251.73 | 216.6 | **434.9** | 597.3 | 1 847.3 |

| Criterion | Value | Limit |
| --- | --- | --- |
| p95 difference, writes (encrypted − plaintext) | **0.0133 ms** (13.3 µs) | ≤ 20 ms |
| p95 difference, reads (encrypted − plaintext) | **0.0210 ms** (21.0 µs) | ≤ 20 ms |

The single maxima (16.1 ms for one plaintext read, ~1.9 ms for writes) are isolated outliers of the operating system scheduler, not of the cipher; they appear on both sides.

## Verdict

**PASS** — encryption adds 13.3 µs (writes) and 21.0 µs (reads) at p95, about 1 000 times below the 20 ms limit; AES-256-GCM of one reading takes ≤ 5.3 µs at p95, so it cannot endanger the 3 s deadline of REQ-004 (RISK-003).

## Deviations / problems

1. **Laptop instead of the CI runner.** The SRS names the CI runner; a CI job could not be added in the feature freeze (and `ci.yml` is Mert's file). The script runs unchanged on any runner (`python tools/perf/crypto_benchmark.py`); with a margin of more than three orders of magnitude, a slower runner cannot change the verdict.
2. **Order bias found and removed.** The first run executed the plaintext operation first in every iteration and showed encrypted operations as *faster* (p95 difference −0.02 ms for both) — impossible, and a sign that the first operation of each pair pays a small extra cost (caches, branch predictors). The script now flips the order every iteration. A second run with the fix (15:49) gave +9.2 µs / +8.2 µs; the reported run (15:55) is from the final committed script (only an unusable command-line option was removed in between). The runs differ by a few µs, which is the noise level of this laptop; the first run is not kept as evidence because its method was wrong.
3. **In-memory SQLite** keeps the database cost small and stable, so the difference shows the encryption cost. With PostgreSQL the database part per operation is much larger (TC-018: ≈ 93 ms round trip at p50 under load), so the relative share of encryption is even smaller; a PostgreSQL variant of the benchmark was not run.
4. In the end-to-end load test (TC-018, PostgreSQL) encryption is part of every one of the 12 000 measured requests.
