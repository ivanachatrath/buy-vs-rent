#!/usr/bin/env python3
"""Buy vs rent for a ZIP code.

    python3 run.py scenarios/example.json
    python3 run.py scenarios/example.json --years 10 --amortization amortization.csv
"""
import argparse
import csv

from rentvsbuy import amortization_schedule
from rentvsbuy.compare import (build_assumptions, build_buy, build_rent, closest_rental,
                               load_scenario, run_all)
from rentvsbuy.model import simulate


def money(x: float) -> str:
    return f"-${-x:,.0f}" if x < 0 else f"${x:,.0f}"


def verdict(adv: float, price: float) -> str:
    if abs(adv) < 0.02 * price:
        return "CLOSE CALL"
    return "BUY" if adv > 0 else "RENT"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("scenario")
    p.add_argument("--years", type=float, help="how long you plan to stay (overrides scenario)")
    p.add_argument("--amortization", metavar="CSV", help="write amortization schedule for the first home")
    args = p.parse_args()

    sc = load_scenario(args.scenario)
    a = build_assumptions(sc, args.years)
    print(f"\nZIP {sc.get('zip')} — staying {a.years:g} years, "
          f"investments earn {a.investment_return:.1%}\n")

    # ---- matrix: every home for sale vs every rental
    print("All combinations (net worth when you leave):")
    print(f"  {'Buy':<18}{'vs Rent':<18}{'Buyer':>12}{'Renter':>12}{'Buy - Rent':>13}"
          f"{'Break-even':>12}  Verdict")
    for sale, rental, res in run_all(sc, args.years):
        f = res.final
        be = f"year {res.break_even_year}" if res.break_even_year else "never*"
        print(f"  {sale['address']:<18}{rental['address']:<18}{money(f.buyer_net_worth):>12}"
              f"{money(f.renter_net_worth):>12}{money(f.buy_advantage):>13}{be:>12}  "
              f"{verdict(f.buy_advantage, sale['price'])}")
    print("  * never = within the years simulated\n")

    # ---- house vs house: ownership cost only (no rental involved)
    homes = []
    for sale in sc["for_sale"]:
        res = simulate(build_buy(sc, sale), build_rent(sc, sc["for_rent"][0]), a)
        f = res.final
        net_cost = f.buyer_paid_to_date - f.sale_proceeds
        months = max(1, round(a.years * 12))
        homes.append((net_cost, sale, res, months))
    homes.sort(key=lambda h: h[0])
    print(f"House vs house — true cost of owning for {a.years:g} years (lower is better):")
    print(f"  {'#':<3}{'Home':<18}{'Price':>11}{'$/sqft':>8}{'Cash in':>11}{'Month 1':>10}"
          f"{'Big repairs':>13}{'Total paid':>12}{'Cash back':>12}{'Net cost':>12}{'Per month':>11}")
    for i, (net_cost, sale, res, months) in enumerate(homes, 1):
        sqft = sale.get("sqft") or 0
        ppsf = money(sale["price"] / sqft) if sqft else "-"
        repairs = sum(e["cost"] for e in res.big_item_events)
        print(f"  {i:<3}{sale['address']:<18}{money(sale['price']):>11}{ppsf:>8}"
              f"{money(res.upfront_buy):>11}{money(sum(res.first_month_buy.values())):>10}"
              f"{money(repairs):>13}{money(res.final.buyer_paid_to_date):>12}"
              f"{money(res.final.sale_proceeds):>12}{money(net_cost):>12}{money(net_cost / months):>11}")
    if len(homes) > 1:
        gap = homes[1][0] - homes[0][0]
        print(f"  -> {homes[0][1]['address']} costs {money(gap)} less to own than "
              f"{homes[1][1]['address']} over {a.years:g} years.")
    print("  Net cost = everything you paid (down payment, closing, mortgage, tax, insurance,\n"
          "  repairs...) minus the cash you get back when you sell.\n")

    # ---- detail: each home vs its most similar rental
    for sale in sc["for_sale"]:
        rental = closest_rental(sale, sc["for_rent"])
        buy, rent = build_buy(sc, sale), build_rent(sc, rental)
        res = simulate(buy, rent, a)
        print("=" * 78)
        print(f"{sale['address']} ({money(sale['price'])}, {sale.get('beds')}bd/{sale.get('sqft')} sqft)"
              f"  vs  {rental['address']} ({money(rental['monthly_rent'])}/mo)")
        print(f"  Cash up front: buy {money(res.upfront_buy)}  |  rent {money(res.upfront_rent)}")
        print(f"  Mortgage P&I: {money(res.monthly_payment)}/mo at {buy.interest_rate:.2%}, "
              f"{buy.term_years} yrs")
        print("  First-month costs:")
        for k, v in res.first_month_buy.items():
            if v:
                print(f"    own  {k:<18}{money(v):>10}")
        print(f"    own  {'TOTAL':<18}{money(sum(res.first_month_buy.values())):>10}")
        for k, v in res.first_month_rent.items():
            print(f"    rent {k:<18}{money(v):>10}")
        print(f"    rent {'TOTAL':<18}{money(sum(res.first_month_rent.values())):>10}")
        if res.big_item_events:
            print("  Big repairs while you own it:")
            for e in res.big_item_events:
                print(f"    year {(e['month'] - 1) // 12 + 1}: {e['item']} {money(e['cost'])}")
        print(f"\n  {'Yr':>3}{'Home value':>13}{'Loan':>12}{'Paid (own)':>13}{'Paid (rent)':>13}"
              f"{'Buyer NW':>12}{'Renter NW':>12}{'Buy-Rent':>12}")
        for r in res.years:
            print(f"  {r.year:>3}{money(r.home_value):>13}{money(r.loan_balance):>12}"
                  f"{money(r.buyer_paid_to_date):>13}{money(r.renter_paid_to_date):>13}"
                  f"{money(r.buyer_net_worth):>12}{money(r.renter_net_worth):>12}"
                  f"{money(r.buy_advantage):>12}")
        be = res.break_even_year
        print(f"\n  Break-even: {'year ' + str(be) if be else 'not within ' + format(a.years, 'g') + ' years'}"
              f"   Verdict at {a.years:g} yrs: {verdict(res.final.buy_advantage, sale['price'])}\n")

    if args.amortization:
        first = build_buy(sc, sc["for_sale"][0])
        rows = amortization_schedule(first.price * (1 - first.down_payment_pct),
                                     first.interest_rate, first.term_years)
        with open(args.amortization, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=rows[0].keys())
            w.writeheader()
            w.writerows({k: round(v, 2) for k, v in r.items()} for r in rows)
        print(f"Amortization schedule for {sc['for_sale'][0]['address']} written to {args.amortization}")


if __name__ == "__main__":
    main()
