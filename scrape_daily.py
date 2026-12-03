"""
Daily CeraVe price and rating scraper (MKTG 539, Assignment 2, Task 1).

Same products, retailers and rules as Assignment 1. Each run APPENDS to:
  data/prices_daily.csv             15 rows per run (5 products x 3 retailers)
  data/poshmark_listings_daily.csv  every Poshmark listing used in each run
  logs/run_log.csv                  one line per run: time, rows, prices found, errors

Exit code 1 if fewer than 15 prices were found, so the scheduler marks the run as failed
(GitHub emails the owner about failed scheduled runs). Data is still written either way.

"""
Daily CeraVe price and rating scraper (MKTG 539, Assignment 2, Task 1).

Same products, retailers and rules as Assignment 1. Each run APPENDS to:
  data/prices_daily.csv             15 rows per run (5 products x 3 retailers)
  data/poshmark_listings_daily.csv  every Poshmark listing used in each run
  logs/run_log.csv                  one line per run: time, rows, prices found, errors

Exit code 1 if fewer than 15 prices were found, so the scheduler marks the run as failed
(GitHub emails the owner about failed scheduled runs). Data is still written either way.
"""
import csv
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from urllib.parse import quote_plus, urljoin
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
DELAY = 1.5
DATA_DIR, LOG_DIR = "data", "logs"


# ---------------------------------------------------------------- helpers (from Assignment 1)
def ld_products(html):
    """Yield every Product / ProductGroup dict found in a page's JSON-LD."""
    s = BeautifulSoup(html, "html.parser")
    for b in s.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(b.string)
        except Exception:
            continue
        stack = d if isinstance(d, list) else [d]
        while stack:
            x = stack.pop()
            if not isinstance(x, dict):
                continue
            stack += x.get("@graph", [])
            t = x.get("@type")
            if any(tt in ("Product", "ProductGroup") for tt in (t if isinstance(t, list) else [t])):
                yield x


def get_product_data(url):
    """Price, availability, condition, rating from one product page."""
    out = {"status": None, "url": url, "name": None, "price": None, "currency": None,
           "available": None, "condition": None, "rating": None, "reviews": None}
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
    except Exception as e:
        out["status"] = f"ERR: {type(e).__name__}"
        return out
    out["status"] = r.status_code
    for x in ld_products(r.text):
        offers = x.get("offers")
        if not offers and x.get("hasVariant"):
            offers = x["hasVariant"][0].get("offers")
        o = offers[0] if isinstance(offers, list) else (offers or {})
        ar = x.get("aggregateRating") or {}
        out.update({"name": x.get("name"), "price": o.get("price") or o.get("lowPrice"),
                    "currency": o.get("priceCurrency"),
                    "available": str(o.get("availability", "")).split("/")[-1] or None,
                    "condition": str(o.get("itemCondition", "")).split("/")[-1] or None,
                    "rating": ar.get("ratingValue"), "reviews": ar.get("reviewCount")})
        break
    if out["rating"] is None:   # Judge.me fallback (Shopify stores)
        jm = BeautifulSoup(r.text, "html.parser").select_one("[data-average-rating]")
        if jm:
            out["rating"], out["reviews"] = jm.get("data-average-rating"), jm.get("data-number-of-reviews")
    return out


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


BUNDLE = re.compile(r"\b(pk|pc|pcs|pack|multi|twin|each|set|duo|trio|bundle|lot|kit|travel|mini|minis|gift|sample|samples|bonus)\b"
                    r"|\b\d+\s?(pk|pc|pcs|ct|x)\b|\bx\s?\d|\d+\s?%|\(\d+\)", re.I)


def posh_search(query):
    r = requests.get(f"https://poshmark.com/search?query={quote_plus(query)}", headers=HEADERS, timeout=20)
    for x in BeautifulSoup(r.text, "html.parser").find_all("script", type="application/ld+json"):
        try:
            d = json.loads(x.string)
        except Exception:
            continue
        if isinstance(d, dict) and d.get("@type") == "ItemList":
            return d.get("itemListElement", [])
    return []


