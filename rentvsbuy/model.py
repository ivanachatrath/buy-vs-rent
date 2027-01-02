"""Buy-vs-rent model: month-by-month simulation of owning vs renting.

All money is nominal dollars. Rates are decimals (0.065 = 6.5%).
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional


# ---------------------------------------------------------------- inputs

@dataclass
class BigTicketItem:
    """A large, infrequent replacement (roof, HVAC, water heater...)."""
    name: str
    cost: float                 # replacement cost in today's dollars
    lifespan_years: float
    current_age_years: float


@dataclass
class BuyInputs:
    price: float
    down_payment_pct: float = 0.20
    interest_rate: float = 0.0625
    term_years: int = 30
    closing_cost_pct: float = 0.03          # lender + title fees when buying
    pmi_rate: float = 0.006                 # annual, of loan, while loan > 78% of price
    property_tax_rate: float = 0.011        # annual, of assessed value
    assessment_growth_cap: Optional[float] = None  # e.g. 0.02 in California
    home_insurance_annual: float = 1800.0
    insurance_growth: float = 0.05
    hoa_monthly: float = 0.0
    regular_maintenance_pct: float = 0.01   # annual, of home value (small repairs)
    yard_work_monthly: float = 0.0
    utilities_extra_monthly: float = 0.0    # extra utilities vs. renting
    big_items: List[BigTicketItem] = field(default_factory=list)
    appreciation: float = 0.035
    # leaving the property
    selling_cost_pct: float = 0.06          # agent commissions + transfer tax
    pre_sale_prep_pct: float = 0.01         # repairs/staging/cleaning before listing
    months_on_market: float = 2.0           # carrying costs after you move out


@dataclass
class RentInputs:
    monthly_rent: float
    annual_increase: float = 0.04
    renters_insurance_annual: float = 200.0
    security_deposit_months: float = 1.0
    broker_fee: float = 0.0
    lease_term_months: int = 12
    early_termination_months: float = 2.0   # penalty (months of rent) to break a lease


@dataclass
class Assumptions:
    years: float = 7
    investment_return: float = 0.06         # what money not spent on housing earns
    inflation: float = 0.03                 # grows maintenance, HOA, yard work, repairs
    marginal_tax_rate: float = 0.24
    married: bool = False
    state_income_tax_annual: float = 0.0    # counts toward SALT if itemizing
    capital_gains_rate: float = 0.15
    standard_deduction_single: float = 16100.0
    standard_deduction_married: float = 32200.0
    salt_cap: float = 40000.0
    mortgage_interest_debt_cap: float = 750000.0


# ---------------------------------------------------------------- mortgage

def monthly_payment(loan: float, annual_rate: float, term_years: int) -> float:
    n = term_years * 12
    r = annual_rate / 12
    if loan <= 0:
        return 0.0
    if r == 0:
        return loan / n
    return loan * r / (1 - (1 + r) ** -n)


def amortization_schedule(loan: float, annual_rate: float, term_years: int) -> List[Dict]:
    pmt = monthly_payment(loan, annual_rate, term_years)
    r = annual_rate / 12
    balance = loan
    rows = []
    for m in range(1, term_years * 12 + 1):
        interest = balance * r
        principal = min(pmt - interest, balance)
        balance -= principal
        rows.append({"month": m, "payment": interest + principal, "interest": interest,
                     "principal": principal, "balance": max(balance, 0.0)})
    return rows


# ---------------------------------------------------------------- simulation

@dataclass
class YearRow:
    year: int
    home_value: float
    loan_balance: float
    buyer_paid_to_date: float
    renter_paid_to_date: float
    buyer_net_worth: float      # if you sold at the end of this year
    renter_net_worth: float     # if you moved out at the end of this year
    sale_proceeds: float = 0.0  # cash in hand after selling, paying off loan, taxes, carrying costs

    @property
    def buy_advantage(self) -> float:
        return self.buyer_net_worth - self.renter_net_worth


@dataclass
class Result:
    years: List[YearRow]
    final: YearRow
    monthly_payment: float
    upfront_buy: float
    upfront_rent: float
    first_month_buy: Dict[str, float]
    first_month_rent: Dict[str, float]
    big_item_events: List[Dict]

    @property
    def break_even_year(self) -> Optional[int]:
        for row in self.years:
            if row.buy_advantage >= 0:
                return row.year
        return None


def _big_item_schedule(items: List[BigTicketItem], months: int, inflation: float) -> Dict[int, List]:
    due: Dict[int, List] = {}
    for it in items:
        if it.lifespan_years <= 0:
            continue
        m = max(1, round((it.lifespan_years - it.current_age_years) * 12))
        step = round(it.lifespan_years * 12)
        while m <= months:
            cost = it.cost * (1 + inflation) ** ((m - 1) / 12)
            due.setdefault(m, []).append((it.name, cost))
            m += step
    return due


def simulate(buy: BuyInputs, rent: RentInputs, a: Assumptions) -> Result:
    months = max(1, round(a.years * 12))
    loan_orig = buy.price * (1 - buy.down_payment_pct)
    pmt = monthly_payment(loan_orig, buy.interest_rate, buy.term_years)
    r = buy.interest_rate / 12
    g_invest = (1 + a.investment_return) ** (1 / 12) - 1
    g_home = (1 + buy.appreciation) ** (1 / 12) - 1
    assess_rate = buy.appreciation if buy.assessment_growth_cap is None \
        else min(buy.appreciation, buy.assessment_growth_cap)
    g_assess = (1 + assess_rate) ** (1 / 12) - 1
    std_ded = a.standard_deduction_married if a.married else a.standard_deduction_single
    interest_share = min(1.0, a.mortgage_interest_debt_cap / loan_orig) if loan_orig > 0 else 0
    exclusion = 500000.0 if a.married else 250000.0

    # Both households start with the same cash; each invests what it doesn't spend up front.
    upfront_buy = buy.price * (buy.down_payment_pct + buy.closing_cost_pct)
    deposit = rent.monthly_rent * rent.security_deposit_months
    upfront_rent = deposit + rent.broker_fee
    cash = max(upfront_buy, upfront_rent)
    buyer_port = buyer_basis = cash - upfront_buy
    renter_port = renter_basis = cash - upfront_rent

    big_due = _big_item_schedule(buy.big_items, months, a.inflation)
    big_events: List[Dict] = []
    improvements = 0.0

    balance = loan_orig
    home_value = buy.price
    assessed = buy.price
    buyer_paid = upfront_buy
    renter_paid = upfront_rent
    year_interest = year_prop_tax = 0.0
    rows: List[YearRow] = []
    first_buy: Dict[str, float] = {}
    first_rent: Dict[str, float] = {}

    for m in range(1, months + 1):
        y = (m - 1) // 12
        # --- owning
        pmi = loan_orig * buy.pmi_rate / 12 \
            if buy.down_payment_pct < 0.20 and balance > 0.78 * buy.price else 0.0
        interest = balance * r if balance > 0 else 0.0
        principal = min(pmt - interest, balance) if balance > 0 else 0.0
        balance -= principal
        home_value *= 1 + g_home
        assessed *= 1 + g_assess
        infl = (1 + a.inflation) ** y
        costs = {
            "mortgage (P&I)": interest + principal,
            "PMI": pmi,
            "property tax": assessed * buy.property_tax_rate / 12,
            "home insurance": buy.home_insurance_annual * (1 + buy.insurance_growth) ** y / 12,
            "HOA": buy.hoa_monthly * infl,
            "maintenance": home_value * buy.regular_maintenance_pct / 12,
            "yard work": buy.yard_work_monthly * infl,
            "extra utilities": buy.utilities_extra_monthly * infl,
            "big repairs": 0.0,
        }
        for name, cost in big_due.get(m, []):
            costs["big repairs"] += cost
            improvements += cost
            big_events.append({"month": m, "item": name, "cost": cost})
        year_interest += interest
        year_prop_tax += costs["property tax"]

        # tax benefit of owning, credited at each tax year end (or at the final month)
        if m % 12 == 0 or m == months:
            salt = min(year_prop_tax + a.state_income_tax_annual, a.salt_cap)
            itemized = year_interest * interest_share + salt
            renter_salt = min(a.state_income_tax_annual, a.salt_cap)
            baseline = max(std_ded, renter_salt)
            benefit = max(0.0, itemized - baseline) * a.marginal_tax_rate
            costs["tax savings"] = -benefit
            year_interest = year_prop_tax = 0.0
        buyer_cost = sum(costs.values())

        # --- renting
        # rent changes when a lease renews, by the yearly increase for however long the lease was
        renewals = (m - 1) // rent.lease_term_months
        rent_now = rent.monthly_rent * (1 + rent.annual_increase) ** (renewals * rent.lease_term_months / 12)
        rent_costs = {"rent": rent_now,
                      "renter's insurance": rent.renters_insurance_annual * infl / 12}
        renter_cost = sum(rent_costs.values())

        if m == 1:
            first_buy, first_rent = dict(costs), dict(rent_costs)

        buyer_paid += buyer_cost
        renter_paid += renter_cost

        # --- invest whatever the cheaper option saved this month
        buyer_port *= 1 + g_invest
        renter_port *= 1 + g_invest
        diff = buyer_cost - renter_cost
        if diff > 0:
            renter_port += diff
            renter_basis += diff
        else:
            buyer_port -= diff
            buyer_basis -= diff

        if m % 12 == 0 or m == months:
            # --- cash out: buyer sells
            # While the home is listed, only mortgage interest is a cost: the principal part of
            # those payments comes back at the sale as a smaller loan to pay off.
            carrying = buy.months_on_market * (balance * r + costs["property tax"] + costs["home insurance"]
                                               + costs["HOA"] + costs["PMI"])
            sell_costs = home_value * (buy.selling_cost_pct + buy.pre_sale_prep_pct)
            gain = home_value - sell_costs - (buy.price + improvements)
            excl = exclusion if m >= 24 else 0.0
            cg_home = max(0.0, gain - excl) * a.capital_gains_rate
            proceeds = home_value - sell_costs - balance - cg_home - carrying
            buyer_nw = (proceeds + buyer_port - max(0.0, buyer_port - buyer_basis) * a.capital_gains_rate)
            # --- cash out: renter moves
            into_lease = m % rent.lease_term_months
            penalty = 0.0
            if into_lease:
                penalty = min(rent.lease_term_months - into_lease,
                              rent.early_termination_months) * rent_now
            renter_nw = (renter_port - max(0.0, renter_port - renter_basis) * a.capital_gains_rate
                         + deposit - penalty)
            rows.append(YearRow(year=-(-m // 12), home_value=home_value, loan_balance=balance,
                                buyer_paid_to_date=buyer_paid, renter_paid_to_date=renter_paid,
                                buyer_net_worth=buyer_nw, renter_net_worth=renter_nw,
                                sale_proceeds=proceeds))

    return Result(years=rows, final=rows[-1], monthly_payment=pmt, upfront_buy=upfront_buy,
                  upfront_rent=upfront_rent, first_month_buy=first_buy,
                  first_month_rent=first_rent, big_item_events=big_events)
