"""Checks the buy-vs-rent math against numbers worked out by hand.

    python3 -m unittest discover tests -v
"""
import json
import os
import unittest

from rentvsbuy.model import (Assumptions, BigTicketItem, BuyInputs, RentInputs, _big_item_schedule,
                             amortization_schedule, monthly_payment, simulate)
from rentvsbuy.report import build_report

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def bare_buy(**kw):
    """A home with every extra cost switched off, so each test can turn on just one thing."""
    base = dict(price=100_000, down_payment_pct=1.0, interest_rate=0.0, closing_cost_pct=0.0, pmi_rate=0.0,
                property_tax_rate=0.0, home_insurance_annual=0.0, insurance_growth=0.0,
                regular_maintenance_pct=0.0, appreciation=0.0, selling_cost_pct=0.0, pre_sale_prep_pct=0.0,
                months_on_market=0.0)
    base.update(kw)
    return BuyInputs(**base)


def bare_rent(**kw):
    base = dict(monthly_rent=0.0, annual_increase=0.0, renters_insurance_annual=0.0,
                security_deposit_months=0.0, early_termination_months=0.0)
    base.update(kw)
    return RentInputs(**base)


def bare_a(**kw):
    base = dict(years=1, investment_return=0.0, inflation=0.0, marginal_tax_rate=0.0, capital_gains_rate=0.0)
    base.update(kw)
    return Assumptions(**base)


class Mortgage(unittest.TestCase):
    def test_payment_matches_published_value(self):
        # $300,000 at 6% for 30 years is $1,798.65/mo (any mortgage calculator)
        self.assertAlmostEqual(monthly_payment(300_000, 0.06, 30), 1798.65, places=2)
        # $200,000 at 7.25% for 15 years is $1,825.73/mo
        self.assertAlmostEqual(monthly_payment(200_000, 0.0725, 15), 1825.73, places=2)

    def test_zero_rate_and_zero_loan(self):
        self.assertAlmostEqual(monthly_payment(120_000, 0.0, 10), 1000.0)
        self.assertEqual(monthly_payment(0, 0.06, 30), 0.0)

    def test_amortization_pays_off_exactly(self):
        rows = amortization_schedule(300_000, 0.06, 30)
        self.assertEqual(len(rows), 360)
        self.assertAlmostEqual(rows[-1]["balance"], 0.0, places=4)
        self.assertAlmostEqual(sum(r["principal"] for r in rows), 300_000, places=2)
        # first month: interest = 300,000 * 0.5% = 1,500
        self.assertAlmostEqual(rows[0]["interest"], 1500.0, places=2)

    def test_simulated_balance_matches_schedule(self):
        buy = bare_buy(price=400_000, down_payment_pct=0.2, interest_rate=0.065)
        res = simulate(buy, bare_rent(), bare_a(years=5))
        sched = amortization_schedule(320_000, 0.065, 30)
        for row in res.years:
            self.assertAlmostEqual(row.loan_balance, sched[row.year * 12 - 1]["balance"], places=4)

    def test_payment_stops_after_payoff(self):
        buy = bare_buy(price=120_000, down_payment_pct=0.0, interest_rate=0.0, term_years=10)
        res = simulate(buy, bare_rent(), bare_a(years=12))
        paid = [r.buyer_paid_to_date for r in res.years]
        self.assertAlmostEqual(paid[9], 120_000)   # 10 years of $1,000
        self.assertAlmostEqual(paid[11], 120_000)  # nothing more after payoff