def posh_listings(query, must, exclude, size_rx, max_open=15, max_keep=5):
    """New, single-unit, right-size, in-stock Poshmark listings for one product."""
    items = posh_search(query)
    time.sleep(DELAY)
    cands = []
    for it in items:
        u = it.get("url", "")
        title = u.split("/listing/")[-1].rsplit("-", 1)[0].replace("-", " ")
        w = words(title)
        if w and not w[0].isdigit() and all(m in w for m in must) \
           and not any(x in w for x in exclude) and not BUNDLE.search(title):
            cands.append(u)
    kept, seen = [], set()
    for u in cands[:max_open]:
        d = get_product_data(u)
        time.sleep(DELAY)
        name = (d["name"] or "").replace("&amp;", "&")
        key = (name.lower().strip(), d["price"])
        reason = None
        if d["price"] is None:                                reason = "no price"
        elif key in seen:                                     reason = "repeat listing"
        elif BUNDLE.search(name):                             reason = "bundle/used wording"
        elif size_rx and not re.search(size_rx, name, re.I):  reason = "size not matched"
        elif d["condition"] and "New" not in d["condition"]:  reason = f"condition={d['condition']}"
        elif d["available"] and d["available"] != "InStock":  reason = f"availability={d['available']}"
        seen.add(key)
        if not reason:
            kept.append({"price": float(d["price"]), "name": name, "url": u})
        if len(kept) == max_keep:
            break
    return kept


# ---------------------------------------------------------------- configuration (unchanged from Assignment 1)
SIZE_12 = r"\b12\s?(oz|fl|ounce)|340\s?g|355\s?ml"

PRODUCTS = [
    {"product": "Moisturizing Cream", "size_oz": 12.0, "type": "Body & face cream",
     "derm_key": "moisturising-cream-body-and-face",
     "pasteur_slugs": ["cerave-moisturizing-cream-12oz"],
     "posh": (["moisturizing", "cream"],
              ["sa", "itch", "intensive", "psoriasis", "baby", "diabetic", "diabetics", "eye", "lotion", "renewing", "rough", "pm", "am"],
              SIZE_12)},
    {"product": "Hydrating Facial Cleanser", "size_oz": 12.0, "type": "Cleanser",
     "derm_key": "hydrating-facial-cleanser-12",
     "pasteur_slugs": ["cerave-hydra-cleanser-12oz-1"],
     "posh": (["hydrating", "cleanser"], ["foam", "foaming", "oil", "acne", "bar", "micellar"], SIZE_12)},
    {"product": "PM Facial Moisturizing Lotion", "size_oz": 3.0, "type": "Face lotion",
     "derm_key": "facial-moisturizing-lotion-pm-3",
     "pasteur_slugs": ["cerave-facial-pm-lotion-3oz"],
     "posh": (["pm"], ["am", "serum", "eye"], r"\b3\s?(oz|fl|ounce)|89\s?ml")},
    {"product": "Resurfacing Retinol Serum", "size_oz": 1.0, "type": "Serum",
     "derm_key": "resurfacing-retinol-serum-1-oz",
     "pasteur_slugs": ["cerave-resrfc-retnl-srm-lq-1oz", "cerave-resrfc-retnl-srm-lq-1oz-1"],
     "posh": (["resurfacing", "retinol"], ["vitamin", "eye", "pore", "brightening", "cream"], None)},
    {"product": "Eye Repair Cream", "size_oz": 0.5, "type": "Eye cream",
     "derm_key": "eye-repair-cream-0.5",
     "pasteur_slugs": ["cerave-eye-repair-cream-14-2g-1",
                       "cerave-eye-repair-cream-for-dark-circles-and-puffiness-14-2g-1"],
     "posh": (["eye", "repair"], ["serum", "hyaluronic", "renewing"], None)},
]


