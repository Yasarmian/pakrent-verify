"""Basic HTTP load test (standard library only). Measures latency and throughput of key endpoints against a
running server. Usage:
    LOADTEST_TOKEN=<JWT access token> python scripts/load_test.py --base http://127.0.0.1:8800 --users 20 --seconds 30
Results are printed as a table; nothing is assumed about capacity beyond what is measured."""
import argparse
import json
import os
import statistics
import threading
import time
import urllib.error
import urllib.request

ENDPOINTS = [
    ("GET /health/", "/health/", False),
    ("GET / (home)", "/", False),
    ("GET /api/v1/agreements/", "/api/v1/agreements/?page_size=20", True),
    ("GET /api/v1/properties/", "/api/v1/properties/?page_size=20", True),
    ("GET /api/v1/dashboard/summary/", "/api/v1/dashboard/summary/", True),
    ("GET /api/v1/notifications/", "/api/v1/notifications/", True),
]


def worker(base, token, deadline, results, lock):
    i = 0
    while time.perf_counter() < deadline:
        name, path, auth = ENDPOINTS[i % len(ENDPOINTS)]
        i += 1
        req = urllib.request.Request(base + path, headers={"Authorization": f"Bearer {token}"} if auth else {})
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp.read()
                status = resp.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        except Exception:  # noqa: BLE001 - count connection errors
            status = 0
        elapsed = time.perf_counter() - start
        with lock:
            results.setdefault(name, []).append((status, elapsed))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8800")
    ap.add_argument("--users", type=int, default=10)
    ap.add_argument("--seconds", type=int, default=20)
    args = ap.parse_args()
    token = os.environ["LOADTEST_TOKEN"]
    results, lock = {}, threading.Lock()
    deadline = time.perf_counter() + args.seconds
    threads = [threading.Thread(target=worker, args=(args.base, token, deadline, results, lock))
               for _ in range(args.users)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = time.perf_counter() - t0
    total = sum(len(v) for v in results.values())
    rows = []
    for name, samples in results.items():
        lat = sorted(s[1] * 1000 for s in samples)
        throttled = sum(1 for s in samples if s[0] == 429)
        errors = sum(1 for s in samples if s[0] not in (200, 429))
        rows.append({"endpoint": name, "requests": len(samples), "errors": errors, "throttled_429": throttled,
                     "p50_ms": round(statistics.median(lat), 1), "p95_ms": round(lat[int(len(lat) * 0.95) - 1], 1),
                     "max_ms": round(lat[-1], 1)})
    print(json.dumps({"concurrent_clients": args.users, "duration_s": round(wall, 1), "total_requests": total,
                      "throughput_rps": round(total / wall, 1), "endpoints": rows}, indent=2))


if __name__ == "__main__":
    main()
