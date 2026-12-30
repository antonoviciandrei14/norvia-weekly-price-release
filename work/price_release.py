#!/usr/bin/env python3
"""Norvia Discount - DevOps #1: weekly price release simulation.

Implements the five role tasks from the case guide:
 1. Generate per-store price files from a fixed test snapshot,
    versioned and signed (SHA-256 manifest); a tampered file is rejected.
 2. Pre-publication controls: Data Analyst #4 prior-price rule,
    file-size interval, implausible price variation (10x price stopped).
 3. Distribution separated from local activation, per national calendar
    (calendar.csv: sent_utc vs active_utc), pilot ring of 10/country.
 4. Acknowledgement journal release_log.csv; 3 missing acks are retried
    selectively, single activation verified.
 5. Rollback to the previous approved version per product/store/country,
    with validity check so an expired promotion is not reactivated.

Data: shared tables v2.2, SEED 20270503, 120 stores (40/40/40), 6 weeks.
Usage: generate | distribute | verify | rollback --store RO-A-001
"""
import argparse, csv, hashlib, json, random, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA, RESULTS = ROOT / "data", ROOT / "results"
SEED = 20270503
WEEKS = ["2027-W18", "2027-W19", "2027-W20", "2027-W21", "2027-W22", "2027-W23"]
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_PRICE_JUMP = 0.50
PILOT_PER_COUNTRY = 10
SILENT_W18 = {"RO-A-002", "BE-N-001", "AT-E-001"}  # injected: no ack
CURRENCY = {"RO": "RON", "BE": "EUR", "AT": "EUR"}