class OwningCosts(unittest.TestCase):
    def test_pmi_stops_at_78_percent(self):
        buy = bare_buy(price=100_000, down_payment_pct=0.10, interest_rate=0.0, term_years=10, pmi_rate=0.012)
        # loan 90,000, pays 750/mo; reaches 78,000 after 16 payments, so PMI is charged 16 times
        res = simulate(buy, bare_rent(), bare_a(years=3))
        pmi_total = res.years[-1].buyer_paid_to_date - 36 * 750 - 10_000
        self.assertAlmostEqual(pmi_total, 16 * 90_000 * 0.012 / 12, places=6)

    def test_no_pmi_with_20_percent_down(self):
        buy = bare_buy(price=100_000, down_payment_pct=0.20, interest_rate=0.0, term_years=10, pmi_rate=0.012)
        self.assertEqual(simulate(buy, bare_rent(), bare_a()).first_month_buy["PMI"], 0.0)

    def test_property_tax_and_insurance_first_year(self):
        buy = bare_buy(property_tax_rate=0.012, home_insurance_annual=2400)
        res = simulate(buy, bare_rent(), bare_a())
        self.assertAlmostEqual(res.first_month_buy["property tax"], 100.0)
        self.assertAlmostEqual(res.first_month_buy["home insurance"], 200.0)
        self.assertAlmostEqual(res.years[0].buyer_paid_to_date, 100_000 + 1200 + 2400)

    def test_big_repairs_fall_in_the_right_month(self):
        roof = BigTicketItem("roof", 20_000, lifespan_years=25, current_age_years=20)
        due = _big_item_schedule([roof], 40 * 12, inflation=0.0)
        self.assertEqual(sorted(due), [60, 360])          # 5 years from now, then every 25 years
        old = BigTicketItem("hvac", 10_000, lifespan_years=15, current_age_years=30)
        self.assertEqual(sorted(_big_item_schedule([old], 24, 0.0)), [1])  # overdue -> right away

    def test_big_repair_cost_grows_with_inflation(self):
        roof = BigTicketItem("roof", 10_000, lifespan_years=20, current_age_years=18)
        (name, cost), = _big_item_schedule([roof], 60, inflation=0.03)[24]
        self.assertAlmostEqual(cost, 10_000 * 1.03 ** (23 / 12))


class Selling(unittest.TestCase):
    def test_sale_proceeds_by_hand(self):
        # $100k cash purchase, 5% growth a year, 6% agent + 1% prep, sell after 3 years
        buy = bare_buy(appreciation=0.05, selling_cost_pct=0.06, pre_sale_prep_pct=0.01)
        res = simulate(buy, bare_rent(), bare_a(years=3))
        value = 100_000 * 1.05 ** 3
        self.assertAlmostEqual(res.final.home_value, value, places=4)
        self.assertAlmostEqual(res.final.sale_proceeds, value * 0.93, places=4)

    def test_months_on_market_carrying_cost(self):
        buy = bare_buy(price=120_000, down_payment_pct=0.0, interest_rate=0.06, term_years=10,
                       months_on_market=2, property_tax_rate=0.01)
        res = simulate(buy, bare_rent(), bare_a(years=1))
        bal = res.final.loan_balance
        # 2 more months of interest + $100/mo tax; the principal part of those payments is not lost
        self.assertAlmostEqual(res.final.sale_proceeds, 120_000 - bal - 2 * (bal * 0.005 + 100), places=4)

    def test_no_mortgage_carrying_cost_after_payoff(self):
        buy = bare_buy(price=120_000, down_payment_pct=0.0, term_years=10, months_on_market=2)
        res = simulate(buy, bare_rent(), bare_a(years=12))
        self.assertAlmostEqual(res.final.sale_proceeds, 120_000, places=4)

    def test_home_sale_tax_exclusion_needs_two_years(self):
        buy = bare_buy(price=200_000, appreciation=1.0)   # doubles every year, to force a big gain
        a1 = bare_a(years=1, capital_gains_rate=0.15)
        r1 = simulate(buy, bare_rent(), a1).final
        # value 400k after 1 year, gain 200k, all of it taxed (owned less than 2 years)
        self.assertAlmostEqual(r1.sale_proceeds, 400_000 - 200_000 * 0.15, places=2)
        r2 = simulate(buy, bare_rent(), bare_a(years=2, capital_gains_rate=0.15)).final
        # value 800k, gain 600k, first 250k tax-free for a single filer
        self.assertAlmostEqual(r2.sale_proceeds, 800_000 - (600_000 - 250_000) * 0.15, places=2)


