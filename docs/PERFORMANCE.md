# Performance and load test results

> These figures are what was measured on one machine on 2026-12-07. They are **not** a statement of how many
> concurrent users a production deployment supports. Re-run the test on the target infrastructure before any
> capacity claim.

## Set-up

| Item | Value |
|---|---|
| Server | Gunicorn, 4 sync workers, `config.settings.development` with `DEBUG=False`, static files collected |
| Host | 4 vCPU Intel Xeon 2.3 GHz, 15 GB RAM, Linux; PostgreSQL 16 on the same host |
| Load generator | `scripts/load_test.py` (stdlib threads) **on the same host** — it competes with the server for CPU, so results are pessimistic for the server and optimistic for network latency (no network) |
| Data | Demo scenario data plus `seed_load_data`: 20 properties, 200 draft agreements for the landlord used by the test |
| Mix | Round-robin over 6 endpoints: `/health/`, `/` (home), API agreements list (page of 20), properties list, dashboard summary, notifications |
| Auth | One landlord JWT for all clients; API throttles raised via `API_RATE_USER`/`API_RATE_ANON` for the main runs |
| Duration | 30 s per run |

## Results (throttles raised)

| Concurrent clients | Throughput (all endpoints) | Agreements API p50 | Agreements API p95 | Errors |
|---|---|---|---|---|
| 10 | 348 req/s | 31 ms | 45 ms | 0 |
| 25 | 351 req/s | 72 ms | 107 ms | 0 |
| 50 | 362 req/s | 136 ms | 204 ms | 0 |

Throughput is flat from 10 to 50 clients while latency grows roughly linearly: the 4 workers are saturated at about
350 requests per second for this mix on this host, and additional clients queue. Scaling is therefore horizontal
(more workers / instances, which is possible because the web tier is stateless) and depends on PostgreSQL capacity.

## Results with default throttles

With the default per-user limit (300 requests/minute) and all clients sharing one token, about **86 % of API
requests were answered 429 Too Many Requests**, as designed. The load-test script counts 429 separately from
errors. This shows that throttling works; it is not an error rate.

## Query-count regression tests

`tests/test_performance.py` guards against N+1 queries:
* agreement list (API and web) issues the same number of queries for 2 and 20 agreements (web: at most +2);
* dashboard query count does not grow with data volume (at most +2);
* the API agreements list responds in under 0.5 s per request in the test environment (a generous budget).

## Re-running

```bash
python manage.py seed_load_data --properties 20 --units 10        # DEMO_MODE only
DEBUG=False gunicorn config.wsgi:application -w 4 -b 127.0.0.1:8800 &
API_RATE_USER=100000/min API_RATE_ANON=100000/min   # set for the server process when measuring raw capacity
LOADTEST_TOKEN=<access token> python scripts/load_test.py --base http://127.0.0.1:8800 --users 25 --seconds 30
```

Run the generator on a separate machine for realistic numbers, and use production settings with real storage.
