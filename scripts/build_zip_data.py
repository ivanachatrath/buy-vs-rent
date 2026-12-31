#!/usr/bin/env python3
"""Build the ZIP-code data files the website uses to fill in local defaults.

    python3 scripts/build_zip_data.py            # reuse files already downloaded
    python3 scripts/build_zip_data.py --refresh  # download fresh copies of everything

Downloads (or reuses, if already in RAW_DIR) four free public datasets:
  - Zillow Home Value Index (ZHVI) by ZIP   -> typical home value, past price growth
  - Zillow Observed Rent Index (ZORI) by ZIP -> typical rent, past rent growth
  - Census ACS 5-year tables B25077 / B25103 -> median home value and property tax paid
  - Freddie Mac 30-year rate via FRED        -> current national average mortgage rate

Writes data/zip/<first 3 digits>.json, data/rates.json and data/meta.json.
"""
import csv
import json
import os
import shutil
import statistics
import subprocess
import sys
import urllib.request
from collections import defaultdict
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data")
ACS_YEAR = 2024
SOURCES = {
    "zhvi.csv": "https://files.zillowstatic.com/research/public_csvs/zhvi/"
                "Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
    "zori.csv": "https://files.zillowstatic.com/research/public_csvs/zori/"
                "Zip_zori_uc_sfrcondomfr_sm_month.csv",
    "acs_b25077.dat": f"https://www2.census.gov/programs-surveys/acs/summary_file/{ACS_YEAR}/"
                      f"table-based-SF/data/5YRData/acsdt5y{ACS_YEAR}-b25077.dat",
    "acs_b25103.dat": f"https://www2.census.gov/programs-surveys/acs/summary_file/{ACS_YEAR}/"
                      f"table-based-SF/data/5YRData/acsdt5y{ACS_YEAR}-b25103.dat",
    "fred.csv": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=MORTGAGE30US",
}

csv.field_size_limit(10_000_000)


def download(url, path):
    """Download to a temp file and rename, so a failed download never leaves a half file behind."""
    tmp = path + ".part"
    try:
        if shutil.which("curl"):
            subprocess.run(["curl", "-sSfL", "--retry", "3", "--connect-timeout", "20",
                            "--max-time", "600", "-o", tmp, url], check=True)
        else:
            with urllib.request.urlopen(url, timeout=300) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
        os.replace(tmp, path)
        return True
    except Exception as e:  # noqa: BLE001 - report and carry on
        print(f"  could not download: {e}")
        if os.path.exists(tmp):
            os.remove(tmp)
        return False


def fetch(raw_dir, refresh=False):
    os.makedirs(raw_dir, exist_ok=True)
    for name, url in SOURCES.items():
        path = os.path.join(raw_dir, name)
        if not refresh and os.path.exists(path) and os.path.getsize(path) > 0:
            continue
        print(f"downloading {name} ...")
        if not download(url, path) and name != "fred.csv":
            sys.exit(f"Stopped: {name} is required. Check your internet connection and try again.")


def num(x):
    try:
        v = float(x)
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None


def cagr(series, months):
    """Yearly growth over the last `months` months of a monthly series (None if not enough data)."""
    vals = [v for v in series]
    if len(vals) <= months or vals[-1] is None or vals[-1 - months] is None:
        return None
    return (vals[-1] / vals[-1 - months]) ** (12 / months) - 1


