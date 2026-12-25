#!/usr/bin/env python3
"""Tax-forfeited land scraper.

Run:  python scraper/scrape.py            (all counties)
      python scraper/scrape.py crow_wing  (one county)

For each county it: finds the current sale list on the county's sale page,
downloads and parses it, looks up each parcel's polygon on the county's public
GIS layer, merges the result into docs/data/properties.json (tracking when each
tract first appeared), and writes a short change report to docs/data/changes.json.

Exit codes: 0 ok, 2 parse looked broken (nothing overwritten).
"""
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

import requests

import access
import ring
import own

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
PROPS = DATA / "properties.json"
CHANGES = DATA / "changes.json"
UA = {"User-Agent": "forfeit-finder/1.0 (personal research tool)"}
TODAY = dt.date.today().isoformat()
KEEP_REMOVED_DAYS = 30
MIN_TRACTS = 20  # below this the parse is assumed broken
MIN_ACRES = 10   # RULE: tracts smaller than this are dropped (override per county with "min_acres")

COUNTIES = {
    "crow_wing": {
        "name": "Crow Wing",
        "sale_page": "https://crowwing.gov/475",
        # Fallback if the page layout changes and the link text is not found.
        "fallback_pdf": "https://crowwing.gov/DocumentCenter/View/23837",
        "link_words": ["tract list", "over the counter", "over-the-counter"],
        "parcel_layer": "https://gis.crowwing.us/cwc_external_main/rest/services/Public_pro/MapServer/0",
        "parcel_pin_field": "PIN",
        # used by the access check (see access.py)
        "road_layer": "https://gis.crowwing.us/cwc_external_main/rest/services/Public_pro/MapServer/6",
        "row_layer": "https://gis.crowwing.us/cwc_external_main/rest/services/Public_pro/MapServer/38",
        "public_layers": {  # land-ownership group: who owns the land next to a tract
            "state": "https://gis.crowwing.us/cwc_external_main/rest/services/Public_pro/MapServer/62",
            "federal": "https://gis.crowwing.us/cwc_external_main/rest/services/Public_pro/MapServer/61",
            "county": "https://gis.crowwing.us/cwc_external_main/rest/services/Public_pro/MapServer/59",
            "municipal": "https://gis.crowwing.us/cwc_external_main/rest/services/Public_pro/MapServer/60",
        },
        "road_name_field": "FULL_NAME",
        "road_class_field": "RDCODE",
        "map_url": "https://experience.arcgis.com/experience/3bb15d1aa96d46de81d352bc330dcd95/page/Home/",
        "property_search": "http://propertyinformation.crowwing.gov/",
        "auction_url": "https://www.publicsurplus.com/sms/browse/home",
    },
}

# ---------------------------------------------------------------- parsing
MONEY = re.compile(r"\$\s?([\d,]+\.\d\d)")
ROW = re.compile(r"^(?P<tract>[A-Z]\d{1,2}|\d{1,3}-\d{2})\s+(?:(?P<acres>\d{1,4}(?:\.\d+)?)\s+)?(?P<rest>.*)$")
PIN8 = re.compile(r"\b(\d{8})\b")
SECTION = re.compile(
    r"^(?:\d{4}\s+Over the Counter List\s+[\d/]+\s+)?"
    r"((?:CITY OF|CITY|TOWNSHIP OF)\s+[A-Z .'-]+|[A-Z .'-]+\s+(?:TOWNSHIP|TWP))\s*$"
)


def money(s):
    return float(s.replace(",", ""))


def split_amounts(amts):
    """Return (appraised, specials, price, timber, consistent) from the $ values on a row.

    Columns are appraised, specials, sales price, timber; blank cells are missing, so the
    layout is worked out from the count and the arithmetic. The printed sales price is
    trusted even when it differs from appraised + specials (the county sometimes discounts);
    `consistent` is False then so it shows up in the run report.
    """
    a = amts
    ok = lambda x, y: abs(x - y) < 0.02
    n = len(a)
    if n >= 4:
        return a[0], a[1], a[2], a[3], ok(a[0] + a[1], a[2])
    if n == 3:
        if ok(a[0] + a[1], a[2]):
            return a[0], a[1], a[2], None, True
        if ok(a[0], a[1]):                 # appraised, price, timber
            return a[0], 0.0, a[1], a[2], True
        if a[1] == 0:                      # appraised, $0 specials, price
            return a[0], 0.0, a[2], None, ok(a[0], a[2])
        return a[0], None, a[1], a[2], False
    if n == 2:
        return a[0], 0.0, a[1], None, ok(a[0], a[1])
    if n == 1:
        return a[0], None, a[0], None, False
    return None, None, None, None, False