def resolve_dermstore_urls():
    r = requests.get("https://www.dermstore.com/c/brands/cerave/", headers=HEADERS, timeout=20)
    links = []
    for a in BeautifulSoup(r.text, "html.parser").find_all("a", href=True):
        u = urljoin("https://www.dermstore.com", a["href"].split("?")[0])
        if "/p/" in u and u not in links:
            links.append(u)
    for p in PRODUCTS:
        p["derm_url"] = next((u for u in links if p["derm_key"] in u), None)
    return r.status_code, len(links)


# ---------------------------------------------------------------- scrapers (same output columns)
POSH_DETAIL = []


def scrape_dermstore(p):
    d = get_product_data(p["derm_url"]) if p.get("derm_url") else {}
    return {"retailer": "Dermstore", "price": d.get("price"), "rating": d.get("rating"),
            "review_count": d.get("reviews"), "n_listings": 1, "url": p.get("derm_url"),
            "note": "" if d.get("price") else f"No price (status {d.get('status')})"}


def scrape_pasteur(p):
    pages = []
    for slug in p["pasteur_slugs"]:
        pages.append(get_product_data(f"https://pasteurpharmacy.com/products/{slug}"))
        time.sleep(DELAY)
    instock = [d for d in pages if d["price"] is not None and d["available"] == "InStock"]
    if not instock:
        statuses = ",".join(str(d["status"]) for d in pages)
        return {"retailer": "Pasteur Pharmacy", "price": None, "rating": None, "review_count": None,
                "n_listings": 0, "url": None, "note": f"No in-stock page (status {statuses})"}
    best = min(instock, key=lambda d: float(d["price"]))
    n_rev = int(float(best["reviews"] or 0))
    return {"retailer": "Pasteur Pharmacy", "price": best["price"],
            "rating": float(best["rating"]) if n_rev > 0 else None,
            "review_count": n_rev, "n_listings": 1, "url": best["url"],
            "note": (f"Lowest of {len(instock)} in-stock duplicate pages. " if len(instock) > 1 else "")
                    + ("" if n_rev > 0 else "No customer reviews on site.")}


def scrape_poshmark(p):
    must, exclude, size_rx = p["posh"]
    kept = posh_listings(f"cerave {p['product']} {p['size_oz']:g} oz", must, exclude, size_rx)
    for k in kept:
        POSH_DETAIL.append({"product": p["product"], **k})
    prices = [k["price"] for k in kept]
    return {"retailer": "Poshmark", "price": statistics.median(prices) if prices else None,
            "rating": None, "review_count": None, "n_listings": len(prices),
            "url": kept[0]["url"] if kept else None,
            "note": f"Median of {len(prices)} new single-unit resale listings. "
                    "No product ratings on resale listings."}


# ---------------------------------------------------------------- run + append
def append_csv(path, rows, columns):
    """Append rows. If the file's existing header differs (a new column was added),
    rewrite the file with the combined columns so old rows keep their values."""
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            old_header = next(csv.reader(f), [])
        if old_header and old_header != columns:
            old = pd.read_csv(path, dtype=str, keep_default_na=False)
            merged = pd.concat([old, pd.DataFrame(rows, dtype=str)], ignore_index=True)
            all_cols = columns + [c for c in old.columns if c not in columns]
            merged.reindex(columns=all_cols).to_csv(path, index=False)
            return
    new_file = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        if new_file:
            w.writeheader()
        w.writerows(rows)


SCHEDULE_FROM = (21, 30)   # a run at or after 9:30 PM Eastern counts as that day's scheduled run


