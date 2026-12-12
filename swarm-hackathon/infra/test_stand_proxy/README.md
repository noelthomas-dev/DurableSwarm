# test_stand_proxy

Caching, rate-limiting proxy in front of the game's test stands (`/v1/company/test-stand/flight` $2,000,
`/autonomy` $750). Every team tool should call this instead of the match server.

- Same request body as the real API; optional header `X-Caller: <name>`.
- Cache key = SHA-256(endpoint + canonical sorted-key JSON; multi-line strings get CRLF->LF and trailing whitespace stripped).
  Hit: stored response, `X-Cache: HIT`, `X-Cost-USD: 0`. Only 2xx responses are cached.
- Miss: max 2 concurrent (extra calls wait), 16 forwarded runs per 10 ticks (tick from `/v1/health`, cached 2 s);
  window full -> 429 `{error, retry_after_ticks}`. One attempt only: timeout -> 504 (not cached, charge unknown),
  other transport error -> 502, tick lookup failure -> 503 (nothing forwarded). Never retried.
- `GET /stats` (calls, hits, spent, saved, per caller), `GET /healthz`.
- sqlite tables: `hitl_cache`, `spend_log`, plus `cache_hits` (for savings).

Env: `SPACERACE_API_URL`, `SPACERACE_API_TOKEN`, `PROXY_DB` (/data/proxy.db), `PROXY_PORT` (8420),
`PROXY_MAX_CONCURRENT` (2), `PROXY_MAX_PER_WINDOW` (16), `PROXY_WINDOW_TICKS` (10).
Run it as a single process: the semaphore and window are in-memory.

    docker build -t test-stand-proxy .
    docker run -d -v proxy-data:/data -p 127.0.0.1:8420:8420 -e SPACERACE_API_URL=... -e SPACERACE_API_TOKEN=sr-... test-stand-proxy

The container binds 0.0.0.0; choose the host binding with `-p`.
