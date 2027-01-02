# Buy vs Rent

Should you buy a home or rent one? This tool compares both for a ZIP code over the years you plan
to stay, counting every cost: mortgage and amortization, PMI, property tax, insurance, HOA,
regular maintenance, yard work, big repairs (roof, HVAC, water heater, appliances), rent increases,
renter's insurance, selling costs, breaking a lease, taxes, and what the money would have earned if
invested instead.

**Live site:** https://ivanachatrath.github.io/buy-vs-rent/

It can also compare houses against each other (true cost of owning each one).

Type a ZIP code and it fills in local data: property tax rate, typical home value and rent, and
past home-price and rent growth. The mortgage rate starts at the current US average. It also shows
how the answer changes if prices and rents grow slower or faster than you assume.

## How it works

- `rentvsbuy/model.py` — month-by-month simulation of owning vs renting
- `rentvsbuy/compare.py` — compares every home for sale with every rental in the ZIP
- `rentvsbuy/report.py` — builds the results the website shows
- `rentvsbuy/rentcast.py` — optional lookup of real listings by ZIP (RentCast API)
- `web/index.html` — the website (on GitHub Pages it runs the same Python model in the browser)
- `PLAN.md` — design, components and data sources
- `publish_site.sh` — updates the live site after changes
- `scripts/build_zip_data.py` — rebuilds `data/` (ZIP-code data and mortgage rate)

## Data sources

| Data | Source |
|---|---|
| Typical home value, past price growth | Zillow Home Value Index (ZHVI) by ZIP |
| Typical rent, past rent growth | Zillow Observed Rent Index (ZORI) by ZIP |
| Property tax rate | US Census ACS 5-year: median real estate taxes ÷ median home value (B25103, B25077) |
| Mortgage rate | Freddie Mac 30-year fixed average, via FRED |

Where a ZIP has no growth history, the median of nearby ZIP codes (same first three digits) is used.
To refresh the data: `python3 scripts/build_zip_data.py` then `./publish_site.sh`.

## Run it on your computer

```
python3 server.py                   # website at http://localhost:8000
python3 run.py scenarios/example.json --years 10   # command-line report
```

No installs needed (Python standard library only). The sample listings are made-up numbers.

## Tests

The math is checked against numbers worked out by hand (mortgage payments, amortization, PMI, taxes,
selling costs, rent increases, lease-break penalties, investment growth):

```bash
python3 -m unittest discover tests -v
```