def already_done_today(run_date):
    """True if a run at/after 9:30 PM ET on this Eastern date already got 15/15 prices."""
    path = f"{LOG_DIR}/run_log.csv"
    if not os.path.exists(path):
        return False
    log = pd.read_csv(path, dtype=str, keep_default_na=False)
    for _, r in log[log["run_date"] == run_date].iterrows():
        hh, mm = (int(x) for x in r["run_et"].split()[1].split(":"))
        if (hh, mm) >= SCHEDULE_FROM and str(r["prices_found"]) == "15":
            return True
    return False


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(LOG_DIR, exist_ok=True)
    start = time.time()
    now_utc = datetime.now(timezone.utc)
    run_utc = now_utc.strftime("%Y-%m-%d %H:%M UTC")
    now_et = now_utc.astimezone(ZoneInfo("America/New_York"))
    run_et = now_et.strftime("%Y-%m-%d %H:%M %Z")
    run_date = now_et.strftime("%Y-%m-%d")   # the Eastern calendar day this run belongs to
    trigger = os.environ.get("GITHUB_EVENT_NAME", "local")   # schedule / workflow_dispatch / local
    print(f"Run started {run_utc} ({run_et}), trigger: {trigger}")

    # Backup trigger: a scheduled run skips itself if tonight's data is already complete.
    # Manual runs always run.
    if trigger == "schedule" and already_done_today(run_date):
        print(f"SKIPPED: a run after 9:30 PM ET on {run_date} already has 15/15 prices")
        return

    rows, errors = [], []
    try:
        derm_status, derm_links = resolve_dermstore_urls()
        print(f"Dermstore brand page: status {derm_status}, {derm_links} product links")
    except Exception as e:   # keep going: Dermstore rows get a note, other retailers still run
        errors.append(f"Dermstore brand page: {type(e).__name__}")
        print(f"Dermstore brand page FAILED: {type(e).__name__}")

    for p in PRODUCTS:
        for scraper in (scrape_dermstore, scrape_pasteur, scrape_poshmark):
            try:
                row = scraper(p)
            except Exception as e:
                row = {"retailer": scraper.__name__.replace("scrape_", "").title(),
                       "price": None, "note": f"ERROR: {type(e).__name__}: {e}"[:200]}
                errors.append(f"{p['product']}/{row['retailer']}: {type(e).__name__}")
            row.update({"run_date": run_date, "run_utc": run_utc, "run_et": run_et, "trigger": trigger,
                        "product": p["product"], "size_oz": p["size_oz"], "type": p["type"]})
            rows.append(row)
            print(f"  {p['product']:30} | {row['retailer']:16} | price={row.get('price')} "
                  f"| rating={row.get('rating')} | {row.get('note', '')[:60]}")
            time.sleep(DELAY)

    cols = ["run_date", "run_utc", "run_et", "trigger", "product", "type", "size_oz", "retailer", "price",
            "rating", "review_count", "n_listings", "note", "url"]
    append_csv(f"{DATA_DIR}/prices_daily.csv", rows, cols)
    append_csv(f"{DATA_DIR}/poshmark_listings_daily.csv",
               [{"run_date": run_date, "run_utc": run_utc, **d} for d in POSH_DETAIL],
               ["run_date", "run_utc", "product", "price", "name", "url"])

    df = pd.DataFrame(rows)
    prices_found = int(pd.to_numeric(df["price"], errors="coerce").notna().sum())
    ratings_found = int(pd.to_numeric(df["rating"], errors="coerce").notna().sum())
    log = {"run_date": run_date, "run_utc": run_utc, "run_et": run_et, "trigger": trigger, "rows": len(df),
           "prices_found": prices_found, "ratings_found": ratings_found,
           "poshmark_listings": len(POSH_DETAIL), "errors": "; ".join(errors),
           "duration_s": round(time.time() - start)}
    append_csv(f"{LOG_DIR}/run_log.csv", [log], list(log.keys()))
    print("RUN SUMMARY:", log)

    if prices_found < 15:
        print(f"FAILED CHECK: only {prices_found}/15 prices found")
        sys.exit(1)
    print("CHECK PASSED: 15/15 prices found")


if __name__ == "__main__":
    main()

"""
import csv
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from urllib.parse import quote_plus, urljoin
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
DELAY = 1.5
DATA_DIR, LOG_DIR = "data", "logs"


# ---------------------------------------------------------------- helpers (from Assignment 1)
def ld_products(html):
    """Yield every Product / ProductGroup dict found in a page's JSON-LD."""
    s = BeautifulSoup(html, "html.parser")
    for b in s.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(b.string)
        except Exception:
            continue
        stack = d if isinstance(d, list) else [d]
        while stack:
            x = stack.pop()
            if not isinstance(x, dict):
                continue
            stack += x.get("@graph", [])
            t = x.get("@type")
            if any(tt in ("Product", "ProductGroup") for tt in (t if isinstance(t, list) else [t])):
                yield x


