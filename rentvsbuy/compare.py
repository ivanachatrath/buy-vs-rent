"""Load a ZIP-code scenario and compare every home for sale against every rental."""
import json
from dataclasses import fields
from typing import Dict, List, Tuple

from .model import Assumptions, BigTicketItem, BuyInputs, RentInputs, Result, simulate


def _pick(cls, data: Dict) -> Dict:
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names}


def load_scenario(path: str) -> Dict:
    with open(path) as f:
        sc = json.load(f)
    for key in ("for_sale", "for_rent"):
        if len(sc.get(key, [])) < 2:
            print(f"WARNING: scenario has fewer than 2 '{key}' listings in ZIP {sc.get('zip')}")
    return sc


def build_buy(sc: Dict, listing: Dict) -> BuyInputs:
    merged = {**sc.get("buy_defaults", {}), **listing}
    ages = listing.get("ages", {})
    items = [BigTicketItem(name=it["name"], cost=it["cost"], lifespan_years=it["lifespan_years"],
                           current_age_years=ages.get(it["name"], it["lifespan_years"] / 2))
             for it in sc.get("big_items", [])]
    return BuyInputs(**_pick(BuyInputs, merged), big_items=items)


def build_rent(sc: Dict, listing: Dict) -> RentInputs:
    return RentInputs(**_pick(RentInputs, {**sc.get("rent_defaults", {}), **listing}))


def build_assumptions(sc: Dict, years=None) -> Assumptions:
    a = Assumptions(**_pick(Assumptions, sc.get("assumptions", {})))
    if years is not None:
        a.years = years
    return a


def closest_rental(sale: Dict, rentals: List[Dict]) -> Dict:
    """Most similar rental: same bedrooms first, then nearest square footage."""
    def n(d, k):
        return d.get(k) or 0
    return min(rentals, key=lambda r: (abs(n(r, "beds") - n(sale, "beds")),
                                       abs(n(r, "sqft") - n(sale, "sqft"))))


def run_all(sc: Dict, years=None) -> List[Tuple[Dict, Dict, Result]]:
    a = build_assumptions(sc, years)
    out = []
    for sale in sc["for_sale"]:
        for rental in sc["for_rent"]:
            out.append((sale, rental, simulate(build_buy(sc, sale), build_rent(sc, rental), a)))
    return out
