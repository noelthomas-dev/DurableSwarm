#!/usr/bin/env python3
"""docs-scout watcher: tell the swarm when the public Space Race docs change.

One run: fetch the public manual and schema (no token), compare them with the saved baseline, and when the
version string or a rule line (build, launch, repair, vehicle, debris, revenue) changed, post at most 3 notes
to `all` and append the details to docs_watch.log. The first run only saves the baseline.

  python3 docs_watch.py            one run (what the systemd timer calls)
  python3 docs_watch.py --dry-run  print the notes; post nothing and keep the baseline
  python3 docs_watch.py --status   baseline version and the last log lines
"""
import difflib
import fcntl
import json
import os
import re
import sys
import time
import urllib.request

BASE = os.environ.get("DOCS_SCOUT_BASE", "https://space-race.durableintel.com")
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.environ.get("DOCS_SCOUT_STATE", os.path.join(HERE, "state"))
LOG = os.environ.get("DOCS_SCOUT_LOG", os.path.join(HERE, "docs_watch.log"))
NOTES_URL = os.environ.get("DOCS_SCOUT_NOTES", "http://127.0.0.1:8300/api/notes")
MAX_NOTES = 3
NOTE_CHARS = 500
LOG_REF = "Log: flightCode/docs-scout/docs_watch.log"
RULE_CTX = 160  # characters around a change that decide whether it is about a rule

RULE_RE = re.compile(
    r"build|launch|repair|vehicle|debris|revenue|blueprint|stage|booster|fairing|payload|cargo|kit\b|kits\b"
    r"|propellant|vacuum_only|collision|conjunction|wreck|scrap|beam|compute|price|cost|discount|fee\b"
    r"|shipyard|reentry|repack|orbit|NEV|net_economic",
    re.I,
)


def log(line):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%dT%H:%M:%SZ ", time.gmtime()) + line.rstrip("\n") + "\n")


def fetch(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "docs-scout-watch", "Accept": "*/*"})
    last = None
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8")
        except Exception as e:  # network errors are retried once, then reported
            last = e
            time.sleep(2)
    raise RuntimeError(f"fetch {path} failed: {last}")


def flatten(node, path, out):
    """JSON -> {path: scalar}. Lists of objects are keyed by `kind` or `name` so an insert does not shift paths."""
    if isinstance(node, dict):
        for k in sorted(node):
            flatten(node[k], f"{path}.{k}" if path else k, out)
    elif isinstance(node, list):
        key = next((k for k in ("kind", "name", "id") if node and all(isinstance(x, dict) and k in x for x in node)), None)
        for i, x in enumerate(node):
            flatten(x, f"{path}[{x[key] if key else i}]", out)
    else:
        out[path] = json.dumps(node, ensure_ascii=False)


def versions(manual, schema):
    m = re.search(r"Space Race v([0-9][0-9.]*)", manual.split("\n", 1)[0])
    return (m.group(1) if m else "unknown"), str(schema.get("version", "unknown"))


def inline_delta(old, new, ctx=50):
    """The part of a long line that changed, with a little context: `...ctx[old -> new]ctx...`."""
    p = 0
    while p < min(len(old), len(new)) and old[p] == new[p]:
        p += 1
    s = 0
    while s < min(len(old), len(new)) - p and old[-1 - s] == new[-1 - s]:
        s += 1
    while p > 0 and (old[p - 1].isalnum() or old[p - 1] in "._"):  # widen to whole tokens
        p -= 1
    while s > 0 and (old[len(old) - s].isalnum() or old[len(old) - s] in "._"):
        s -= 1
    head = ("..." if p > ctx else "") + old[max(0, p - ctx):p]
    tail = old[len(old) - s:len(old) - s + ctx] + ("..." if s > ctx else "")
    return f"{head}[{old[p:len(old) - s]} -> {new[p:len(new) - s]}]{tail}"


def manual_changes(old_text, new_text):
    old, new = old_text.split("\n"), new_text.split("\n")
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        for k in range(max(i2 - i1, j2 - j1)):
            o = old[i1 + k] if i1 + k < i2 else None
            n = new[j1 + k] if j1 + k < j2 else None
            if o is not None and n is not None:
                text, scope = f"manual L{j1 + k + 1} changed: {inline_delta(o, n)}", inline_delta(o, n, RULE_CTX)
            elif n is not None:
                text, scope = f"manual L{j1 + k + 1} added: {n.strip()}", n
            else:
                text, scope = f"manual L{i1 + k + 1} (old numbering) removed: {o.strip()}", o
            if (o or "").strip() or (n or "").strip():
                out.append({"text": text, "rule": bool(RULE_RE.search(scope))})
    return out


def schema_changes(old_schema, new_schema):
    a, b = {}, {}
    flatten(old_schema, "", a)
    flatten(new_schema, "", b)
    out = []
    for path in sorted(set(a) | set(b)):
        o, n = a.get(path), b.get(path)
        if o == n:
            continue
        if o is not None and n is not None:
            text, scope = f"schema {path} changed: {inline_delta(o, n)}", inline_delta(o, n, RULE_CTX)
        elif n is not None:
            text, scope = f"schema {path} added: {n}", n
        else:
            text, scope = f"schema {path} removed (was {o})", o
        out.append({"text": text, "rule": bool(RULE_RE.search(f"{path} {scope}"))})
    return out