HEADER_JUNK = re.compile(r"^(approx\.?|lot size.*|tract\s+description.*|timber|value|\(acres\)|page \d+.*|tax forfeit.*|this list.*|crow wing county.*|\d{4} over the counter.*)$", re.I)
ACRES_BEFORE_PIN = re.compile(r"(?<![\d$,.])(\d{1,4}(?:\.\d{1,2})?)\s*(?=\d{8}\b)")
ACRES_ANY = re.compile(r"(?<![\d$,.])(\d{1,4}\.\d{1,2})(?![\d,])")


def clean_remarks(txt):
    txt = MONEY.sub("", txt)
    txt = re.sub(r"\(none listed\)|\bn/a\b", "", txt, flags=re.I)
    txt = " ".join(t for t in txt.split() if t.strip("&,"))
    return re.sub(r"\s+", " ", txt).strip(" -,")


def parse_otc_text(pages_text):
    """Parse the plain text of the list. Used for rows the table reader cannot place.

    Tall rows are printed with the tract id on the middle line, the amounts on that same line, and the
    parcel numbers spread over the lines just before it, so those lines are buffered.
    """
    rows, section, buf = [], "", []
    for text in pages_text:
        for raw in text.splitlines():
            line = re.sub(r"^\d{4} Over the Counter List\s+[\d/]+\s*", "", raw.strip(), flags=re.I)
            if not line or HEADER_JUNK.match(line):
                continue
            m = SECTION.match(line)
            if m and not ROW.match(line):
                section = m.group(1).title().replace("Of", "of")
                buf = []
                continue
            m = ROW.match(line)
            if not m or "$" not in line:
                buf = (buf + [line])[-4:]
                continue
            head, _, tail = line.partition("$")
            tail = "$" + tail
            pins = []
            for b in buf:                       # parcel numbers printed on the lines above
                if "TRACT:" in b:
                    pins += PIN8.findall(b.split("TRACT:", 1)[1])
                elif b.rstrip().endswith(","):
                    pins += PIN8.findall(b)
            pins += PIN8.findall(head)
            if not pins:
                buf = []
                continue
            body = head[m.end("tract"):]        # never read the tract id itself as acreage
            am = ACRES_BEFORE_PIN.search(body)
            if am:
                acres = float(am.group(1))
            else:
                cands = ACRES_ANY.findall(body)
                acres = float(cands[-1]) if cands else None
            amts = [money(x) for x in MONEY.findall(tail)]
            appr, spec, price, timber, ok = split_amounts(amts)
            rows.append({
                "tract": m.group("tract"), "acres": acres, "pins": list(dict.fromkeys(pins)),
                "jurisdiction": section, "appraised": appr, "specials": spec, "price": price,
                "timber": timber, "remarks": clean_remarks(tail), "legal": "",   # tall rows come out jumbled in the text; the county map's legal is used instead
                "parse_ok": ok, "from": "text",
            })
            buf = []
    return rows


TRACT_ID = re.compile(r"^(?:[A-Z]\d{1,2}|\d{1,3}-\d{2})$")


def _money_cell(c):
    m = MONEY.findall(c or "")
    return [money(x) for x in m]


def parse_otc_tables(content):
    """Read the list as tables (clean for most rows). Rows pdfplumber cannot split cleanly are skipped
    here and picked up by the text reader."""
    import pdfplumber
    rows, section = [], ""
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages:
            for tb in page.extract_tables():
                for r in tb:
                    if not r or len(r) < 9:
                        continue
                    c = [(x or "").strip() for x in r]
                    if c[0] and not any(c[1:]):
                        section = c[0].title().replace("Of", "of") if c[0].upper() == c[0] else section
                        continue
                    if not TRACT_ID.match(c[0]) or not PIN8.search(c[3]):
                        continue
                    vals = [v for col in (c[4], c[5], c[6]) for v in _money_cell(col)]
                    timber = (_money_cell(c[8]) or [None])[0]
                    appr, spec, price, _, ok = split_amounts(vals)
                    try:
                        acres = float(c[2]) if c[2] else None
                    except ValueError:
                        acres = None
                    rows.append({
                        "tract": c[0], "acres": acres, "pins": list(dict.fromkeys(PIN8.findall(c[3]))),
                        "jurisdiction": section, "appraised": appr, "specials": spec, "price": price,
                        "timber": timber, "remarks": re.sub(r"\s+", " ", c[7]).strip(), "legal": re.sub(r"\s+", " ", c[1]).strip(),
                        "parse_ok": ok, "from": "table",
                    })
    return rows


