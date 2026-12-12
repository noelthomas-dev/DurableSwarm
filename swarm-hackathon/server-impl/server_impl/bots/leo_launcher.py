"""LEO launcher bot ("Equator Lift Co", Kourou): flies the starter lifter to leo_equatorial with the
example ascent script, publishes a launch_rideshare listing, and rebuilds a lifter when cash allows.
Strategy is INVENTED (practice opponent)."""

from __future__ import annotations

from ..physics.launch_geometry import evaluate_earth_azimuth
from .base import Bot, script

TARGET = "leo_equatorial"


class LeoLauncherBot(Bot):
    name = "Equator Lift Co (bot)"
    home = "earth_kourou"
    period = 1

    def act(self) -> None:
        w, co, st = self.world, self.co, self.state
        sp = w.spaceports[co.home_spaceport_id]
        if "setup" not in st:
            st["setup"] = w.tick
            self.submit([
                {"kind": "upload_flight_software", "name": "ascent_leo", "phase": "ascent", "source": script("ascent_leo.py")},
                {"kind": "publish_service_listing", "service_kind": "launch_rideshare", "node_id": co.home_spaceport_id,
                 "destination_node": TARGET, "unit_price": 95_000.0, "capacity": 4.0,
                 "description": "Rideshare to leo_equatorial on Starter Lifter Mk-I, $95k/t, 4 t per flight"},
            ], key=f"leo-setup-{w.tick}")
            return
        # pick an idle lifter on the pad
        pads = [a for a in co.assemblies.values() if a.node_id == co.home_spaceport_id and not a.in_transit
                and a.blueprint_id == "bp_starter_lifter_mk1"]
        if not pads:
            if co.cash > 2_600_000 and st.get("built_at", -99) < w.tick - 3:
                st["built_at"] = w.tick
                self.submit([{"kind": "build_assembly", "blueprint_id": "bp_starter_lifter_mk1", "node_id": "earth",
                              "label": f"Lifter-{w.tick}"}], key=f"leo-build-{w.tick}")
            return
        a = pads[0]
        tank_s1 = a.tanks[0].loaded if a.tanks else {}
        if tank_s1.get("lch4", 0.0) < 80.0 and st.get("fuel_at", -99) < w.tick - 3:
            st["fuel_at"] = w.tick
            self.submit([
                {"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 415.0},
                {"kind": "spot_trade", "node_id": "earth", "commodity": "lch4", "delta_tonnes": 91.0},
                {"kind": "spot_trade", "node_id": "earth", "commodity": "lh2", "delta_tonnes": 16.0},
                {"kind": "refuel_assembly", "assembly_id": a.assembly_id, "lox_tonnes": 415.0, "lch4_tonnes": 91.0,
                 "lh2_tonnes": 16.0},
                {"kind": "bind_flight_software", "assembly_id": a.assembly_id, "phase": "ascent", "program_id": "ascent_leo"},
            ], key=f"leo-fuel-{a.assembly_id}-{w.tick}")
            return
        if "ascent" not in a.flight_software:
            return
        wx = w.weather.get(co.home_spaceport_id, {})
        if wx.get("clearance") != "clear" or st.get("launch_at", -99) >= w.tick - 4:
            return
        node = w.nodes[TARGET]
        az, _, _ = evaluate_earth_azimuth(sp["lat_deg"], sp["min_azimuth_deg"], sp["max_azimuth_deg"],
                                          float(node["inclination_deg"]), 7668.0)
        st["launch_at"] = w.tick
        self.submit([{"kind": "launch_transit", "assembly_id": a.assembly_id, "destination_node": TARGET,
                      "launch_azimuth_deg": float(az)}], key=f"leo-launch-{a.assembly_id}-{w.tick}")
