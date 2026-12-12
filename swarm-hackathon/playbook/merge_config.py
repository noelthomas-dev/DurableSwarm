#!/usr/bin/env python3
"""Deep-merge TOML files into one controller config (later files win), then validate it with the controller loader.

    python3 playbook/merge_config.py team-sample/config/controller.toml .local/triage/payload.toml [more.toml ...] \
        -o team-sample/config/match.toml

Writes the merged file and prints the effective [launch]/[payload]/[relaunch]/[rfp] sections. Exits non-zero if the
controller would reject the result (unknown key, bad TOML), so a typo never reaches the match.
"""
from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def fmt(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k} = {fmt(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(fmt(x) for x in v) + "]"
    return repr(v) if isinstance(v, float) else str(v)


def dump(d: dict) -> str:
    lines = [f"{k} = {fmt(v)}" for k, v in d.items() if not isinstance(v, dict)]
    for k, v in d.items():
        if isinstance(v, dict):
            lines += ["", f"[{k}]"] + [f"{kk} = {fmt(vv)}" for kk, vv in v.items()]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args(argv)
    merged: dict = {}
    for f in a.files:
        merged = merge(merged, tomllib.loads(Path(f).read_text()))
    text = dump(merged)
    tomllib.loads(text)                               # round-trip check
    out = Path(a.out)
    out.write_text(text)
    sys.path.insert(0, str(ROOT / "team-sample"))
    from controller.config import load               # raises on unknown keys
    cfg = load(str(out))
    print(f"wrote {out}")
    for sec in ("launch", "payload", "relaunch", "rfp", "qualify"):
        print(f"[{sec}]", getattr(cfg, sec))


if __name__ == "__main__":
    main()