def parse_list(content, pages_text):
    """Table rows first, then any tract only the text reader found."""
    try:
        t = parse_otc_tables(content)
    except Exception as e:                      # e.g. pdfplumber layout surprise: fall back to text only
        print("table reader failed:", e)
        t = []
    seen = {r["tract"] for r in t}
    return t + [r for r in parse_otc_text(pages_text) if r["tract"] not in seen]


def pdf_pages_text(content):
    import pdfplumber
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        return [(p.extract_text() or "") for p in pdf.pages]


# ---------------------------------------------------------------- discovery
def find_pdf_links(county):
    """Return (otc_pdf_url, all_document_links) from the county sale page."""
    r = requests.get(county["sale_page"], headers=UA, timeout=30)
    r.raise_for_status()
    links = re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', r.text, flags=re.S | re.I)
    docs = []
    for href, label in links:
        label = re.sub(r"<[^>]+>", "", label).strip()
        if "DocumentCenter/View" in href:
            docs.append({"url": urljoin(county["sale_page"], href), "label": label})
    otc = None
    for d in docs:
        if any(w in d["label"].lower() for w in county["link_words"]):
            otc = d["url"]
            break
    return otc or county["fallback_pdf"], docs


# ---------------------------------------------------------------- geocoding
def ring_centroid(ring):
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
        f = x0 * y1 - x1 * y0
        a += f
        cx += (x0 + x1) * f
        cy += (y0 + y1) * f
    if abs(a) < 1e-14:
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        return sum(xs) / len(xs), sum(ys) / len(ys)
    return cx / (3 * a), cy / (3 * a)


def simplify(geom, nd=5):
    def r(ring):
        out = []
        for x, y in ring:
            p = [round(x, nd), round(y, nd)]
            if not out or p != out[-1]:
                out.append(p)
        return out
    if geom["type"] == "Polygon":
        return {"type": "Polygon", "coordinates": [r(g) for g in geom["coordinates"]]}
    if geom["type"] == "MultiPolygon":
        return {"type": "MultiPolygon", "coordinates": [[r(g) for g in poly] for poly in geom["coordinates"]]}
    return geom


def geom_centroid(geom):
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    ring = max((p[0] for p in polys), key=len)
    lng, lat = ring_centroid(ring)
    return round(lat, 6), round(lng, 6)


def geocode(county, pins):
    """pin -> {lat,lng,geometry,attrs}. Queries the county's public parcel layer."""
    out, pin_f = {}, county["parcel_pin_field"]
    pins = sorted(set(pins))
    for i in range(0, len(pins), 40):
        batch = pins[i:i + 40]
        where = f"{pin_f} IN ({','.join(repr(p) for p in batch)})"
        r = requests.get(
            county["parcel_layer"] + "/query",
            params={"where": where, "outFields": "PIN,TDTDNM,PHYSADDR,PHYSCITY,Acres,LEGAL,PLDESC,LOTNBR,BLOCKNBR,APLAKN,LKLAKD,ESTTOTVAL,OWNAME",
                    "returnGeometry": "true", "outSR": 4326, "f": "geojson"},
            headers=UA, timeout=60,
        )
        r.raise_for_status()
        for f in r.json().get("features", []):
            g, a = f.get("geometry"), f.get("properties", {})
            if not g:
                continue
            lat, lng = geom_centroid(g)
            out[str(a.get("PIN"))] = {"lat": lat, "lng": lng, "geometry": simplify(g), "attrs": a}
    return out


# ---------------------------------------------------------------- merge
def load_existing():
    if PROPS.exists():
        return json.loads(PROPS.read_text())
    return {"properties": []}