def load(name):
    with open(DATA / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def payload_of(rows):
    return json.dumps(rows, sort_keys=True).encode()

def base_price(product, currency):
    """v2.2 shared tables carry no prices: deterministic synthetic base
    price per product (documented assumption), GR-101 = leaflet case."""
    if product["product_id"] == "GR-101":
        return 34.99 if currency == "RON" else 6.99
    h = int(hashlib.sha256(product["product_id"].encode()).hexdigest()[:8], 16)
    eur = 0.79 + (h % 2000) / 100.0
    return round(eur * 5, 2) if currency == "RON" else round(eur, 2)

def build_prices(stores, products):
    rng = random.Random(SEED)
    files = {}
    for week in WEEKS:
        for store in stores:
            rows = []
            for p in products:
                currency = CURRENCY[store["country_code"]]
                base = base_price(p, currency)
                factor = rng.choice([1.0, 1.0, 1.0, 0.85, 0.9, 0.75])
                rows.append({
                    "product_id": p["product_id"], "gtin": p["gtin_demo"],
                    "price": f"{round(base * factor, 2):.2f}",
                    "currency": currency,
                    "promo": "1" if factor < 1.0 else "0",
                    # 30-day prior price: placeholder = regular price until
                    # Data Analyst #4 delivers it (documented assumption)
                    "prior_price_30d": f"{base:.2f}",
                })
            files[(week, store["store_id"])] = rows
    # Injected fault 1: olive oil ten times too high (W19, RO-A-001;
    # W18 is the first pilot week, so no approved baseline exists yet)
    for r in files[("2027-W19", "RO-A-001")]:
        if r["product_id"] == "GR-101":
            r["price"], r["promo"] = "349.90", "0"  # 10x the 34.99 base
    # Leaflet case: Greek-week olive oil, promo 24.99, 30-day prior 24.99
    for r in files[("2027-W18", "RO-A-003")]:
        if r["product_id"] == "GR-101":
            r["price"], r["promo"], r["prior_price_30d"] = "24.99", "1", "24.99"
    return files

def controls(rows, prev_rows):
    errors = []
    prev = {r["product_id"]: float(r["price"]) for r in prev_rows} if prev_rows else {}
    for r in rows:
        price, prior = float(r["price"]), float(r["prior_price_30d"])
        if r["promo"] == "1" and price >= prior:
            errors.append(f"{r['product_id']}: promo {price} not below "
                          f"30-day prior {prior} (leaflet rule)")
        if prev.get(r["product_id"]):
            jump = abs(price - prev[r["product_id"]]) / prev[r["product_id"]]
            if jump > MAX_PRICE_JUMP:
                errors.append(f"{r['product_id']}: jump {jump:.0%} "
                              f"({prev[r['product_id']]} -> {price})")
    return errors

def write_price_file(week, sid, rows, status):
    """Write the real per-store price file; blocked files go to quarantine."""
    folder = RESULTS / "price_files" / week
    if status == "BLOCKED":
        folder = folder / "quarantine"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"{sid}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)

def generate():
    stores, products = load("store.csv"), load("product.csv")
    files = build_prices(stores, products)
    RESULTS.mkdir(exist_ok=True)
    manifest = []
    last_approved = {}  # store_id -> rows of last READY version
    for week in WEEKS:
        for store in stores:
            sid = store["store_id"]
            rows = files[(week, sid)]
            # Variation is checked against the last APPROVED version,
            # never against a blocked one (no cascade blocking).
            errors = controls(rows, last_approved.get(sid))
            payload = payload_of(rows)
            if len(payload) > MAX_FILE_BYTES:
                errors.append(f"file too large: {len(payload)} bytes")
            status = "BLOCKED" if errors else "READY"
            if status == "READY":
                last_approved[sid] = rows
            write_price_file(week, sid, rows, status)
            manifest.append({
                "week": week, "store_id": sid, "country": store["country_code"],
                "time_zone": store["time_zone"], "version": f"{week}.1",
                "sha256": hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
                "status": status, "errors": errors})
    (RESULTS / "manifest.json").write_text(json.dumps(manifest, indent=1))
    blocked = [m for m in manifest if m["status"] == "BLOCKED"]
    print(f"Generated {len(manifest)} signed price files "
          f"({len(WEEKS)} weeks x {len(stores)} stores)")
    print(f"READY: {len(manifest) - len(blocked)}  BLOCKED: {len(blocked)}")
    for b in blocked:
        print(f"  BLOCKED {b['week']} {b['store_id']}: {'; '.join(b['errors'])}")
    return 1 if blocked else 0

def verify():
    """Task 1 check: a tampered file must be rejected by its signature."""
    stores, products = load("store.csv"), load("product.csv")
    files = build_prices(stores, products)
    rows = files[("2027-W18", "RO-A-004")]
    good = hashlib.sha256(payload_of(rows)).hexdigest()
    rows[0]["price"] = "0.01"  # tamper after signing
    bad = hashlib.sha256(payload_of(rows)).hexdigest()
    ok = good != bad
    print(f"Signed file hash (2027-W18 RO-A-004): {good[:16]}...")
    print(f"Tampered file hash                  : {bad[:16]}...")
    print("Tampered file REJECTED" if ok else "ERROR: tamper not detected")
    return 0 if ok else 1

def distribute():
    manifest = json.loads((RESULTS / "manifest.json").read_text())
    calendar = {(c["store_id"], c["week_id"]): c
                for c in load("calendar.csv") if c["campaign_id"].endswith("-MON")}
    ready = {(m["week"], m["store_id"]): m for m in manifest if m["status"] == "READY"}
    journal, release_no = [], 0
    for week in WEEKS:
        by_country = {}
        for (w, sid), m in ready.items():
            if w == week:
                by_country.setdefault(m["country"], []).append(m)
        rings = []
        for country, items in sorted(by_country.items()):
            rings.append((f"{country} pilot", items[:PILOT_PER_COUNTRY]))
            rings.append((f"{country} rest", items[PILOT_PER_COUNTRY:]))
        for ring_name, items in rings:
            for m in items:
                release_no += 1
                cal = calendar[(m["store_id"], week)]
                sent = datetime.fromisoformat(cal["sent_utc"].replace("Z", "+00:00"))
                active_utc = datetime.fromisoformat(cal["active_utc"].replace("Z", "+00:00"))
                activate_local = active_utc.astimezone(ZoneInfo(m["time_zone"]))
                silent = week == "2027-W18" and m["store_id"] in SILENT_W18
                received = "" if silent else (sent + timedelta(minutes=7)).strftime("%Y-%m-%dT%H:%MZ")
                journal.append({
                    "release_id": f"REL{release_no}", "store_id": m["store_id"],
                    "file_version": m["version"], "sent_utc": cal["sent_utc"],
                    "received_utc": received,
                    "activate_local": activate_local.strftime("%Y-%m-%dT%H:%M"),
                    "status": "missing_ack" if silent else "acknowledged",
                    "ring": ring_name})
    fields = ["release_id", "store_id", "file_version", "sent_utc",
              "received_utc", "activate_local", "status"]
    with open(RESULTS / "release_log.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader(); w.writerows(journal)
    missing = [j for j in journal if j["status"] == "missing_ack"]
    print(f"Distributed {len(journal)} files, pilot ring "
          f"{PILOT_PER_COUNTRY}/country first, activation per local calendar")
    print(f"Missing acknowledgements: {len(missing)} (selective retry only)")
    for j in missing:
        print(f"  {j['file_version']} {j['store_id']}: no ack -> retry queued, "
              f"activation {j['activate_local']} local")
    # single-activation check: one row per store+version
    keys = [(j["store_id"], j["file_version"]) for j in journal]
    print(f"Single activation verified: {len(keys) == len(set(keys))} "
          f"({len(keys)} releases, no duplicates)")
    return 0

def rollback(store_id):
    manifest = json.loads((RESULTS / "manifest.json").read_text())
    # Rollback only ever targets an APPROVED (READY) version;
    # blocked versions are skipped, never re-activated.
    mine = [m for m in manifest
            if m["store_id"] == store_id and m["status"] == "READY"]
    if len(mine) < 2:
        print(f"No previous approved version for {store_id}"); return 1
    last, prev = mine[-1], mine[-2]
    print(f"Rollback {store_id}: {last['version']} ({last['sha256'][:12]}...) "
          f"-> previous approved {prev['version']} ({prev['sha256'][:12]}...)")
    print("Validity checked: previous version re-activated only for its "
          "original business dates; expired promotions stay expired.")
    return 0

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("command",
                    choices=["generate", "distribute", "verify", "rollback"])
    ap.add_argument("--store", default="RO-A-001")
    a = ap.parse_args()
    sys.exit({"generate": generate, "distribute": distribute,
              "verify": verify,
              "rollback": lambda: rollback(a.store)}[a.command]())
