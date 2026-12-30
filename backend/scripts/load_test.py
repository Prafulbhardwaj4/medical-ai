"""Load test for the five busiest read screens. Run against a LOCAL or STAGING server only.

    STAFF_TOKEN=<admin token> DOCTOR_TOKEN=<doctor token> python scripts/load_test.py --base http://127.0.0.1:8000

Start the server under test with DEFAULT_RATE_LIMIT="" or every run ends in 429s.
Exit code 1 when any endpoint misses its P95 target or returns a non-200.
"""
import argparse
import asyncio
import os
import sys
import time

import httpx

# path, which token, P95 target in milliseconds
TARGETS = [
    ("/patients/queue/today", "DOCTOR_TOKEN", 500),
    ("/patients/", "STAFF_TOKEN", 500),
    ("/patients/reception/pending-payments", "STAFF_TOKEN", 800),
    ("/billing/invoices", "STAFF_TOKEN", 500),
    ("/admin/doctors", "STAFF_TOKEN", 500),
]


async def hit(client, path, token, requests, users):
    times, errors, gate = [], {}, asyncio.Semaphore(users)

    async def one():
        async with gate:
            start = time.perf_counter()
            try:
                status = (await client.get(path, headers={"Authorization": f"Bearer {token}"})).status_code
            except httpx.HTTPError as e:
                status = type(e).__name__
            times.append((time.perf_counter() - start) * 1000)
            if status != 200:
                errors[status] = errors.get(status, 0) + 1

    await asyncio.gather(*(one() for _ in range(requests)))
    times.sort()
    return times[len(times) // 2], times[max(0, int(len(times) * 0.95) - 1)], errors


async def main(args) -> int:
    failed = False
    async with httpx.AsyncClient(base_url=args.base, timeout=30) as client:
        for path, env, target in TARGETS:
            token = os.getenv(env)
            if not token:
                sys.exit(f"Set {env} first.")
            p50, p95, errors = await hit(client, path, token, args.requests, args.users)
            ok = p95 <= target and not errors
            failed |= not ok
            print(f"{'PASS' if ok else 'FAIL'} {path:40} p50={p50:6.0f}ms p95={p95:6.0f}ms target={target}ms {errors or ''}")
    return 1 if failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--requests", type=int, default=200)
    ap.add_argument("--users", type=int, default=10)
    ap.add_argument("--allow-production", action="store_true")
    a = ap.parse_args()
    if ("onrender.com" in a.base or "scribekare." in a.base) and not a.allow_production:
        sys.exit("Refusing to load test production. Use staging.")
    sys.exit(asyncio.run(main(a)))