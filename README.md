# Buy vs Rent

Should you buy a home or rent one? This tool compares both for a ZIP code over the years you plan
to stay, counting every cost: mortgage and amortization, PMI, property tax, insurance, HOA,
regular maintenance, yard work, big repairs (roof, HVAC, water heater, appliances), rent increases,
renter's insurance, selling costs, breaking a lease, taxes, and what the money would have earned if
invested instead.

**Live site:** https://ivanachatrath.github.io/buy-vs-rent/

It can also compare houses against each other (true cost of owning each one).

## How it works

- `rentvsbuy/model.py` — month-by-month simulation of owning vs renting
- `rentvsbuy/compare.py` — compares every home for sale with every rental in the ZIP
- `rentvsbuy/report.py` — builds the results the website shows
- `rentvsbuy/rentcast.py` — optional lookup of real listings by ZIP (RentCast API)
- `web/index.html` — the website (on GitHub Pages it runs the same Python model in the browser)
- `PLAN.md` — design, components and data sources
- `publish_site.sh` — updates the live site after changes

## Run it on your computer

```
python3 server.py                   # website at http://localhost:8000
python3 run.py scenarios/example.json --years 10   # command-line report
```

No installs needed (Python standard library only). The sample listings are made-up numbers.
