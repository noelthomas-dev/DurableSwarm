"""Scripted rival companies (all strategies INVENTED). Disable with BOTS=0.

| Bot | Home | Strategy |
|---|---|---|
| Equator Lift Co | earth_kourou | flies starter lifters to leo_equatorial, lists launch_rideshare |
| Lagrange Liquidity | earth_cape_canaveral | two-sided propellant quotes on Cape/Kourou orderbooks |
| Sealed Bid Systems | earth_baikonur | bids LEO orbital_delivery RFPs and flies to deliver |
| Equatorial Pads Ltd | earth_alcantara | public pads with launch fees, tariff ads on /v1/comms |
"""

from __future__ import annotations

from .leo_launcher import LeoLauncherBot
from .market_maker import MarketMakerBot
from .pad_landlord import PadLandlordBot
from .rfp_bidder import RfpBidderBot

BOT_CLASSES = (LeoLauncherBot, MarketMakerBot, RfpBidderBot, PadLandlordBot)


def spawn_all(world, loop) -> list:
    bots = [cls(world) for cls in BOT_CLASSES]
    for b in bots:
        loop.after_tick.append(b.on_tick)
    return bots