def combine(infos):
    """One geometry (Polygon or MultiPolygon) from several parcels of the same tract."""
    polys = []
    for g in (i["geometry"] for i in infos):
        polys += [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    geom = {"type": "Polygon", "coordinates": polys[0]} if len(polys) == 1 else {"type": "MultiPolygon", "coordinates": polys}
    lat, lng = geom_centroid(geom)
    return geom, lat, lng


def build_county(key, county, fetch=requests.get, geocoder=geocode):
    pdf_url, docs = find_pdf_links(county)
    r = fetch(pdf_url, headers=UA, timeout=90)
    r.raise_for_status()
    (ROOT / "debug").mkdir(exist_ok=True)
    (ROOT / "debug" / f"{key}_list.pdf").write_bytes(r.content)  # latest copy, for checking the parse
    pages = pdf_pages_text(r.content)
    (ROOT / "debug").mkdir(exist_ok=True)
    (ROOT / "debug" / f"{key}_raw_text.txt").write_text("\n\n=====PAGE=====\n".join(pages))  # lets a human check the parse
    rows = parse_list(r.content, pages)
    sha = hashlib.sha256(r.content).hexdigest()[:16]
    min_acres = county.get("min_acres", MIN_ACRES)
    # Only look up tracts that could pass the size rule (or whose acreage the list leaves blank).
    wanted = [row for row in rows if row["acres"] is None or row["acres"] >= min_acres]
    geo = geocoder(county, [p for row in wanted for p in row["pins"]])
    props, too_small = [], 0
    for row in wanted:
        infos = [geo[p] for p in row["pins"] if p in geo]
        gis_acres = sum(float(i["attrs"].get("Acres") or 0) for i in infos) or None
        acres = row["acres"] if row["acres"] is not None else (round(gis_acres, 2) if gis_acres else None)
        if acres is None or acres < min_acres:
            too_small += 1
            continue
        a = infos[0]["attrs"] if infos else {}
        geom, lat, lng = combine(infos) if infos else (None, None, None)
        pin = row["pins"][0]
        legal = str(a.get("PLDESC") or "").strip()
        lot = f"Lot {a['LOTNBR']}" if a.get("LOTNBR") else ""
        blk = f"Block {a['BLOCKNBR']}" if a.get("BLOCKNBR") else ""
        description = row.get("legal") or ", ".join(x for x in [str(a.get("LEGAL") or "").strip(), legal, lot, blk] if x)
        props.append({
            "id": f"{key}-{pin}",
            "county": county["name"], "county_key": key,
            "sale_type": "Over the counter",
            "tract": row["tract"], "pin": pin, "all_pins": row["pins"],
            "acres": acres, "acres_from_gis": row["acres"] is None,
            "jurisdiction": row["jurisdiction"] or str(a.get("TDTDNM") or "").strip().title(),
            "appraised": row["appraised"], "specials": row["specials"],
            "price": row["price"], "timber": row["timber"],
            "remarks": row["remarks"],
            "description": description,
            "address": str(a.get("PHYSADDR") or "").strip(),
            "lake": str(a.get("LKLAKD") or "").strip(),
            "owner_check": str(a.get("OWNAME") or "").strip(),
            "lat": lat, "lng": lng, "geometry": geom,
            "parse_ok": row["parse_ok"],
            "source_url": pdf_url,
        })
    session = requests.Session()
    session.headers.update(UA)
    for p in props:
        p["access"] = access.assess(county, p, session)
    return props, {"pdf_url": pdf_url, "pdf_sha": sha, "docs": docs,
                   "parsed": len(rows), "too_small": len(rows) - len(wanted) + too_small}


def county_min_acres():
    return MIN_ACRES


def merge(old_props, new_props, county_key, source):
    old = {p["id"]: p for p in old_props if p.get("county_key") == county_key}
    others = [p for p in old_props if p.get("county_key") != county_key]
    seen, added, removed, changed = set(), [], [], []
    for p in new_props:
        seen.add(p["id"])
        o = old.get(p["id"])
        if o and o.get("status") != "removed":
            p["first_seen"] = o.get("first_seen", TODAY)
            if (o.get("price"), o.get("appraised")) != (p["price"], p["appraised"]):
                changed.append({"id": p["id"], "from": o.get("price"), "to": p["price"]})
        else:
            p["first_seen"] = TODAY
            added.append(p["id"])
        p["status"] = "available"
    kept_removed = []
    for pid, o in old.items():
        if pid in seen:
            continue
        if o.get("status") != "removed":
            o["status"], o["removed_date"] = "removed", TODAY
            removed.append(pid)
        age = (dt.date.fromisoformat(TODAY) - dt.date.fromisoformat(o.get("removed_date", TODAY))).days
        if age <= KEEP_REMOVED_DAYS:
            kept_removed.append(o)
    return others + new_props + kept_removed, {"added": added, "removed": removed, "price_changed": changed}


def main(argv):
    keys = argv[1:] or list(COUNTIES)
    existing = load_existing()
    before = json.loads(json.dumps(existing))   # untouched copy: merge() edits the old records in place
    props, report, meta = existing["properties"], {}, existing.get("sources", {})
    for key in keys:
        county = COUNTIES[key]
        new_props, src = build_county(key, county)
        prev_parsed = meta.get(key, {}).get("parsed")
        if src["parsed"] < MIN_TRACTS or (prev_parsed and src["parsed"] < 0.5 * prev_parsed):
            print(f"[{key}] parsed only {src['parsed']} tracts (had {prev_parsed}); format may have changed. Not overwriting.")
            return 2
        bad = [p["tract"] for p in new_props if not p["parse_ok"]]
        no_geo = [p["tract"] for p in new_props if p["lat"] is None]
        props, rep = merge(props, new_props, key, src)
        rep.update({"parsed": src["parsed"], "kept": len(new_props), "under_min_acres": src["too_small"], "amount_check_failed": bad, "no_parcel_match": no_geo})
        # Any document links on the sale page we have never seen = a new release.
        known = set(meta.get(key, {}).get("known_docs", []))
        fresh = [d for d in src["docs"] if d["url"] not in known]
        rep["new_documents"] = [] if not known else fresh
        meta[key] = {"pdf_url": src["pdf_url"], "pdf_sha": src["pdf_sha"], "parsed": src["parsed"],
                     "known_docs": sorted({d["url"] for d in src["docs"]} | known)}
        report[key] = rep
        print(f"[{key}] read {src['parsed']}, kept {len(new_props)} (>= {county.get('min_acres', MIN_ACRES)} ac); +{len(rep['added'])} new, -{len(rep['removed'])} gone; "
              f"{len(no_geo)} without map match; {len(bad)} amount checks failed")
    extra_counties = {k: v for k, v in (existing.get("counties") or {}).items() if k.startswith("ps_")}
    try:
        rs = requests.Session()
        rs.headers.update(UA)
        rprops, rcounties, rstats = [], {}, {}
        try:
            rprops, rcounties, rstats = ring.build(rs, county_min_acres())
        except Exception as e:
            print(f"[ring] Public Surplus skipped this run: {e!r}")
            rstats = {**(meta.get("ring") or {}), "last_error": repr(e)[:300], "last_error_date": TODAY}
        try:
            oprops, ocounties, ostats = own.build(rs, county_min_acres())
            rprops, rcounties = rprops + oprops, {**rcounties, **ocounties}
            rstats["own"] = ostats
        except Exception as e:
            rstats["own"] = {"error": repr(e)[:200]}
        extra_counties.update(rcounties)
        for key in sorted({p["county_key"] for p in props if str(p.get("county_key", "")).startswith("ps_")} | set(rcounties)):
            props, rep = merge(props, [p for p in rprops if p["county_key"] == key], key, {})
            report[key] = rep
        meta["ring"] = rstats
        print(f"[ring] {rstats}")
    except Exception as e:
        print(f"[ring] skipped this run, existing data kept: {e!r}")
        meta["ring"] = {**(meta.get("ring") or {}), "last_error": repr(e)[:300], "last_error_date": TODAY}
    DATA.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "counties": {k: {"name": COUNTIES[k]["name"], "map_url": COUNTIES[k]["map_url"],
                         "property_search": COUNTIES[k]["property_search"],
                         "auction_url": COUNTIES[k]["auction_url"],
                         "sale_page": COUNTIES[k]["sale_page"],
                         "parcel_layer": COUNTIES[k]["parcel_layer"],
                         "parcel_pin_field": COUNTIES[k]["parcel_pin_field"]} for k in COUNTIES} | extra_counties,
        "sources": meta, "properties": props}
    strip = lambda d: {k: v for k, v in d.items() if k != "updated"}
    if existing.get("properties") and strip(before) == strip(payload) and not existing.get("seed"):
        print("No change since last run; leaving files untouched.")
        CHANGES.write_text(json.dumps({"date": TODAY, "report": {}}, indent=1))
        return 0
    PROPS.write_text(json.dumps(payload, separators=(",", ":")))
    CHANGES.write_text(json.dumps({"date": TODAY, "report": report}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