def get_product_data(url):
    """Price, availability, condition, rating from one product page."""
    out = {"status": None, "url": url, "name": None, "price": None, "currency": None,
           "available": None, "condition": None, "rating": None, "reviews": None}
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
    except Exception as e:
        out["status"] = f"ERR: {type(e).__name__}"
        return out
    out["status"] = r.status_code
    for x in ld_products(r.text):
        offers = x.get("offers")
        if not offers and x.get("hasVariant"):
            offers = x["hasVariant"][0].get("offers")
        o = offers[0] if isinstance(offers, list) else (offers or {})
        ar = x.get("aggregateRating") or {}
        out.update({"name": x.get("name"), "price": o.get("price") or o.get("lowPrice"),
                    "currency": o.get("priceCurrency"),
                    "available": str(o.get("availability", "")).split("/")[-1] or None,
                    "condition": str(o.get("itemCondition", "")).split("/")[-1] or None,
                    "rating": ar.get("ratingValue"), "reviews": ar.get("reviewCount")})
        break
    if out["rating"] is None:   # Judge.me fallback (Shopify stores)
        jm = BeautifulSoup(r.text, "html.parser").select_one("[data-average-rating]")
        if jm:
            out["rating"], out["reviews"] = jm.get("data-average-rating"), jm.get("data-number-of-reviews")
    return out


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


BUNDLE = re.compile(r"\b(pk|pc|pcs|pack|multi|twin|each|set|duo|trio|bundle|lot|kit|travel|mini|minis|gift|sample|samples|bonus)\b"
                    r"|\b\d+\s?(pk|pc|pcs|ct|x)\b|\bx\s?\d|\d+\s?%|\(\d+\)", re.I)


def posh_search(query):
    r = requests.get(f"https://poshmark.com/search?query={quote_plus(query)}", headers=HEADERS, timeout=20)
    for x in BeautifulSoup(r.text, "html.parser").find_all("script", type="application/ld+json"):
        try:
            d = json.loads(x.string)
        except Exception:
            continue
        if isinstance(d, dict) and d.get("@type") == "ItemList":
            return d.get("itemListElement", [])
    return []


def posh_listings(query, must, exclude, size_rx, max_open=15, max_keep=5):
    """New, single-unit, right-size, in-stock Poshmark listings for one product."""
    items = posh_search(query)
    time.sleep(DELAY)
    cands = []
    for it in items:
        u = it.get("url", "")
        title = u.split("/listing/")[-1].rsplit("-", 1)[0].replace("-", " ")
        w = words(title)
        if w and not w[0].isdigit() and all(m in w for m in must) \
           and not any(x in w for x in exclude) and not BUNDLE.search(title):
            cands.append(u)
    kept, seen = [], set()
    for u in cands[:max_open]:
        d = get_product_data(u)
        time.sleep(DELAY)
        name = (d["name"] or "").replace("&amp;", "&")
        key = (name.lower().strip(), d["price"])
        reason = None
        if d["price"] is None:                                reason = "no price"
        elif key in seen:                                     reason = "repeat listing"
        elif BUNDLE.search(name):                             reason = "bundle/used wording"
        elif size_rx and not re.search(size_rx, name, re.I):  reason = "size not matched"
        elif d["condition"] and "New" not in d["condition"]:  reason = f"condition={d['condition']}"
        elif d["available"] and d["available"] != "InStock":  reason = f"availability={d['available']}"
        seen.add(key)
        if not reason:
            kept.append({"price": float(d["price"]), "name": name, "url": u})
        if len(kept) == max_keep:
            break
    return kept


# ---------------------------------------------------------------- configuration (unchanged from Assignment 1)
SIZE_12 = r"\b12\s?(oz|fl|ounce)|340\s?g|355\s?ml"

