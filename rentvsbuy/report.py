"""Turn a scenario into a JSON-friendly report (used by the website)."""
from dataclasses import asdict, replace
from typing import Dict, Optional

from .compare import (build_assumptions, build_buy, build_rent, closest_rental, load_scenario,
                      run_all)
from .model import RentInputs, simulate


def verdict(adv: float, price: float) -> str:
    if abs(adv) < 0.02 * price:
        return "CLOSE CALL"
    return "BUY" if adv > 0 else "RENT"


def _rows(res):
    return [dict(asdict(r), buy_advantage=r.buy_advantage) for r in res.years]


GROWTH_STEP = 0.01   # "slower" / "faster" cases move price growth and rent growth by 1 point


def growth_cases(buy, rent, a):
    """Same pairing with slower and faster home-price and rent growth."""
    out = {}
    for name, d in (("slower", -GROWTH_STEP), ("faster", GROWTH_STEP)):
        res = simulate(replace(buy, appreciation=buy.appreciation + d),
                       replace(rent, annual_increase=max(0.0, rent.annual_increase + d)), a)
        out[name] = {"buy_advantage": res.final.buy_advantage, "break_even_year": res.break_even_year,
                     "verdict": verdict(res.final.buy_advantage, buy.price),
                     "appreciation": buy.appreciation + d,
                     "rent_increase": max(0.0, rent.annual_increase + d)}
    return out


def check_inputs(buy, rent) -> None:
    """Stop with a plain message on values the math can't handle."""
    if not 0 <= buy.down_payment_pct <= 1:
        raise ValueError("Down payment must be between 0% and 100%.")
    if buy.term_years < 1:
        raise ValueError("Loan term must be at least 1 year.")
    if rent is not None and rent.lease_term_months < 1:
        raise ValueError("Lease length must be at least 1 month.")


def build_report(sc: Dict, years: Optional[float] = None) -> Dict:
    if not sc.get("for_sale"):
        raise ValueError("Add at least one home for sale.")
    sc = dict(sc, for_rent=sc.get("for_rent") or [])
    has_rentals = bool(sc["for_rent"])
    a = build_assumptions(sc, years)
    months = max(1, round(a.years * 12))
    warnings = [f"Fewer than 2 {'homes for sale' if k == 'for_sale' else 'rentals'} — "
                f"add another comparable listing for a fairer read."
                for k in ("for_sale", "for_rent") if len(sc[k]) < 2 and (k == "for_sale" or has_rentals)]

    for sale in sc["for_sale"]:
        check_inputs(build_buy(sc, sale), None)
    for rental in sc["for_rent"]:
        check_inputs(build_buy(sc, sc["for_sale"][0]), build_rent(sc, rental))

    combos = []
    for sale, rental, res in (run_all(sc, years) if has_rentals else []):
        f = res.final
        combos.append({"home": sale["address"], "rental": rental["address"],
                       "buyer_net_worth": f.buyer_net_worth, "renter_net_worth": f.renter_net_worth,
                       "buy_advantage": f.buy_advantage, "break_even_year": res.break_even_year,
                       "verdict": verdict(f.buy_advantage, sale["price"])})

    homes, details = [], []
    for sale in sc["for_sale"]:
        rental = closest_rental(sale, sc["for_rent"]) if has_rentals else None
        buy = build_buy(sc, sale)
        rent = build_rent(sc, rental) if rental else RentInputs(monthly_rent=0)
        res = simulate(buy, rent, a)
        f = res.final
        net_cost = f.buyer_paid_to_date - f.sale_proceeds
        sqft = sale.get("sqft") or 0
        homes.append({"home": sale["address"], "price": sale["price"],
                      "price_per_sqft": sale["price"] / sqft if sqft else None,
                      "cash_in": res.upfront_buy, "closing_costs": sale["price"] * buy.closing_cost_pct,
                      "selling_costs": f.home_value * (buy.selling_cost_pct + buy.pre_sale_prep_pct),
                      "month1": sum(res.first_month_buy.values()),
                      "big_repairs": sum(e["cost"] for e in res.big_item_events),
                      "total_paid": f.buyer_paid_to_date, "cash_back": f.sale_proceeds,
                      "net_cost": net_cost, "per_month": net_cost / months})
        details.append({
            "home": sale["address"], "rental": rental["address"] if rental else None,
            "price": sale["price"], "rent": rental["monthly_rent"] if rental else None, "monthly_payment": res.monthly_payment,
            "interest_rate": buy.interest_rate, "term_years": buy.term_years,
            "upfront_buy": res.upfront_buy, "upfront_rent": res.upfront_rent,
            "down_payment": sale["price"] * buy.down_payment_pct, "down_payment_pct": buy.down_payment_pct,
            "closing_costs": sale["price"] * buy.closing_cost_pct, "closing_cost_pct": buy.closing_cost_pct,
            "selling_costs": f.home_value * (buy.selling_cost_pct + buy.pre_sale_prep_pct),
            "selling_cost_pct": buy.selling_cost_pct + buy.pre_sale_prep_pct,
            "first_month_buy": {k: v for k, v in res.first_month_buy.items() if v},
            "first_month_rent": res.first_month_rent,
            "big_repairs": [dict(e, year=(e["month"] - 1) // 12 + 1) for e in res.big_item_events],
            "years": _rows(res), "break_even_year": res.break_even_year,
            "verdict": verdict(f.buy_advantage, sale["price"]) if rental else None,
            "buy_advantage": f.buy_advantage if rental else None,
            "growth_cases": growth_cases(buy, rent, a) if rental else None,
            "appreciation": buy.appreciation, "rent_increase": rent.annual_increase if rental else None,
        })
    homes.sort(key=lambda h: h["net_cost"])
    return {"zip": sc.get("zip"), "years": a.years, "investment_return": a.investment_return,
            "warnings": warnings, "combos": combos, "homes": homes, "details": details}


if __name__ == "__main__":
    import json
    import sys
    print(json.dumps(build_report(load_scenario(sys.argv[1])), indent=1)[:2000])
