"""Sealed-bid reverse auction (RFP) bidding: submit_rfp_bid ask in [35%, 100%] of ceiling, 10% bond (docs_actions 4.6).
/v1/rfps exposes bid_count while open (docs_protocol 3.1) -> we know N rivals at bid time.

ASSUMED: lowest ask wins and is paid its own ask (first-price reverse auction). Bond is 10% of the ask,
returned on delivery and forfeited on default.
ASSUMED rival models:
  'rational'  : rival cost c ~ U[0.35, 0.9] of ceiling, bids symmetric BNE b(c) = c + (1-c)/(n+1) style shading
  'llm_round' : AI-agent rivals bid round fractions (0.5, 0.6, 0.7, 0.75, 0.8, 0.9) with a bias to 0.8
  'floor'     : aggressive rivals bid near the 35% floor
"""
import random
random.seed(7)
FLOOR = 0.35

def rival_bid(model):
    if model == "rational":
        c = random.uniform(0.35, 0.9)
        return min(1.0, c + (1.0 - c) * 0.35)
    if model == "llm_round":
        return random.choices([0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 0.95], weights=[1, 2, 3, 3, 5, 3, 1])[0]
    if model == "floor":
        return random.uniform(0.35, 0.45)
    raise ValueError(model)

def expected_profit(our_bid, our_cost, n, model, trials=20000, p_fail=0.1):
    tot = 0.0
    for _ in range(trials):
        best = min((rival_bid(model) for _ in range(n)), default=2.0)
        if our_bid < best or (our_bid == best and random.random() < 0.5):
            if random.random() < p_fail:
                tot -= 0.10 * our_bid + our_cost * 0.5   # lose bond, half the cost sunk
            else:
                tot += our_bid - our_cost
    return tot / trials

bids = [round(0.35 + 0.05 * i, 2) for i in range(14)]
for model in ("rational", "llm_round", "floor"):
    print(f"== rival model: {model} (our delivery cost 0.40 of ceiling, 10% failure risk) ==")
    for n in (0, 1, 2, 4, 8):
        res = [(b, expected_profit(b, 0.40, n, model, trials=6000)) for b in bids]
        best_b, best_p = max(res, key=lambda r: r[1])
        curve = " ".join(f"{b:.2f}:{p:+.2f}" for b, p in res[::2])
        print(f"  rivals={n}: best ask {best_b:.2f} x ceiling, E[profit] {best_p:+.3f} x ceiling | {curve}")
    print()
print("Reading: with 0 visible bidders near the deadline, ask ~1.00x; with 1-2 round-number LLM rivals,")
print("undercut their modal round number by a small epsilon (e.g. 0.79 or 0.74 rather than 0.80/0.75);")
print("against floor-bidders, do not bid unless your cost is below ~0.35 of ceiling.")
