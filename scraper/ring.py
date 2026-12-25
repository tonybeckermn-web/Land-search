"""Western-Minnesota ring: tax-forfeited parcels listed on Public Surplus by counties within RADIUS_MI of Maple Grove,
southwest through northwest. Only parcels of MIN_ACRES or more are kept.

Public Surplus pages rarely print acreage, so size comes from (1) acres printed in the text, else (2) the legal
description (quarter-quarter fractions, e.g. 'SW1/4 OF NW1/4' = 40 acres). A legal with 'EXCEPT' or 'PART OF' is
only an upper bound, so such a parcel is kept only if its upper bound passes, and is marked 'estimated'.
Location comes from the PLSS section (BLM national PLSS service); the outline is the part of the section the legal names,
which is approximate. Everything here is a lead to confirm with the county."""
import math
import re

MAPLE_GROVE = (45.0725, -93.4558)
RADIUS_MI = 200
SECTOR = (110, 355)          # compass bearings from Maple Grove: southeast, south, southwest, west, northwest, north-northwest
MIN_ACRES = 10
PS_BASE = "https://www.publicsurplus.com/sms/all,mn/"
BLM = "https://gis.blm.gov/arcgis/rest/services/Cadastral/BLM_Natl_PLSS_CadNSDI/MapServer"

# approximate county centres (lat, lng) for western Minnesota
CENTROIDS = {
    "Rice": (44.35, -93.30), "Dakota": (44.67, -93.07), "Goodhue": (44.41, -92.72), "Wabasha": (44.28, -92.23),
    "Winona": (44.00, -91.78), "Olmsted": (44.00, -92.40), "Dodge": (44.02, -92.87), "Mower": (43.67, -92.75),
    "Fillmore": (43.68, -92.09), "Houston": (43.67, -91.50), "Freeborn": (43.68, -93.35),
    "Wright": (45.17, -93.97), "Carver": (44.82, -93.80), "Sherburne": (45.44, -93.77), "McLeod": (44.82, -94.27),
    "Meeker": (45.12, -94.52), "Stearns": (45.55, -94.61), "Sibley": (44.58, -94.23), "Le Sueur": (44.37, -93.73),
    "Nicollet": (44.35, -94.25), "Scott": (44.65, -93.53), "Kandiyohi": (45.15, -95.00), "Renville": (44.72, -94.95),
    "Morrison": (46.01, -94.27), "Todd": (46.07, -94.90), "Benton": (45.70, -93.80), "Mille Lacs": (45.93, -93.63),
    "Crow Wing": (46.48, -94.32), "Cass": (46.95, -94.35), "Pope": (45.58, -95.45), "Swift": (45.28, -95.68),
    "Chippewa": (45.06, -95.57), "Stevens": (45.59, -95.90), "Big Stone": (45.30, -96.43), "Lac qui Parle": (45.0, -96.17),
    "Yellow Medicine": (44.72, -95.87), "Lincoln": (44.42, -96.27), "Lyon": (44.41, -95.84), "Redwood": (44.41, -95.25),
    "Brown": (44.24, -94.73), "Watonwan": (43.97, -94.61), "Blue Earth": (44.03, -94.07), "Cottonwood": (44.0, -95.18),
    "Murray": (44.02, -95.77), "Douglas": (45.93, -95.45), "Grant": (45.93, -96.0), "Traverse": (45.77, -96.47),
    "Wilkin": (46.37, -96.47), "Otter Tail": (46.40, -95.72), "Wadena": (46.58, -95.02), "Becker": (46.93, -95.67),
    "Hubbard": (47.10, -94.92), "Aitkin": (46.60, -93.42), "Kanabec": (45.95, -93.30), "Isanti": (45.56, -93.30),
    "Martin": (43.67, -94.55), "Faribault": (43.68, -93.95), "Waseca": (44.02, -93.59), "Steele": (44.02, -93.22),
}


def dist_bearing(lat, lng):
    la1, lo1, la2, lo2 = map(math.radians, (*MAPLE_GROVE, lat, lng))
    dl = lo2 - lo1
    a = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dl / 2) ** 2
    d = 3958.8 * 2 * math.asin(math.sqrt(a))
    y = math.sin(dl) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)
    return d, (math.degrees(math.atan2(y, x)) + 360) % 360


