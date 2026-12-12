"""Pad landlord bot ("Equatorial Pads Ltd", Alcantara): builds a second pad with a dish at Kourou, opens
both pads to the public with a launch fee, advertises tariffs on /v1/comms every 50 ticks, and lists a
propellant commodity_supply service. Strategy INVENTED."""

from __future__ import annotations

from .base import Bot

LAUNCH_FEE = 120_000.0


class PadLandlordBot(Bot):
    name = "Equatorial Pads Ltd (bot)"
    home = "earth_alcantara"
    period = 1

    def act(self) -> None:
        w, co, st = self.world, self.co, self.state
        if "built" not in st:
            st["built"] = w.tick
            self.submit([
                {"kind": "build_earth_pad", "spaceport_id": "earth_kourou", "with_ground_dish": True},
                {"kind": "set_earth_pad_tariff", "spaceport_id": co.home_spaceport_id, "public_access": True,
                 "launch_fee_usd": LAUNCH_FEE, "dish_peering_fee_usd": 2_500.0},
                {"kind": "publish_service_listing", "service_kind": "commodity_supply", "node_id": co.home_spaceport_id,
                 "unit_price": 260.0, "capacity": 400.0, "description": "LOX at Alcantara, delivered to your pad inventory"},
            ], key="landlord-setup")
            return
        if not st.get("kourou_tariff") and any(p.spaceport_id == "earth_kourou" and p.operational_tick <= w.tick for p in co.pads.values()):
            st["kourou_tariff"] = w.tick
            self.submit([{"kind": "set_earth_pad_tariff", "spaceport_id": "earth_kourou", "public_access": True,
                          "launch_fee_usd": LAUNCH_FEE * 1.25, "dish_peering_fee_usd": 2_500.0}], key="landlord-kourou")
        if w.tick % 50 == 5:
            self.submit([{"kind": "send_comms", "topic": "pad_tariffs",
                          "body": f"Public equatorial pads: Alcantara ${LAUNCH_FEE:,.0f}/launch, Kourou ${LAUNCH_FEE * 1.25:,.0f}/launch. "
                                  "Set max_auto_pad_fee via set_peering_policy."}], key=f"landlord-ad-{w.tick}")
