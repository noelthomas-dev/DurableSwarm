#!/bin/sh
# Re-run every analysis script and rebuild reports/strategy.html. Run from any directory.
set -e
cd "$(dirname "$0")"
mkdir -p out
for s in econ_launch econ_macro econ_nev_credit rfp_auction orderbook_clearing llm_budget timescales nev_trajectories; do
  python3 "$s.py" > "out/$s.txt"
done
python3 build_strategy.py