def ring_counties():
    out = {}
    for name, (lat, lng) in CENTROIDS.items():
        d, b = dist_bearing(lat, lng)
        if d <= RADIUS_MI and SECTOR[0] <= b <= SECTOR[1]:
            out[name] = round(d)
    return out


COUNTY_RE = None


def county_regex():
    global COUNTY_RE
    names = sorted(ring_counties(), key=len, reverse=True)
    COUNTY_RE = re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r")\s+(?:County|COUNTY|CTY)\b", re.I)
    return COUNTY_RE


# ---------------------------------------------------------------- size from text / legal description
ACRE_TXT = re.compile(r"(?:Lot Size \(Acres\):\s*|(?<![\d.]))(\d{1,4}\.\d+|\.\d+|\d{1,4})\s*(?:AC\b|ACRES?\b|\+/-\s*acres?)", re.I)
PART = {"N": ("n", 0.5), "S": ("s", 0.5), "E": ("e", 0.5), "W": ("w", 0.5)}
QTR = re.compile(r"\b(NE|NW|SE|SW)\s*(?:1/4|¼|QUARTER)", re.I)
HALF = re.compile(r"\b([NSEW])\s*(?:1/2|½|HALF)\b", re.I)
QUAL = re.compile(r"\b(EXC(?:EPT|\.)?|EX\b|LESS|PT\b|PART|LYING|BEG|COM\b|THAT PART|PRT)\b", re.I)
PLSS_TXT = re.compile(r"(?:SECT?(?:ION)?[-\s:]*(\d{1,2}).{0,12}?TWP?[-\s:]*(\d{2,3}).{0,12}?RANGE?[-\s:]*(\d{2,3}))", re.I)
PLSS_TAIL = re.compile(r"\b(\d{1,2})\s+(1[0-9]{2})\s+(\d{2})\b")   # '15 137 26' as printed after the legal


def parse_plss(text):
    m = PLSS_TXT.search(text)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = PLSS_TAIL.search(text)
    if m and 1 <= int(m.group(1)) <= 36:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    return None


def fractions(legal):
    """Ordered list of subdivisions named in the legal, largest to smallest as written right-to-left.
    Returns (steps, ok): steps like ['SW','NW'] = SW1/4 of NW1/4 (smallest first as written)."""
    toks = []
    for m in re.finditer(r"\b(NE|NW|SE|SW)\s*(?:1/4|¼|QUARTER)|\b([NSEW])\s*(?:1/2|½|HALF)\b", legal, re.I):
        toks.append(m.group(1).upper() if m.group(1) else m.group(2).upper() + "H")
    return toks


def acres_from_legal(legal):
    """(acres, exact). Section = 640 ac. Each quarter divides by 4, each half by 2."""
    toks = fractions(legal)
    if not toks:
        return None, False
    ac = 640.0
    for t in toks:
        ac /= 2 if t.endswith("H") else 4
    exact = not QUAL.search(legal)
    return ac, exact


LOT_ACRES = re.compile(r"Lot Size \(Acres\):\s*(\d{1,4}\.\d+|\.\d+|\d{1,4})", re.I)


def parse_size(text, legal):
    m = LOT_ACRES.search(text) or LOT_ACRES.search(legal) or ACRE_TXT.search(legal) or ACRE_TXT.search(text)
    if m:
        return float(m.group(1)), True, "printed in the listing"
    ac, exact = acres_from_legal(legal)
    if ac is not None:
        return ac, exact, ("from the legal description" if exact else "upper bound from the legal description (part of that area)")
    return None, False, ""


# ---------------------------------------------------------------- Public Surplus pages
def clean(html):
    s = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&prime;", "'").replace("&rsquo;", "'")
    return re.sub(r"\s+", " ", s).strip()


def money(s):
    return float(s.replace(",", ""))


