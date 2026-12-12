"""RFP bidder bot ("Sealed Bid Systems", Baikonur): bids 62-80% of ceiling on every open orbital_delivery
RFP to a LEO-class shell and, when awarded, fuels its starter lifter and flies to the target node to deliver.
It does not bid on RFPs it cannot physically fulfil. Strategy INVENTED."""

from __future__ import annotations

import zlib

from ..physics.launch_geometry import evaluate_earth_azimuth
from .base import Bot, script

LEO_NODES = ("leo_return", "leo_equatorial", "sso_polar", "leo_freeflyer")


class RfpBidderBot(Bot):
    name = "Sealed Bid Systems (bot)"
    home = "earth_baikonur"
    period = 1

    def act(self) -> None:
        w, co, st = self.world, self.co, self.state
        if "setup" not in st:
            st["setup"] = w.tick
            self.submit([{"kind": "upload_flight_software", "name": "ascent_leo", "phase": "ascent",
                          "source": script("ascent_leo.py")}], key="rfp-setup")
            return
        acts = []
        busy = any(r["status"] == "awarded" and r.get("winner_company_id") == co.company_id for r in w.rfps.values())
        for r in w.rfps.values():
            if r["status"] == "open" and co.company_id not in r["bids"] and r["kind"] == "orbital_delivery" \
                    and r["node_id"] in LEO_NODES and not busy and w.tick < r["bid_deadline_tick"] - 1:
                frac = 0.62 + 0.18 * ((zlib.crc32(r["rfp_id"].encode()) % 100) / 100.0)
                acts.append({"kind": "submit_rfp_bid", "rfp_id": r["rfp_id"], "ask_payout": round(r["ceiling_usd"] * frac, 2)})
                busy = True
        target = next((r for r in w.rfps.values() if r["status"] == "awarded" and r.get("winner_company_id") == co.company_id), None)
        if target:
            self._deliver(target, acts)
        if acts:
            self.submit(acts, key=f"rfp-{w.tick}")

    def _deliver(self, r: dict, acts: list) -> None:
        w, co, st = self.world, self.co, self.state
        sp = w.spaceports[co.home_spaceport_id]
        lifters = [a for a in co.assemblies.values() if a.node_id == co.home_spaceport_id and not a.in_transit
                   and a.blueprint_id == "bp_starter_lifter_mk1"]
        if not lifters:
            if co.cash > 2_200_000 and st.get("built_at", -99) < w.tick - 3:
                st["built_at"] = w.tick
                acts.append({"kind": "build_assembly", "blueprint_id": "bp_starter_lifter_mk1", "node_id": "earth"})
            return
        a = lifters[0]
        if a.tanks and a.tanks[0].loaded.get("lch4", 0.0) < 80.0:
            if st.get("fuel_at", -99) < w.tick - 3:
                st["fuel_at"] = w.tick
                acts.extend([
                    {"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 415.0},
                    {"kind": "spot_trade", "node_id": "earth", "commodity": "lch4", "delta_tonnes": 91.0},
                    {"kind": "spot_trade", "node_id": "earth", "commodity": "lh2", "delta_tonnes": 16.0},
                    {"kind": "refuel_assembly", "assembly_id": a.assembly_id, "lox_tonnes": 415.0, "lch4_tonnes": 91.0, "lh2_tonnes": 16.0},
                    {"kind": "bind_flight_software", "assembly_id": a.assembly_id, "phase": "ascent", "program_id": "ascent_leo"},
                ])
            return
        if w.weather.get(co.home_spaceport_id, {}).get("clearance") != "clear" or st.get("launch_at", -99) >= w.tick - 4:
            return
        node = w.nodes[r["node_id"]]
        az, _, _ = evaluate_earth_azimuth(sp["lat_deg"], sp["min_azimuth_deg"], sp["max_azimuth_deg"],
                                          float(node["inclination_deg"]), 7668.0)
        st["launch_at"] = w.tick
        acts.append({"kind": "launch_transit", "assembly_id": a.assembly_id, "destination_node": r["node_id"],
                     "launch_azimuth_deg": float(az)})
