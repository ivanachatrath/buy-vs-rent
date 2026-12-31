"""Fetch active for-sale and for-rent listings in a ZIP code from the RentCast API.

API key: set the RENTCAST_API_KEY environment variable, or put the key alone in a file
named `.rentcast_key` in the project folder. Never commit that file.

Responses are cached on disk for 24 hours (`.cache/`) so repeated lookups don't use up
the free plan's monthly request limit.
"""
import hashlib
import json
import os
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, List, Optional

BASE = "https://api.rentcast.io/v1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, ".cache")
CACHE_SECONDS = 24 * 3600
PROPERTY_TYPES = ["Single Family", "Condo", "Townhouse", "Multi-Family", "Apartment", "Manufactured"]


class RentCastError(Exception):
    pass


def api_key() -> Optional[str]:
    key = os.environ.get("RENTCAST_API_KEY")
    if key:
        return key.strip()
    path = os.path.join(ROOT, ".rentcast_key")
    if os.path.exists(path):
        with open(path) as f:
            return f.read().strip() or None
    return None


def _get(path: str, params: Dict) -> List[Dict]:
    params = {k: v for k, v in params.items() if v not in (None, "")}
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
    cache_file = os.path.join(CACHE_DIR, hashlib.sha256(url.encode()).hexdigest()[:24] + ".json")
    if os.path.exists(cache_file) and time.time() - os.path.getmtime(cache_file) < CACHE_SECONDS:
        with open(cache_file) as f:
            return json.load(f)

    key = api_key()
    if not key:
        raise RentCastError("No RentCast API key found. Set RENTCAST_API_KEY or create a "
                            ".rentcast_key file in the project folder, then restart the server.")
    req = urllib.request.Request(url, headers={"X-Api-Key": key, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        msg = {401: "RentCast rejected the API key (401). Check that it's correct.",
               403: "RentCast refused the request (403). Your plan may not include this data.",
               429: "RentCast request limit reached (429). Try again later or upgrade the plan."}
        raise RentCastError(msg.get(e.code, f"RentCast error {e.code}: {e.reason}"))
    except urllib.error.URLError as e:
        raise RentCastError(f"Couldn't reach RentCast: {e.reason}")
    if not isinstance(data, list):
        raise RentCastError("Unexpected response from RentCast.")
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(cache_file, "w") as f:
        json.dump(data, f)
    return data


def _num(x) -> Optional[float]:
    try:
        return float(x) if x not in (None, "") else None
    except (TypeError, ValueError):
        return None


def to_sale(item: Dict) -> Optional[Dict]:
    price = _num(item.get("price"))
    if not price:
        return None
    hoa = item.get("hoa") or {}
    return {"address": item.get("addressLine1") or item.get("formattedAddress") or "Unknown address",
            "price": price, "beds": _num(item.get("bedrooms")), "baths": _num(item.get("bathrooms")),
            "sqft": _num(item.get("squareFootage")), "hoa_monthly": _num(hoa.get("fee")) or 0,
            "year_built": item.get("yearBuilt"), "property_type": item.get("propertyType"),
            "days_on_market": item.get("daysOnMarket"), "source": "RentCast", "ages": {}}


def to_rental(item: Dict) -> Optional[Dict]:
    rent = _num(item.get("price"))
    if not rent:
        return None
    return {"address": item.get("addressLine1") or item.get("formattedAddress") or "Unknown address",
            "monthly_rent": rent, "beds": _num(item.get("bedrooms")), "baths": _num(item.get("bathrooms")),
            "sqft": _num(item.get("squareFootage")), "property_type": item.get("propertyType"),
            "source": "RentCast"}


def pick_comparables(sales: List[Dict], rentals: List[Dict], count: int = 3):
    """Homes for sale nearest the ZIP's median price, then the rentals most like those homes."""
    sales = [s for s in sales if s["sqft"]] or sales
    if sales:
        med = statistics.median(s["price"] for s in sales)
        sales = sorted(sales, key=lambda s: abs(s["price"] - med))[:count]
    beds = statistics.median([s["beds"] for s in sales if s["beds"]] or [0])
    sqft = statistics.median([s["sqft"] for s in sales if s["sqft"]] or [0])
    rentals = sorted(rentals, key=lambda r: (abs((r["beds"] or 0) - beds),
                                             abs((r["sqft"] or 0) - sqft)))[:count]
    return sales, rentals


def find_listings(zip_code: str, beds: Optional[int] = None, property_type: Optional[str] = None,
                  count: int = 3) -> Dict:
    if not re.fullmatch(r"\d{5}", zip_code or ""):
        raise RentCastError("Enter a 5-digit ZIP code.")
    if property_type and property_type not in PROPERTY_TYPES:
        raise RentCastError(f"Unknown property type: {property_type}")
    params = {"zipCode": zip_code, "status": "Active", "limit": 50,
              "bedrooms": beds, "propertyType": property_type}
    raw_sale = _get("/listings/sale", params)
    raw_rent = _get("/listings/rental/long-term", params)
    sales = [s for s in map(to_sale, raw_sale) if s]
    rentals = [r for r in map(to_rental, raw_rent) if r]
    picked_sales, picked_rentals = pick_comparables(sales, rentals, count)
    return {"zip": zip_code, "found_for_sale": len(sales), "found_for_rent": len(rentals),
            "for_sale": picked_sales, "for_rent": picked_rentals}