class Renting(unittest.TestCase):
    def test_rent_goes_up_once_a_year(self):
        res = simulate(bare_buy(), bare_rent(monthly_rent=2000, annual_increase=0.05), bare_a(years=2))
        self.assertAlmostEqual(res.years[0].renter_paid_to_date, 24_000)
        self.assertAlmostEqual(res.years[1].renter_paid_to_date, 24_000 + 25_200)

    def test_rent_increase_with_longer_or_shorter_lease(self):
        # a 24-month lease renews once in 4 years, so rent then is 2 years of 5% growth
        res = simulate(bare_buy(), bare_rent(monthly_rent=1000, annual_increase=0.05, lease_term_months=24),
                       bare_a(years=4))
        self.assertAlmostEqual(res.final.renter_paid_to_date, 24_000 + 24 * 1000 * 1.05 ** 2, places=4)
        # a 6-month lease should not mean 5% every 6 months
        res = simulate(bare_buy(), bare_rent(monthly_rent=1000, annual_increase=0.05, lease_term_months=6),
                       bare_a(years=1))
        self.assertAlmostEqual(res.final.renter_paid_to_date, 6000 + 6000 * 1.05 ** 0.5, places=4)

    def test_lease_break_penalty(self):
        rent = bare_rent(monthly_rent=2000, early_termination_months=2, security_deposit_months=1)
        res = simulate(bare_buy(price=0, down_payment_pct=0), rent, bare_a(years=1.5))
        # leaving 6 months into a lease: 2 months' penalty, deposit comes back
        self.assertAlmostEqual(res.final.renter_net_worth, 0 + 2000 - 2 * 2000, places=4)
        on_time = simulate(bare_buy(price=0, down_payment_pct=0), rent, bare_a(years=2)).final
        self.assertAlmostEqual(on_time.renter_net_worth, 2000, places=4)


class Investing(unittest.TestCase):
    def test_even_case_is_a_tie(self):
        res = simulate(bare_buy(), bare_rent(), bare_a(years=5))
        self.assertAlmostEqual(res.final.buyer_net_worth, 100_000)
        self.assertAlmostEqual(res.final.renter_net_worth, 100_000)

    def test_renter_invests_the_down_payment(self):
        a = bare_a(years=1, investment_return=0.06, capital_gains_rate=0.15)
        res = simulate(bare_buy(), bare_rent(), a)
        self.assertAlmostEqual(res.final.renter_net_worth, 100_000 + 6_000 * 0.85, places=4)
        self.assertAlmostEqual(res.final.buyer_net_worth, 100_000, places=4)

    def test_renter_invests_the_monthly_difference(self):
        # buyer pays $1,000/mo property tax, renter pays nothing: renter invests $1,000 a month
        buy = bare_buy(price=1_200_000, property_tax_rate=0.01)
        a = bare_a(years=1, investment_return=0.12)
        res = simulate(buy, bare_rent(), a)
        g = 1.12 ** (1 / 12) - 1
        expected = 1_200_000 * 1.12 + sum(1000 * (1 + g) ** (12 - m) for m in range(1, 13))
        self.assertAlmostEqual(res.final.renter_net_worth, expected, places=2)

    def test_buyer_invests_when_owning_is_cheaper(self):
        buy = bare_buy()
        a = bare_a(years=1)
        res = simulate(buy, bare_rent(monthly_rent=500), a)
        self.assertAlmostEqual(res.final.buyer_net_worth, 100_000 + 12 * 500, places=4)
        self.assertAlmostEqual(res.final.renter_net_worth, 100_000, places=4)