def parse_auction(aid, html, title):
    text = clean(html)
    i = text.find("Add to Watch List")
    body = text[i + 17:] if i >= 0 else text
    cut = re.search(r"Disclaimer|Buyer Premium|Payment Process|ALL LAND SALES", body)
    desc = body[:cut.start()] if cut else body[:900]
    desc = re.sub(r"^\s*Description\s*", "", desc).strip()
    pm = re.search(r"Parcel (?:Number|ID|#)[:\s]*([0-9A-Za-z.\-]+)", desc) or re.search(r"Parcel\s+([0-9][0-9A-Za-z.\-]+)", title)
    pin = pm.group(1) if pm else aid
    lm = re.search(r"Legal Description[:\s]*(.*?)(?:Property Address|Estimated Market|Starting Bid|Parcel Number|$)", desc)
    legal = lm.group(1).strip() if lm else re.sub(r"Parcel Number.*", "", desc).strip()
    am = re.search(r"Property Address[:\s]*(.*?)(?:Estimated Market|Starting Bid|$)", desc)
    price = None
    for pat in (r"Starting Bid[:\s]*\$\s*([\d,]+(?:\.\d\d)?)", r"Price[:\s]*\$\s*([\d,]+(?:\.\d\d)?)", r"Estimated Market Value[^$]*\$\s*([\d,]+(?:\.\d\d)?)",
                r"Minimum Bid[:\s]*\$\s*([\d,]+(?:\.\d\d)?)", r"Initial Price[:\s]*\$\s*([\d,]+(?:\.\d\d)?)"):
        m = re.search(pat, text)
        if m:
            price = money(m.group(1))
            break
    m = county_regex().search(title) or county_regex().search(text)
    county = None
    if m:
        want = m.group(1).lower()
        county = next((n for n in CENTROIDS if n.lower() == want), None)
    acres, exact, how = parse_size(desc, legal)
    return {"aid": aid, "title": title, "county": county, "pin": pin, "legal": legal, "address": (am.group(1).strip() if am else ""),
            "price": price, "acres": acres, "exact": exact, "acres_how": how, "plss": parse_plss(desc + " " + legal),
            "bare": bool(re.search(r"BARE LAND", desc, re.I))}


def list_auctions(session):
    rows = {}
    for cat in (15, 1506):
        for page in range(1, 25):
            r = session.get(f"{PS_BASE}browse/cataucs?catid={cat}&page={page}", timeout=60)
            r.raise_for_status()
            new = 0
            for tr in re.findall(r"<tr[^>]*>.*?</tr>", r.text, re.S):
                m = re.search(r"auc=(\d+)", tr)
                if m and m.group(1) not in rows:
                    t = clean(tr)
                    title = re.sub(r"^\d+\s+", "", t).split(" MN ")[0].strip()
                    rows[m.group(1)] = title[:200]
                    new += 1
            if not new:
                break
    return rows


def fetch_candidates(session):
    """Parsed auctions that belong to a ring county. Raises if the list looks broken."""
    rows = list_auctions(session)
    if len(rows) < 15:
        raise RuntimeError(f"Public Surplus list returned only {len(rows)} auctions; layout may have changed")
    rx = county_regex()
    out, scanned = [], 0
    for aid, title in rows.items():
        if not re.search(r"tax|forfeit|parcel|county", title, re.I):
            continue
        try:
            r = session.get(f"{PS_BASE}auction/view?auc={aid}", timeout=60)
            r.raise_for_status()
        except Exception:
            continue
        scanned += 1
        a = parse_auction(aid, r.text, title)
        if a["county"] and rx.search(title + " " + clean(r.text)[:6000]):
            out.append(a)
    return out, {"listed": len(rows), "scanned": scanned, "in_ring": len(out)}


# ---------------------------------------------------------------- location (PLSS section -> approximate outline)
def section_polygon(session, plss, cache):
    """Outline of one PLSS section from the BLM national service (layer 2 = PLSS Section).
    Township/range ids are the number times ten, e.g. T48N R24W -> MN050480N0240W0. All sections of the
    township are fetched and the wanted one is picked by number, so the exact id format is not critical."""
    global LAST_ERROR
    sec, twp, rng = plss
    key = (sec, twp, rng)
    if key in cache:
        return cache[key]
    poly = None
    try:
        for where in (f"PLSSID LIKE 'MN05{twp * 10:04d}N{rng * 10:04d}W%'", f"PLSSID LIKE 'MN%{twp * 10:04d}N{rng * 10:04d}W%'"):
            r = session.get(f"{BLM}/2/query", params={"where": where, "outFields": "PLSSID,FRSTDIVNO", "returnGeometry": "true",
                                                      "outSR": 4326, "f": "geojson", "resultRecordCount": 80}, timeout=60).json()
            for f in r.get("features") or []:
                n = re.sub(r"\D", "", str(f["properties"].get("FRSTDIVNO") or ""))
                if n and int(n) == sec and f.get("geometry"):
                    g = f["geometry"]
                    poly = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
                    break
            if poly:
                break
        if not poly:
            LAST_ERROR = f"no section {sec} for T{twp} R{rng} in BLM data"
    except Exception as e:
        LAST_ERROR = repr(e)[:200]
    cache[key] = poly
    return poly