def build_notes(old_ver, new_ver, rule_changes, other_count):
    """At most MAX_NOTES texts of at most NOTE_CHARS characters; the first one carries the headline."""
    items = [re.sub(r"\s+", " ", c["text"]) for c in rule_changes]
    if old_ver != new_ver:
        head = (f"docs-scout: game docs VERSION changed: manual v{old_ver[0]} -> v{new_ver[0]}, schema {old_ver[1]} -> "
                f"{new_ver[1]}. {len(items)} rule line(s) changed, {other_count} other. Re-read before you build or launch.")
    else:
        head = f"docs-scout: game docs changed, version still v{new_ver[0]}: {len(items)} rule line(s)."
    notes, cur, in_cur, i = [], head, 0, 0
    while i < len(items):
        last_slot = len(notes) == MAX_NOTES - 1
        left = len(items) - i - 1
        room = NOTE_CHARS - len(cur) - 1 - (len(f" +{left} more. {LOG_REF}") if last_slot and left else 0)
        item = items[i]
        if len(item) > room:
            if not last_slot and (in_cur or room < 200):  # give the long line a note of its own
                notes.append(cur)
                cur, in_cur = "docs-scout (cont.):", 0
                continue
            if room < 60:
                break
            item = item[:room - 3] + "..."
        cur += " " + item
        in_cur += 1
        i += 1
    if i < len(items):
        tail = f" +{len(items) - i} more. {LOG_REF}"
        cur = cur[:NOTE_CHARS - len(tail)] + tail
    notes.append(cur)
    return [n[:NOTE_CHARS] for n in notes]


def post_note(text):
    body = json.dumps({"from": "docs-scout", "to": "all", "text": text}).encode()
    req = urllib.request.Request(NOTES_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        if r.status >= 300:
            raise RuntimeError(f"notes API returned {r.status}")


def save(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def run(dry_run):
    os.makedirs(os.path.join(STATE, "history"), exist_ok=True)
    lock = open(os.path.join(STATE, "lock"), "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    manual_path, schema_path = os.path.join(STATE, "SKILL.md"), os.path.join(STATE, "schema.json")
    try:
        manual, schema_text = fetch("/SKILL.md"), fetch("/v1/schema")
        schema = json.loads(schema_text)
        if not manual.startswith("# Space Race") or manual.count("\n") < 100 or "actions" not in schema:
            raise RuntimeError("the server did not return the manual and schema (gate, shell page or outage)")
    except Exception as e:
        log(f"FETCH-FAILED {e}; baseline kept")
        return f"fetch failed, baseline kept: {e}"
    new_ver = versions(manual, schema)

    if not (os.path.exists(manual_path) and os.path.exists(schema_path)):
        if dry_run:
            return f"no baseline yet; a real run would save manual v{new_ver[0]} / schema {new_ver[1]} and post nothing"
        save(manual_path, manual)
        save(schema_path, schema_text)
        log(f"BASELINE manual v{new_ver[0]} ({manual.count(chr(10))} lines), schema {new_ver[1]}; no notes posted")
        return f"baseline saved: manual v{new_ver[0]}, schema {new_ver[1]}; posted nothing"

    with open(manual_path, encoding="utf-8") as f:
        old_manual = f.read()
    with open(schema_path, encoding="utf-8") as f:
        old_schema_text = f.read()
    if manual == old_manual and schema_text == old_schema_text:
        log(f"UNCHANGED manual v{new_ver[0]}, schema {new_ver[1]}")
        return f"unchanged: manual v{new_ver[0]}, schema {new_ver[1]}; posted nothing"

    old_schema = json.loads(old_schema_text)
    old_ver = versions(old_manual, old_schema)
    changes = manual_changes(old_manual, manual) + schema_changes(old_schema, schema)
    rule_changes = [c for c in changes if c["rule"]]
    notes = build_notes(old_ver, new_ver, rule_changes, len(changes) - len(rule_changes)) if rule_changes or old_ver != new_ver else []

    if dry_run:
        for n in notes:
            print(f"[dry-run note, {len(n)} chars] {n}")
        return f"dry run: {len(changes)} changed line(s), {len(rule_changes)} about rules, {len(notes)} note(s) not posted"
    log(f"CHANGED manual v{old_ver[0]} -> v{new_ver[0]}, schema {old_ver[1]} -> {new_ver[1]}: "
        f"{len(changes)} changed line(s), {len(rule_changes)} about rules")
    for c in changes:
        log(("  RULE  " if c["rule"] else "  other ") + c["text"])
    try:
        for n in notes:
            post_note(n)
            log(f"  NOTE posted ({len(n)} chars): {n}")
    except Exception as e:
        log(f"  NOTE-POST-FAILED {e}; baseline kept so the next run reports again")
        return f"changed, but posting failed ({e}); baseline kept"
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    save(os.path.join(STATE, "history", f"SKILL.{stamp}.md"), old_manual)
    save(os.path.join(STATE, "history", f"schema.{stamp}.json"), old_schema_text)
    save(manual_path, manual)
    save(schema_path, schema_text)
    return f"changed: {len(changes)} line(s), {len(rule_changes)} about rules; posted {len(notes)} note(s)"


def status():
    manual_path, schema_path = os.path.join(STATE, "SKILL.md"), os.path.join(STATE, "schema.json")
    if os.path.exists(manual_path) and os.path.exists(schema_path):
        with open(manual_path, encoding="utf-8") as f:
            manual = f.read()
        with open(schema_path, encoding="utf-8") as f:
            schema = json.load(f)
        v = versions(manual, schema)
        print(f"baseline: manual v{v[0]} ({manual.count(chr(10))} lines), schema {v[1]}, saved "
              f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(os.path.getmtime(manual_path)))}")
    else:
        print("baseline: none yet")
    if os.path.exists(LOG):
        with open(LOG, encoding="utf-8") as f:
            print("".join(f.readlines()[-8:]), end="")


if __name__ == "__main__":
    if "--status" in sys.argv:
        status()
    else:
        print(run("--dry-run" in sys.argv))