def read_zillow(path):
    out, last_month = {}, None
    with open(path, newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        date_cols = [i for i, h in enumerate(header) if h[:2] in ("19", "20")]
        last_month = header[date_cols[-1]]
        idx = {h: i for i, h in enumerate(header)}
        for row in reader:
            z = row[idx["RegionName"]].zfill(5)
            series = [num(row[i]) for i in date_cols]
            # trim trailing missing months so "latest" is the newest real value
            while series and series[-1] is None:
                series.pop()
            if not series:
                continue
            out[z] = {"latest": series[-1], "g5": cagr(series, 60), "g10": cagr(series, 120),
                      "g20": cagr(series, 240), "state": row[idx["State"]],
                      "city": row[idx["City"]], "metro": row[idx["Metro"]],
                      "county": row[idx["CountyName"]]}
    return out, last_month


def read_acs(path, col):
    out = {}
    with open(path) as f:
        header = f.readline().strip().split("|")
        ci = header.index(col)
        for line in f:
            parts = line.rstrip("\n").split("|")
            geo = parts[0]
            if not geo.startswith("860Z200US"):
                continue
            v = num(parts[ci])
            if v:
                out[geo[-5:]] = v
    return out


def read_fred(path):
    rows = []
    with open(path) as f:
        reader = csv.reader(f)
        next(reader)
        for d, v in reader:
            if num(v):
                rows.append((d, float(v)))
    return rows[-1]


def r4(x):
    return None if x is None else round(x, 4)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    raw = args[0] if args else os.path.join(ROOT, ".cache", "raw")
    fetch(raw, refresh="--refresh" in sys.argv)
    zhvi, zhvi_month = read_zillow(os.path.join(raw, "zhvi.csv"))
    zori, zori_month = read_zillow(os.path.join(raw, "zori.csv"))
    value = read_acs(os.path.join(raw, "acs_b25077.dat"), "B25077_E001")
    tax = read_acs(os.path.join(raw, "acs_b25103.dat"), "B25103_E001")
    fred = os.path.join(raw, "fred.csv")
    rate_date, rate = read_fred(fred) if os.path.exists(fred) else (None, None)

    # 3-digit-prefix medians, used when a ZIP has no growth history of its own
    pref = defaultdict(lambda: defaultdict(list))
    for z, d in zhvi.items():
        for k in ("g5", "g10", "g20"):
            if d[k] is not None:
                pref[z[:3]]["p" + k].append(d[k])
    for z, d in zori.items():
        if d["g5"] is not None:
            pref[z[:3]]["rg5"].append(d["g5"])
    pref_med = {p: {k: statistics.median(v) for k, v in ks.items()} for p, ks in pref.items()}

    files = defaultdict(dict)
    for z in sorted(set(zhvi) | set(zori) | set(tax)):
        h, r = zhvi.get(z, {}), zori.get(z, {})
        place = h or r
        rec = {}
        if z in tax and z in value:
            rate_t = tax[z] / value[z]
            if 0.0005 <= rate_t <= 0.05:
                rec["tax"] = r4(rate_t)
        if h.get("latest"):
            rec["price"] = round(h["latest"], -2)
        if r.get("latest"):
            rec["rent"] = round(r["latest"], -1)
        pm = pref_med.get(z[:3], {})
        notes = []
        for k in ("g5", "g10", "g20"):
            v = h.get(k)
            if v is None and pm.get("p" + k) is not None:
                v = pm["p" + k]
                if k == "g10":
                    notes.append("price growth from nearby ZIP codes")
            if v is not None:
                rec["p" + k] = r4(v)
        v = r.get("g5")
        if v is None and pm.get("rg5") is not None:
            v = pm["rg5"]
            notes.append("rent growth from nearby ZIP codes")
        if v is not None:
            rec["rg5"] = r4(v)
        if place:
            rec["place"] = ", ".join(x for x in (place.get("city"), place.get("state")) if x)
            if place.get("metro"):
                rec["metro"] = place["metro"]
        if notes:
            rec["note"] = "; ".join(notes)
        if rec:
            files[z[:3]][z] = rec

    zdir = os.path.join(OUT, "zip")
    os.makedirs(zdir, exist_ok=True)
    for old in os.listdir(zdir):
        os.remove(os.path.join(zdir, old))
    for p, recs in files.items():
        with open(os.path.join(zdir, p + ".json"), "w") as f:
            json.dump(recs, f, separators=(",", ":"))
    if rate is not None:
        with open(os.path.join(OUT, "rates.json"), "w") as f:
            json.dump({"mortgage_30y": round(rate / 100, 5), "as_of": rate_date,
                       "source": "Freddie Mac Primary Mortgage Market Survey (via FRED)"}, f, indent=1)
    else:
        print("Mortgage rate not updated (download failed); keeping the previous data/rates.json.")
    with open(os.path.join(OUT, "meta.json"), "w") as f:
        json.dump({"built": date.today().isoformat(), "zhvi_month": zhvi_month, "zori_month": zori_month,
                   "acs": f"ACS {ACS_YEAR - 4}-{ACS_YEAR} 5-year estimates (B25077, B25103)",
                   "zips": sum(len(v) for v in files.values())}, f, indent=1)
    print(f"wrote {sum(len(v) for v in files.values())} ZIP codes in {len(files)} files; "
          f"mortgage rate {rate}% as of {rate_date}; Zillow data through {zhvi_month}")
    print("Next: ./publish_site.sh to update the live site.")


if __name__ == "__main__":
    main()