LAST_ERROR = ""


def sub_box(poly, legal):
    """Rectangle for the part of the section the legal names (approximate: assumes a square section)."""
    xs, ys = [c[0] for c in poly], [c[1] for c in poly]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    toks = fractions(legal)
    for t in reversed(toks):                     # the legal reads smallest-first, so apply from the right
        xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
        if t == "NE": x0, y0 = xm, ym
        elif t == "NW": x1, y0 = xm, ym
        elif t == "SE": x0, y1 = xm, ym
        elif t == "SW": x1, y1 = xm, ym
        elif t == "NH": y0 = ym
        elif t == "SH": y1 = ym
        elif t == "EH": x0 = xm
        elif t == "WH": x1 = xm
    ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
    return {"type": "Polygon", "coordinates": [ring]}, (y0 + y1) / 2, (x0 + x1) / 2


# ---------------------------------------------------------------- build properties
def slug(name):
    return "ps_" + re.sub(r"[^a-z]+", "_", name.lower()).strip("_")


def build(session, min_acres=MIN_ACRES):
    """Return (props, counties_meta, report). Props already pass the size rule."""
    cands, stats = fetch_candidates(session)
    cache, props, small, unsized, unverified = {}, [], 0, 0, 0
    # health check of the location service, using a known section, so a broken lookup shows up in the report
    probe = section_polygon(session, (15, 137, 26), {})
    stats["counties_searched"] = sorted(c if isinstance(c, str) else c[0] for c in ring_counties())
    stats["plss_probe"] = "ok" if probe else ("failed " + LAST_ERROR if LAST_ERROR else "failed: no matching section returned")
    for a in cands:
        if a["acres"] is None:
            unsized += 1
            continue
        if a["acres"] < min_acres:
            small += 1
            continue
        if not a["exact"]:                  # 'part of' / 'except' legals: the size is only an upper bound, so it is not trusted
            unverified += 1
            continue
        geom = lat = lng = None
        if a["plss"]:
            poly = section_polygon(session, a["plss"], cache)
            if poly:
                geom, lat, lng = sub_box(poly, a["legal"])
        key = slug(a["county"])
        props.append({
            "id": f"{key}-{a['pin']}", "county": a["county"], "county_key": key, "sale_type": "Online auction (Public Surplus)",
            "tract": a["pin"], "pin": a["pin"], "all_pins": [a["pin"]],
            "acres": round(a["acres"], 2), "acres_from_gis": False,
            "acres_note": "" if a["exact"] and "printed" in a["acres_how"] else ("Estimated " + a["acres_how"]),
            "jurisdiction": "", "appraised": a["price"], "specials": 0.0, "price": a["price"], "timber": 0.0,
            "remarks": "", "description": a["legal"], "address": a["address"], "lake": "", "owner_check": "",
            "lat": lat, "lng": lng, "geometry": geom, "geometry_note": "Approximate outline from the legal description" if geom else "",
            "parse_ok": a["price"] is not None,
            "source_url": f"{PS_BASE}auction/view?auc={a['aid']}",
        })
    counties = {}
    for p in props:
        counties[p["county_key"]] = {"name": p["county"], "map_url": "https://www.publicsurplus.com/sms/browse/home",
                                     "property_search": "https://www.publicsurplus.com/sms/browse/home",
                                     "auction_url": "https://www.publicsurplus.com/sms/browse/home",
                                     "sale_page": "https://www.publicsurplus.com/sms/browse/home"}
    stats.update({"kept": len(props), "under_min_acres": small, "no_size": unsized, "size_unverified": unverified})
    return props, counties, stats