class IncomeTax(unittest.TestCase):
    def test_mortgage_interest_deduction_first_year(self):
        buy = bare_buy(price=1_000_000, down_payment_pct=0.2, interest_rate=0.06, property_tax_rate=0.01)
        a = bare_a(years=1, marginal_tax_rate=0.24)
        res = simulate(buy, bare_rent(), a)
        interest = sum(r["interest"] for r in amortization_schedule(800_000, 0.06, 30)[:12])
        itemized = interest * 750_000 / 800_000 + 10_000          # interest on the first $750k + property tax
        benefit = (itemized - 16_100) * 0.24
        expected_paid = 200_000 + 12 * monthly_payment(800_000, 0.06, 30) + 10_000 - benefit
        self.assertAlmostEqual(res.final.buyer_paid_to_date, expected_paid, places=4)

    def test_no_benefit_below_standard_deduction(self):
        buy = bare_buy(price=200_000, down_payment_pct=0.2, interest_rate=0.03, property_tax_rate=0.005)
        res = simulate(buy, bare_rent(), bare_a(years=1, marginal_tax_rate=0.24, married=True))
        expected = 40_000 + 12 * monthly_payment(160_000, 0.03, 30) + 1000
        self.assertAlmostEqual(res.final.buyer_paid_to_date, expected, places=4)


class Report(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "scenarios", "example.json")) as f:
            self.sc = json.load(f)

    def test_partial_year_stay(self):
        rep = build_report(self.sc, years=7.5)
        self.assertEqual([r["year"] for r in rep["details"][0]["years"]], list(range(1, 9)))

    def test_house_totals_add_up(self):
        rep = build_report(self.sc)
        months = round(rep["years"] * 12)
        for h in rep["homes"]:
            self.assertAlmostEqual(h["net_cost"], h["total_paid"] - h["cash_back"], places=4)
            self.assertAlmostEqual(h["per_month"], h["net_cost"] / months, places=4)
        costs = [h["net_cost"] for h in rep["homes"]]
        self.assertEqual(costs, sorted(costs))

    def test_closing_costs_shown_and_counted(self):
        rep = build_report(self.sc)
        bd = self.sc["buy_defaults"]
        for d in rep["details"]:
            self.assertAlmostEqual(d["closing_costs"], d["price"] * bd["closing_cost_pct"])
            self.assertAlmostEqual(d["down_payment"] + d["closing_costs"], d["upfront_buy"])
            sale_value = d["years"][-1]["home_value"]
            self.assertAlmostEqual(d["selling_costs"],
                                   sale_value * (bd["selling_cost_pct"] + bd["pre_sale_prep_pct"]))
        for h in rep["homes"]:
            self.assertAlmostEqual(h["closing_costs"], h["price"] * bd["closing_cost_pct"])

    def test_faster_growth_helps_buying(self):
        for d in build_report(self.sc)["details"]:
            g = d["growth_cases"]
            self.assertLess(g["slower"]["buy_advantage"], d["buy_advantage"])
            self.assertGreater(g["faster"]["buy_advantage"], d["buy_advantage"])

    def test_every_pairing_is_listed(self):
        rep = build_report(self.sc)
        self.assertEqual(len(rep["combos"]), len(self.sc["for_sale"]) * len(self.sc["for_rent"]))

    def test_houses_only_mode(self):
        rep = build_report(dict(self.sc, for_rent=[]))
        self.assertEqual(rep["combos"], [])
        self.assertIsNone(rep["details"][0]["verdict"])

    def test_bad_inputs_give_clear_errors(self):
        with self.assertRaises(ValueError):
            build_report(dict(self.sc, for_sale=[]))
        for sec, key, v in (("buy_defaults", "term_years", 0), ("buy_defaults", "down_payment_pct", 1.5),
                            ("rent_defaults", "lease_term_months", 0)):
            sc = json.loads(json.dumps(self.sc))
            sc.setdefault(sec, {})[key] = v
            with self.assertRaises(ValueError):
                build_report(sc)


if __name__ == "__main__":
    unittest.main()
