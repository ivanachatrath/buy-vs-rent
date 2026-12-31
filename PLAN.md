# Buy vs Rent Analyzer — Project Plan

Goal: given a ZIP code, compare **buying** a home vs **renting** a similar one over a chosen
period of time, including every direct and indirect cost, and say which leaves you with more
money at the end (and the year where buying starts to win — the "break-even" year).

Build order: **1. the model (done first, in this folder) → 2. data connectors → 3. website.**

---

## 1. Components

```
 ┌────────────────┐   ┌──────────────────┐   ┌─────────────────┐   ┌───────────────┐
 │ Data sources   │──▶│ Scenario (JSON)  │──▶│ Model engine    │──▶│ Output        │
 │ listings, rates│   │ ZIP, 2+ homes for│   │ month-by-month  │   │ tables, break-│
 │ taxes, rents   │   │ sale, 2+ rentals │   │ simulation      │   │ even, verdict │
 └────────────────┘   └──────────────────┘   └─────────────────┘   └───────────────┘
```

| Component | What it does | Where |
|---|---|---|
| Inputs / scenario | ZIP, assumptions, area defaults, comparable listings | `scenarios/*.json` |
| Mortgage + amortization | Monthly payment, interest vs principal, balance, PMI | `rentvsbuy/model.py` |
| Ownership costs | Property tax, insurance, HOA, regular maintenance, yard work, big-ticket replacements (roof, HVAC, water heater, appliances) | `rentvsbuy/model.py` |
| Renting costs | Rent with yearly increases, renter's insurance, deposit, broker fee, lease-break penalty | `rentvsbuy/model.py` |
| Leaving the property | Selling costs (agent + transfer tax), pre-sale repairs, carrying costs while the house is on the market, capital-gains tax; for renters, breaking the lease | `rentvsbuy/model.py` |
| Opportunity cost | Renter invests the down payment + closing costs and any monthly savings; buyer invests savings whenever owning is cheaper | `rentvsbuy/model.py` |
| Tax effects | Mortgage-interest + SALT deduction vs standard deduction, $250k/$500k home-sale exclusion, tax on investment gains | `rentvsbuy/model.py` |
| Comparables | Every home for sale × every rental in the ZIP; detail for the closest-size match | `rentvsbuy/compare.py` |
| CLI | Run a scenario, print results, export amortization CSV | `run.py` |

## 2. How the model decides

Month by month for N years:

1. Buyer pays: mortgage (P&I) + PMI + property tax + insurance + HOA + maintenance + yard work
   + any big-ticket replacement that comes due.
2. Renter pays: rent (raised every lease year) + renter's insurance.
3. Whoever paid less that month **invests the difference** (same starting cash for both).
4. At the end of each year we "cash out" both:
   - **Buyer** = sale price − selling costs − remaining loan − capital-gains tax + investments
   - **Renter** = investments (after tax) + deposit back − lease-break penalty
5. The bigger number wins. The first year buying wins is the break-even year.

## 3. Data sources (phase 2)

| Data | Options | Notes |
|---|---|---|
| Homes for sale / for rent by ZIP | **RentCast API** (sale + rental listings, rent estimates, free tier), Realtor.com data via RapidAPI, ATTOM | Zillow has **no open public API** — its Bridge API needs partnership approval, and scraping Zillow breaks its terms of use. Zillow is still fine for *manually* looking up listings and pasting them into the scenario file. |
| ZIP-level rent & price trends | Zillow Research downloadable CSVs (ZHVI home values, ZORI rents) | Free, monthly, good for appreciation and rent-growth defaults |
| Mortgage rates | Freddie Mac PMMS (weekly), FRED API (`MORTGAGE30US`) | Feed `interest_rate` |
| Property tax rate | County assessor site, ATTOM, Census ACS (median tax / median value) | Some states cap assessed value growth (e.g. CA) — use `assessment_growth_cap` |
| Insurance | Carrier quote tools, state insurance dept averages | Varies a lot by ZIP (flood/hurricane/wildfire) |
| Investment return, inflation | Your own assumptions | Run several values (sensitivity) |

## 4. Website (phase 3)

- **Fastest:** Streamlit app in Python that reuses `rentvsbuy/` directly — sliders for each input,
  ZIP box that pulls listings, charts of net worth over time.
- **Production:** FastAPI backend wrapping the model + React/Next.js front end; cache listing
  lookups per ZIP; save scenarios per user.
- Charts: net worth buy vs rent by year, monthly cost breakdown, amortization (interest vs principal).

## 5. Later ideas

- Sensitivity / Monte Carlo on appreciation, rent growth, returns → "buying wins in 70% of cases"
- Option to *rent the house out* instead of selling when leaving
- Refinancing when rates drop; ARM loans; extra principal payments
- Partial home-sale exclusion for job moves before 2 years

## Run it now

```
python3 run.py scenarios/example.json
python3 run.py scenarios/example.json --years 10 --amortization amortization.csv
```

The numbers in `scenarios/example.json` are **made-up sample values** — replace them with real
listings, today's mortgage rate, and your county's tax rate.

## Website (built)

```
python3 server.py      # open http://localhost:8000
```

No installs needed (Python standard library only). `server.py` serves `web/index.html` and a
`POST /api/run` endpoint that runs `rentvsbuy/report.py` on the scenario the page sends.
Every input and listing is editable in the page; results update as you type.

## Real listings from RentCast

1. Create an account at rentcast.io and get an API key from its API dashboard (free plan available).
2. Save the key in a file named `.rentcast_key` in this folder (just the key, nothing else), or
   start the server with it set: `RENTCAST_API_KEY=your-key python3 server.py`
3. Restart `python3 server.py`, type a 5-digit ZIP in the page, and click **Find listings with RentCast**.

The app picks the homes for sale nearest the ZIP's median price and the rentals most similar to
them. Lookups are cached for 24 hours in `.cache/` to save your monthly request limit. Roof and
HVAC ages aren't in listings — fill them in if you know them.