PRODUCTS = [
    {"product": "Moisturizing Cream", "size_oz": 12.0, "type": "Body & face cream",
     "derm_key": "moisturising-cream-body-and-face",
     "pasteur_slugs": ["cerave-moisturizing-cream-12oz"],
     "posh": (["moisturizing", "cream"],
              ["sa", "itch", "intensive", "psoriasis", "baby", "diabetic", "diabetics", "eye", "lotion", "renewing", "rough", "pm", "am"],
              SIZE_12)},
    {"product": "Hydrating Facial Cleanser", "size_oz": 12.0, "type": "Cleanser",
     "derm_key": "hydrating-facial-cleanser-12",
     "pasteur_slugs": ["cerave-hydra-cleanser-12oz-1"],
     "posh": (["hydrating", "cleanser"], ["foam", "foaming", "oil", "acne", "bar", "micellar"], SIZE_12)},
    {"product": "PM Facial Moisturizing Lotion", "size_oz": 3.0, "type": "Face lotion",
     "derm_key": "facial-moisturizing-lotion-pm-3",
     "pasteur_slugs": ["cerave-facial-pm-lotion-3oz"],
     "posh": (["pm"], ["am", "serum", "eye"], r"\b3\s?(oz|fl|ounce)|89\s?ml")},
    {"product": "Resurfacing Retinol Serum", "size_oz": 1.0, "type": "Serum",
     "derm_key": "resurfacing-retinol-serum-1-oz",
     "pasteur_slugs": ["cerave-resrfc-retnl-srm-lq-1oz", "cerave-resrfc-retnl-srm-lq-1oz-1"],
     "posh": (["resurfacing", "retinol"], ["vitamin", "eye", "pore", "brightening", "cream"], None)},
    {"product": "Eye Repair Cream", "size_oz": 0.5, "type": "Eye cream",
     "derm_key": "eye-repair-cream-0.5",
     "pasteur_slugs": ["cerave-eye-repair-cream-14-2g-1",
                       "cerave-eye-repair-cream-for-dark-circles-and-puffiness-14-2g-1"],
     "posh": (["eye", "repair"], ["serum", "hyaluronic", "renewing"], None)},
]


def resolve_dermstore_urls():
    r = requests.get("https://www.dermstore.com/c/brands/cerave/", headers=HEADERS, timeout=20)
    links = []
    for a in BeautifulSoup(r.text, "html.parser").find_all("a", href=True):
        u = urljoin("https://www.dermstore.com", a["href"].split("?")[0])
        if "/p/" in u and u not in links:
            links.append(u)
    for p in PRODUCTS:
        p["derm_url"] = next((u for u in links if p["derm_key"] in u), None)
    return r.status_code, len(links)


# ---------------------------------------------------------------- scrapers (same output columns)
POSH_DETAIL = []


def scrape_dermstore(p):
    d = get_product_data(p["derm_url"]) if p.get("derm_url") else {}
    return {"retailer": "Dermstore", "price": d.get("price"), "rating": d.get("rating"),
            "review_count": d.get("reviews"), "n_listings": 1, "url": p.get("derm_url"),
            "note": "" if d.get("price") else f"No price (status {d.get('status')})"}


def scrape_pasteur(p):
    pages = []
    for slug in p["pasteur_slugs"]:
        pages.append(get_product_data(f"https://pasteurpharmacy.com/products/{slug}"))
        time.sleep(DELAY)
    instock = [d for d in pages if d["price"] is not None and d["available"] == "InStock"]
    if not instock:
        statuses = ",".join(str(d["status"]) for d in pages)
        return {"retailer": "Pasteur Pharmacy", "price": None, "rating": None, "review_count": None,
                "n_listings": 0, "url": None, "note": f"No in-stock page (status {statuses})"}
    best = min(instock, key=lambda d: float(d["price"]))
    n_rev = int(float(best["reviews"] or 0))
    return {"retailer": "Pasteur Pharmacy", "price": best["price"],
            "rating": float(best["rating"]) if n_rev > 0 else None,
            "review_count": n_rev, "n_listings": 1, "url": best["url"],
            "note": (f"Lowest of {len(instock)} in-stock duplicate pages. " if len(instock) > 1 else "")
                    + ("" if n_rev > 0 else "No customer reviews on site.")}


