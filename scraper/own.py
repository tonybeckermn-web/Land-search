"""Counties that publish their own tax-forfeited lists (not on Public Surplus): Aitkin, Becker, Hubbard.

Each adapter returns candidate dicts; build() applies the size rule, finds a location from the PLSS section
(BLM service, see ring.section_polygon) and returns (props, counties, stats) in the same shape as ring.build.
A county that fails is reported in stats and skipped, so one broken page never blocks the others.
"""
import datetime as dt
import io
import re
import shutil
import subprocess
import tempfile
import urllib.parse as up

import ring

MIN_ACRES = 10
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}

SITES = {
    "Aitkin": {"page": "https://www.aitkincountymn.gov/departments/land/land-sales.php",
               "map": "https://gisweb.aitkincountymn.gov/link/wab/", "sale_type": "In-person auction (Aitkin County)"},
    "Becker": {"page": "https://www.beckercountymn.gov/dept/natural_resource/tax_forfeited_sales.aspx",
               "map": "https://www.beckercountymn.gov/online_services/GIS_data.aspx", "sale_type": "In-person auction (Becker County)"},
    "Hubbard": {"page": "https://www.hubbardcounty.gov/tfl",
                "map": "https://maps-hubbardcounty.opendata.arcgis.com/", "sale_type": "In-person auction (Hubbard County)"},
}


def today():
    return dt.datetime.now(dt.timezone.utc).date()


def parse_date(text):
    m = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(20\d\d)", text, re.I)
    if m:
        return dt.date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    m = re.search(r"\b(\d{1,2})[-/](\d{1,2})[-/](20\d\d)\b", text)
    if m:
        try:
            return dt.date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


def money(s):
    s = re.sub(r"[^\d.]", "", s or "")
    try:
        return float(s)
    except ValueError:
        return None


