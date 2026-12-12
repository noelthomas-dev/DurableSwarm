"""trigger relay: mission-control `triggers` table -> signed webhooks. Python 3.12, httpx only."""
import asyncio, hashlib, hmac, json, logging, os, time
from pathlib import Path
import httpx

# raw trigger kind -> normalized event. Anything not listed (or event_* not listed) becomes "other".
EVENT_MAP = {
    "weather_change": "pad_weather_changed",
    # a request/contract/RFP we made resolved (success or failure)
    "failed_receipt": "action_resolved",
    "rfp_status_change": "action_resolved",
    "contract_state_change": "action_resolved",
    "event_rfp_award": "action_resolved",
    "event_contract_settled": "action_resolved",
    # flights
    "flight_playback": "flight_completed",
    "event_first_orbit": "flight_completed",
    "event_booster_recovered": "flight_completed",
    "event_arrived": "flight_completed",
    # market / world
    "price_move": "market_event",
    "new_rfp": "market_event",
    "rfp_bid_count_change": "market_event",
    "new_listing": "market_event",
    "new_consortium": "market_event",
    "new_public_utility": "market_event",
    "tariff_change": "market_event",
    "event_warning": "market_event",
    # standings
    "rank_change": "rank_change",
    "rival_nev_drop": "rank_change",
    # known but intentionally "other": dm_received, comms_mention, assembly_fault, assay_discovery,
    # geoscan_flush, server_paused/resumed, stream_gap, epoch_*, ingestor_bootstrap, ingest_parse_error, dsn_skipped
}

E = os.environ.get
MC_URL = E("MC_URL", "http://mission-control:8200").rstrip("/")
URLS = [u.strip() for u in E("RELAY_WEBHOOK_URLS", "").split(",") if u.strip()]
SECRET = E("RELAY_SECRET", "")
POLL_S = float(E("RELAY_POLL_S", "2"))
STATE_PATH = Path(E("RELAY_STATE", "/data/relay_state.json"))
KINDS = {k.strip() for k in E("RELAY_KINDS", "").split(",") if k.strip()}
PORT = int(E("RELAY_PORT", "8430"))
REPLAY = E("RELAY_REPLAY", "") == "1"
BACKOFF = [1, 2, 4, 8, 16]  # waits between the 5 attempts (the last is never slept)
BATCH = 200
COLS = "id, tick, created_at, kind, ref, severity, summary, payload_json"
log = logging.getLogger("relay")
state = {"cursor": None, "seen": 0, "delivered": 0, "failed": 0, "last_error": None, "failures": []}


def save_state():
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, STATE_PATH)


def load_state():
    if STATE_PATH.exists():
        state.update(json.loads(STATE_PATH.read_text()))


def normalize(row):
    kind = row["kind"]
    try:
        payload = json.loads(row["payload_json"]) if row["payload_json"] else None
    except ValueError:
        payload = row["payload_json"]
    return {"event": EVENT_MAP.get(kind, "other"), "kind": kind, "tick": row["tick"], "ref": row["ref"],
            "summary": row["summary"], "severity": row["severity"], "payload": payload,
            "source": "mission-control", "id": row["id"], "created_at": row["created_at"]}


async def sql(client, q, params=()):
    r = await client.post(f"{MC_URL}/api/sql", json={"sql": q, "params": list(params), "limit": 10000})
    r.raise_for_status()
    d = r.json()
    return [dict(zip(d["columns"], row)) for row in d["rows"]]


async def deliver_one(client, url, body, headers):
    err = None
    for i in range(len(BACKOFF)):
        try:
            r = await client.post(url, content=body, headers=headers, timeout=5)
            if r.status_code < 300:
                return None
            err = f"HTTP {r.status_code}"
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
        log.warning("deliver %s attempt %d/%d failed: %s", url, i + 1, len(BACKOFF), err)
        if i < len(BACKOFF) - 1:
            await asyncio.sleep(BACKOFF[i])
    return err


async def deliver(client, ev, cursor):
    body = json.dumps(ev, separators=(",", ":")).encode()
    headers = {"Content-Type": "application/json",
               "Idempotency-Key": hashlib.sha256(f"{ev['kind']}|{ev['ref']}|{ev['tick']}|{cursor}".encode()).hexdigest()}
    if SECRET:
        headers["X-Relay-Signature"] = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    if not URLS:
        log.info("DRY %s", body.decode())
        return True
    errs = await asyncio.gather(*(deliver_one(client, u, body, headers) for u in URLS))
    bad = [(u, e) for u, e in zip(URLS, errs) if e]
    for u, e in bad:
        state["last_error"] = f"{u}: {e}"
        state["failures"] = (state["failures"] + [{"cursor": cursor, "kind": ev["kind"], "url": u, "error": e, "ts": time.time()}])[-100:]
        log.error("giving up on cursor=%s kind=%s url=%s: %s", cursor, ev["kind"], u, e)
    return not bad


async def loop():
    async with httpx.AsyncClient(timeout=10) as mc, httpx.AsyncClient() as out:
        while True:
            try:
                if state["cursor"] is None:
                    if REPLAY:
                        state["cursor"] = 0
                    else:
                        r = await sql(mc, "SELECT COALESCE(MAX(id),0) AS m FROM triggers")
                        state["cursor"] = r[0]["m"]
                    save_state()
                    log.info("starting at cursor %s", state["cursor"])
                rows = await sql(mc, f"SELECT {COLS} FROM triggers WHERE id > ? ORDER BY id LIMIT {BATCH}", (state["cursor"],))
                for row in rows:
                    if not KINDS or row["kind"] in KINDS:
                        state["seen"] += 1
                        ok = await deliver(out, normalize(row), row["id"])
                        state["delivered" if ok else "failed"] += 1
                    state["cursor"] = row["id"]  # advance even after max attempts: never block
                    save_state()
                if len(rows) == BATCH:
                    continue
            except Exception as e:
                state["last_error"] = f"{type(e).__name__}: {e}"
                log.error("poll error: %s", state["last_error"])
            await asyncio.sleep(POLL_S)


async def handle(reader, writer):
    try:
        line = (await reader.readline()).decode(errors="replace").split()
        while (await reader.readline()).strip():
            pass
        path = line[1].split("?")[0] if len(line) > 1 else ""
        if path == "/healthz":
            code, out = 200, {"ok": True}
        elif path == "/stats":
            code, out = 200, {"events_seen": state["seen"], "delivered": state["delivered"], "failed": state["failed"],
                              "last_cursor": state["cursor"], "last_error": state["last_error"],
                              "recent_failures": state["failures"][-10:], "webhooks": len(URLS)}
        else:
            code, out = 404, {"error": "not found"}
        b = json.dumps(out).encode()
        writer.write(f"HTTP/1.1 {code} X\r\nContent-Type: application/json\r\nContent-Length: {len(b)}\r\nConnection: close\r\n\r\n".encode() + b)
        await writer.drain()
    finally:
        writer.close()


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    load_state()
    srv = await asyncio.start_server(handle, "0.0.0.0", PORT)
    log.info("relay up: mc=%s webhooks=%d signed=%s kinds=%s port=%d", MC_URL, len(URLS), bool(SECRET), sorted(KINDS) or "all", PORT)
    async with srv:
        await loop()


if __name__ == "__main__":
    asyncio.run(main())