def scrape_poshmark(p):
    must, exclude, size_rx = p["posh"]
    kept = posh_listings(f"cerave {p['product']} {p['size_oz']:g} oz", must, exclude, size_rx)
    for k in kept:
        POSH_DETAIL.append({"product": p["product"], **k})
    prices = [k["price"] for k in kept]
    return {"retailer": "Poshmark", "price": statistics.median(prices) if prices else None,
            "rating": None, "review_count": None, "n_listings": len(prices),
            "url": kept[0]["url"] if kept else None,
            "note": f"Median of {len(prices)} new single-unit resale listings. "
                    "No product ratings on resale listings."}


# ---------------------------------------------------------------- run + append
def append_csv(path, rows, columns):
    new_file = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        if new_file:
            w.writeheader()
        w.writerows(rows)


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(LOG_DIR, exist_ok=True)
    start = time.time()
    now_utc = datetime.now(timezone.utc)
    run_utc = now_utc.strftime("%Y-%m-%d %H:%M UTC")
    now_et = now_utc.astimezone(ZoneInfo("America/New_York"))
    run_et = now_et.strftime("%Y-%m-%d %H:%M %Z")
    run_date = now_et.strftime("%Y-%m-%d")   # the Eastern calendar day this run belongs to
    print(f"Run started {run_utc} ({run_et})")

    rows, errors = [], []
    try:
        derm_status, derm_links = resolve_dermstore_urls()
        print(f"Dermstore brand page: status {derm_status}, {derm_links} product links")
    except Exception as e:   # keep going: Dermstore rows get a note, other retailers still run
        errors.append(f"Dermstore brand page: {type(e).__name__}")
        print(f"Dermstore brand page FAILED: {type(e).__name__}")

    for p in PRODUCTS:
        for scraper in (scrape_dermstore, scrape_pasteur, scrape_poshmark):
            try:
                row = scraper(p)
            except Exception as e:
                row = {"retailer": scraper.__name__.replace("scrape_", "").title(),
                       "price": None, "note": f"ERROR: {type(e).__name__}: {e}"[:200]}
                errors.append(f"{p['product']}/{row['retailer']}: {type(e).__name__}")
            row.update({"run_date": run_date, "run_utc": run_utc, "run_et": run_et,
                        "product": p["product"], "size_oz": p["size_oz"], "type": p["type"]})
            rows.append(row)
            print(f"  {p['product']:30} | {row['retailer']:16} | price={row.get('price')} "
                  f"| rating={row.get('rating')} | {row.get('note', '')[:60]}")
            time.sleep(DELAY)

    cols = ["run_date", "run_utc", "run_et", "product", "type", "size_oz", "retailer", "price",
            "rating", "review_count", "n_listings", "note", "url"]
    append_csv(f"{DATA_DIR}/prices_daily.csv", rows, cols)
    append_csv(f"{DATA_DIR}/poshmark_listings_daily.csv",
               [{"run_date": run_date, "run_utc": run_utc, **d} for d in POSH_DETAIL],
               ["run_date", "run_utc", "product", "price", "name", "url"])

    df = pd.DataFrame(rows)
    prices_found = int(pd.to_numeric(df["price"], errors="coerce").notna().sum())
    ratings_found = int(pd.to_numeric(df["rating"], errors="coerce").notna().sum())
    log = {"run_date": run_date, "run_utc": run_utc, "run_et": run_et, "rows": len(df),
           "prices_found": prices_found, "ratings_found": ratings_found,
           "poshmark_listings": len(POSH_DETAIL), "errors": "; ".join(errors),
           "duration_s": round(time.time() - start)}
    append_csv(f"{LOG_DIR}/run_log.csv", [log], list(log.keys()))
    print("RUN SUMMARY:", log)

    if prices_found < 15:
        print(f"FAILED CHECK: only {prices_found}/15 prices found")
        sys.exit(1)
    print("CHECK PASSED: 15/15 prices found")


if __name__ == "__main__":
    main()