def links(html, base):
    out = []
    for m in re.finditer(r'href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.S | re.I):
        txt = re.sub(r"<[^>]+>|\s+", " ", m.group(2)).strip()
        out.append((txt, up.urljoin(base, m.group(1).strip().replace(" ", "%20"))))
    return out


def get_bytes(session, url):
    r = session.get(url, timeout=90)
    r.raise_for_status()
    return r.content


def pdf_text(data, layout=True):
    """Text of a PDF. pdftotext -layout keeps table columns together; pdfplumber is the fallback."""
    if shutil.which("pdftotext"):
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(data); f.flush()
            r = subprocess.run(["pdftotext"] + (["-layout"] if layout else []) + [f.name, "-"], capture_output=True, text=True, timeout=120)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout
    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join((p.extract_text() or "") for p in pdf.pages[:30])


# ------------------------------------------------------------------ Aitkin
AITKIN_ROW = re.compile(
    r"^\s*(\d{1,3})\s+(?:(\d\d-\d-\d{6})\s+)?(.*?)\s+(\d{1,2})\s+(\d{2})\s+(\d{2})\s+(\*{1,3}|no)\s+(\d+(?:\.\d+)?)\s+\$\s*([\d,]+(?:\.\d\d)?)")
PIN_ONLY = re.compile(r"^\s*(\d\d-\d-\d{6})\s*$")
ACCESS = {"*": "maintained public road", "**": "unmaintained public road", "***": "road easement", "no": "no access"}


def parse_aitkin(text, sale_date, url):
    lines = text.splitlines()
    rows = [(i, AITKIN_ROW.match(l)) for i, l in enumerate(lines)]
    rows = [(i, m) for i, m in rows if m]
    pins_at = [(i, PIN_ONLY.match(l).group(1)) for i, l in enumerate(lines) if PIN_ONLY.match(l)]
    own = {i: [m.group(2)] if m.group(2) else [] for i, m in rows}
    for i, pin in pins_at:                       # stray PIN lines belong to the nearest parcel row
        if rows:
            j = min(rows, key=lambda r: (abs(r[0] - i), not any(q[:2] == pin[:2] for q in own[r[0]]), r[0] < i))[0]   # nearest row; on a tie, the row whose PINs share the prefix
            own[j].append(pin)
    out = []
    for i, m in rows:
        num, _, legal, sec, twp, rge, acc, ac, bid = m.groups()
        pins = sorted(set(own[i])) or [f"aitkin-parcel-{num}"]
        out.append({"county": "Aitkin", "pin": pins[0], "all_pins": pins, "legal": re.sub(r"\s+", " ", legal).strip(),
                    "plss": (int(sec), int(twp), int(rge)), "access": ACCESS.get(acc, acc), "acres": float(ac), "exact": True,
                    "acres_how": "printed", "price": money(bid), "sale_date": sale_date, "source_url": url,
                    "address": "", "remarks": f"Access: {ACCESS.get(acc, acc)}. Sale parcel #{num}."})
    return out


def aitkin(session):
    site = SITES["Aitkin"]
    html = session.get(site["page"], timeout=60).text
    cands, seen = [], []
    for txt, url in links(html, site["page"]):
        if re.search(r"flyer", txt, re.I) and url.lower().split("?")[0].endswith(".pdf"):
            d = parse_date(txt)
            if d and d >= today() and url not in seen:
                seen.append(url)
                cands += parse_aitkin(pdf_text(get_bytes(session, url)), d, url)
    return cands, {"flyers": len(seen)}


# ------------------------------------------------------------------ Becker
def parse_becker_parcel(text, sale_date, url):
    def g(rx, flags=re.I | re.S):
        m = re.search(rx, text, flags)
        return m.group(1).strip() if m else ""
    sale_type = g(r"Sale Type:\s*([^\n]+)")
    if re.search(r"adjacent", sale_type, re.I):
        return None                                    # adjacent landowners only: not open to the public
    pin = g(r"Parcel Number:\s*([\d.]+)")
    legal = re.sub(r"\s+", " ", g(r"Legal Description:\s*(.*?)\s*(?:SECTION\s+\d+|\n(?:Township|City) Name)"))
    sec = re.search(r"SECTION\s+(\d+)\s+TOWNSHIP\s+(\d+)\s+RANGE\s+(\d+)", text, re.I)
    ac = re.search(r"Acres:\s*(±)?\s*(\d*\.?\d+)\s*(±)?", text)
    price = money(g(r"(?:Minimum Bid|Initial Bid)\s*\$?\s*([\d,\.]+)"))
    if not (pin and ac):
        return None
    desc = g(r"Brief Description of Property:\s*([^\n]+)")
    return {"county": "Becker", "pin": pin, "all_pins": [pin], "legal": legal,
            "plss": tuple(int(x) for x in sec.groups()) if sec else None,
            "acres": float(ac.group(2)), "exact": True, "acres_how": "printed (approximate, +/-)", "price": price,
            "sale_date": sale_date, "source_url": url, "address": desc, "remarks": f"{sale_type}. {desc}".strip(". ")}


def becker(session):
    site = SITES["Becker"]
    html = session.get(site["page"], timeout=60).text
    m = re.search(r"Next sale:?\s*(?:<[^>]+>\s*)*([A-Za-z]+,?\s+[A-Za-z]+\s+\d{1,2},\s+20\d\d)", html, re.I)
    sale_date = parse_date(m.group(1)) if m else None
    cands, urls, folders = [], [], []
    for txt, url in links(html, site["page"]):
        low = url.lower()
        fm = re.search(r"/land_sales/(\d{2}-\d{2}-\d{4})/", url)
        if fm and parse_date(fm.group(1)):
            folders.append((parse_date(fm.group(1)), url))
    if folders and not sale_date:
        sale_date = max(d for d, _ in folders)          # newest sale folder on the page
    for d, url in folders:
        low = url.lower()
        if d == sale_date and low.endswith(".pdf") and not any(w in low for w in ("adjacent", "resolution", "terms", "notice")):
            urls.append(url)
    stats = {"sale_date": str(sale_date), "parcel_pdfs": len(urls)}
    if not sale_date or sale_date < today():
        stats["skipped"] = "listed sale date has passed or is unknown; the county has not posted a newer one"
        return [], stats
    for url in urls:
        try:
            c = parse_becker_parcel(pdf_text(get_bytes(session, url)), sale_date, url)
        except Exception as e:
            stats.setdefault("errors", []).append(repr(e)[:100]); continue
        if c:
            cands.append(c)
    return cands, stats


# ------------------------------------------------------------------ Hubbard
HUB_ROW = re.compile(r"(\d{2}\.\d{2}\.\d{5})\b(.*)")


def parse_hubbard(text, sale_date, url, note):
    """Rows start with the parcel id (NN.NN.NNNNN). Works on the text layer and on OCR text; the acres and the
    first dollar amount are taken from the row, the township/range/section from the row or the legal text."""
    out = []
    lines = text.splitlines()
    for i, l in enumerate(lines):
        m = HUB_ROW.search(l)
        if not m:
            continue
        pid, rest = m.group(1), m.group(2)
        ctx = " ".join(lines[i:i + 14])
        if re.search(r"ADJ\.?\s*Landowner", ctx[:900], re.I):
            continue
        cols = re.search(r"\b(\d{1,2})\s+(\d{3})\s+(\d{2})\s+(\d*\.\d+)\s*\$", rest)    # text-layer table: section township range acres $
        am = cols or re.search(r"(?<![\d.$,\-])(\d{1,4}(?:\.\d{1,2})?|\.\d+)\s*(?:\+-|±|AC\b)?\s*\$", rest)
        pm = re.search(r"\$\s*([\d, ]+\.\d\d)", rest)
        if not (am and pm):
            continue
        acres = float(am.group(4) if cols else am.group(1))
        sec = re.search(r"SECTION\s+(\d+),?\s+TOWNSHIP\s+(\d+),?\s+RANGE\s+(\d+)", ctx, re.I) or \
              re.search(r"SECT-(\d+)\s+TWP-(\d+)\s+RANGE-(\d+)", ctx, re.I)
        out.append({"county": "Hubbard", "pin": pid, "all_pins": [pid], "legal": re.sub(r"\s+", " ", rest[:160]).strip(),
                    "plss": tuple(int(x) for x in sec.groups()) if sec else (tuple(int(x) for x in cols.groups()[:3]) if cols else None),
                    "acres": acres, "exact": True,
                    "acres_how": "printed", "price": money(pm.group(1)), "sale_date": sale_date, "source_url": url,
                    "address": "", "remarks": note})
    return out


def ocr_pdf(data):
    if not (shutil.which("pdftoppm") and shutil.which("tesseract")):
        return ""
    with tempfile.TemporaryDirectory() as d:
        open(f"{d}/in.pdf", "wb").write(data)
        subprocess.run(["pdftoppm", "-r", "200", "-gray", f"{d}/in.pdf", f"{d}/pg"], check=True, timeout=300)
        txt = []
        import glob
        for f in sorted(glob.glob(f"{d}/pg-*.pgm")):
            r = subprocess.run(["tesseract", f, "-", "--psm", "6"], capture_output=True, text=True, timeout=300)
            txt.append(r.stdout)
        return "\n".join(txt)


def hubbard(session):
    site = SITES["Hubbard"]
    html = session.get(site["page"], timeout=60).text
    cands, stats = [], {"sale_files": 0}
    for txt, url in links(html, site["page"]):
        if not url.lower().split("?")[0].endswith(".pdf"):
            continue
        if re.search(r"land sale", txt, re.I):
            d = parse_date(txt)
            if not d or d < today():
                stats["skipped_sale"] = f"{txt}: sale date has passed"
                continue
            data = get_bytes(session, url)
            text = pdf_text(data, layout=False)
            if len(text.strip()) < 500:
                text = ocr_pdf(data)                # the county posts these as scans
            stats["sale_files"] += 1
            cands += parse_hubbard(text, d, url, "Public auction. Sale list is a scan; verify details with the county.")
        elif re.search(r"over the counter", txt, re.I):
            data = get_bytes(session, url)
            stats["otc_file"] = url
            cands += parse_hubbard(pdf_text(data, layout=False), None, url, "Over the counter at appraised value (first come, first served).")
    return cands, stats


ADAPTERS = {"Aitkin": aitkin, "Becker": becker, "Hubbard": hubbard}


# ------------------------------------------------------------------ geometry + build
def aitkin_box(poly, legal):
    """Rectangle for 'NE NE, NW NE & SW NE' style legals; None when the legal has no quarter-quarters."""
    cleaned = re.sub(r"\b\d+(?:\.\d+)?\s*Ac\s*of\b|1/4\s*of|\bof\b", " ", legal, flags=re.I)
    parts = [p for p in re.split(r"[,&]|\band\b", cleaned) if re.search(r"\b(NE|NW|SE|SW)\b", p, re.I)]
    boxes = []
    for p in parts:
        toks = re.findall(r"\b(NE|NW|SE|SW)\b", p, re.I)
        g, la, lo = ring.sub_box(poly, " ".join(t.upper() + "1/4" for t in toks))
        boxes.append(g["coordinates"][0])
    if not boxes:
        return None
    xs = [c[0] for b in boxes for c in b]; ys = [c[1] for b in boxes for c in b]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}, (y0 + y1) / 2, (x0 + x1) / 2


def locate(c, poly):
    """(geometry, lat, lng, note). Quarter-quarter legals give a box; otherwise a square of the right area at the section centre."""
    import math
    try:
        r = aitkin_box(poly, c["legal"]) if c["county"] == "Aitkin" else None
        if r is None and re.search(r"1/4|¼|\b(NE|NW|SE|SW)\b", c["legal"], re.I):
            r = ring.sub_box(poly, c["legal"])
        if r:
            return r[0], r[1], r[2], "Approximate outline from the legal description"
    except Exception:
        pass
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    lat, lng = (min(ys) + max(ys)) / 2, (min(xs) + max(xs)) / 2
    side_m = math.sqrt(c["acres"] * 4046.86)
    dlat = side_m / 2 / 111320.0
    dlng = side_m / 2 / (111320.0 * math.cos(math.radians(lat)))
    ringc = [[lng - dlng, lat - dlat], [lng + dlng, lat - dlat], [lng + dlng, lat + dlat], [lng - dlng, lat + dlat], [lng - dlng, lat - dlat]]
    return {"type": "Polygon", "coordinates": [ringc]}, lat, lng, "Section located only: the outline is a placeholder square of the right size, not the real boundary"


def build(session, min_acres=MIN_ACRES):
    props, counties, stats, cache = [], {}, {}, {}
    for name, fn in ADAPTERS.items():
        st = {}
        try:
            cands, st = fn(session)
        except Exception as e:
            stats[name] = {"error": repr(e)[:200]}
            continue
        kept = small = 0
        for c in cands:
            if c["acres"] < min_acres:
                small += 1
                continue
            geom = lat = lng = None
            note = ""
            if c["plss"]:
                poly = ring.section_polygon(session, c["plss"], cache)
                if poly:
                    geom, lat, lng, note = locate(c, poly)
            if not geom:
                note = "No map location from the list; look the parcel number up in the county's parcel map"
            key = ring.slug(name)
            sd = c.get("sale_date")
            props.append({
                "id": f"{key}-{c['pin']}", "county": name, "county_key": key, "sale_type": SITES[name]["sale_type"],
                "tract": c["pin"], "pin": c["pin"], "all_pins": c["all_pins"],
                "acres": round(c["acres"], 2), "acres_from_gis": False, "acres_note": "" if c["acres_how"] == "printed" else c["acres_how"],
                "jurisdiction": "", "appraised": c["price"], "specials": 0.0, "price": c["price"], "timber": 0.0,
                "remarks": (c["remarks"] + (f" Sale date: {sd:%b %-d, %Y}." if sd else "")).strip(), "description": c["legal"],
                "address": c["address"], "lake": "", "owner_check": "", "lat": lat, "lng": lng, "geometry": geom,
                "geometry_note": note, "parse_ok": c["price"] is not None, "source_url": c["source_url"],
            })
            kept += 1
        st.update({"read": len(cands), "kept": kept, "under_min_acres": small})
        stats[name] = st
        counties[ring.slug(name)] = {"name": name, "map_url": SITES[name]["map"], "property_search": SITES[name]["map"],
                                     "auction_url": SITES[name]["page"], "sale_page": SITES[name]["page"]}
    return props, {k: v for k, v in counties.items() if any(p["county_key"] == k for p in props)}, stats
