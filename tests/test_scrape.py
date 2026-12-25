import io, sys, json, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
import scrape
from reportlab.pdfgen import canvas

LINES = [
 "2026 Over the Counter List 12/08/2026 CITY OF BAXTER",
 "03-13 2.01 40310547 $111,900.00 $181,831.96 $293,731.96 Zoned C-2 $0.00",
 "053-25 0.92 40310596 $20,300.00 (none listed) $20,300.00 Contact city about special assessments",
 "continued: buyer responsible for specials",
 "095-25 14.26 40070575 & 40070798 $215,100.00 $215,100.00 Contact city about special assessments $484.00",
 "BAY LAKE TOWNSHIP",
 "B1 38.84 11020538 $117,300.00 $117,300.00 $0.00",
 "042-19 39.70 57340505 $12,700.00 $0.00 $17,900.00 No access $0.00",
 "053-18 39.73 60010509 $16,275.00 $0.00 $7,900.00 All swamp, on Slough Lake. Zoned SD $0.00",
 "F5 238.8 22320524, 22320527, 22330504 $794,100.00 $794,100.00",
 "122-25 22330999 $55,000.00 $55,000.00 acreage not printed",
 "64-12 10.00 58020515 $34,100.00 $0.00 $34,100.00 Zoned RR 20 $2,360.00",
 "P2 9.91 22330998 $9,000.00 $9,000.00",
 "Page 3 of 22",
]
buf = io.BytesIO(); c = canvas.Canvas(buf); y = 800
for l in LINES:
    c.drawString(20, y, l); y -= 16
c.save()
rows = {r["tract"]: r for r in scrape.parse_otc_text(scrape.pdf_pages_text(buf.getvalue()))}
for r in rows.values(): print(r["tract"], r["jurisdiction"], r["acres"], r["pins"], r["appraised"], r["specials"], r["price"], r["timber"], r["parse_ok"], "|", r["remarks"])
assert len(rows) == 10
assert rows["03-13"]["price"] == 293731.96 and rows["03-13"]["jurisdiction"] == "City of Baxter"
assert rows["053-25"]["remarks"] == "Contact city about special assessments"   # wrapped lines are not guessed at
assert rows["095-25"]["pins"] == ["40070575", "40070798"] and rows["095-25"]["timber"] == 484.0 and rows["095-25"]["price"] == 215100.0
assert rows["095-25"]["remarks"] == "Contact city about special assessments" and rows["F5"]["remarks"] == ""
assert rows["B1"]["acres"] == 38.84 and rows["B1"]["jurisdiction"] == "Bay Lake Township" and rows["B1"]["timber"] == 0.0
assert rows["042-19"]["price"] == 17900.0 and rows["042-19"]["appraised"] == 12700.0      # printed price wins
assert rows["053-18"]["price"] == 7900.0 and not rows["053-18"]["parse_ok"]               # flagged, not guessed
assert len(rows["F5"]["pins"]) == 3 and rows["F5"]["acres"] == 238.8
assert rows["122-25"]["acres"] is None and rows["122-25"]["pins"] == ["22330999"]

# merge logic
a = [{"id":"x-1","county_key":"x","price":1,"appraised":1,"status":"available","first_seen":"2026-01-01"},
     {"id":"x-2","county_key":"x","price":5,"appraised":5,"status":"available","first_seen":"2026-01-01"}]
b = [{"id":"x-1","county_key":"x","price":2,"appraised":1},{"id":"x-3","county_key":"x","price":9,"appraised":9}]
out, rep = scrape.merge(a, b, "x", {})
assert rep["added"] == ["x-3"] and rep["removed"] == ["x-2"] and rep["price_changed"][0]["id"] == "x-1"
assert [p for p in out if p["id"]=="x-1"][0]["first_seen"] == "2026-01-01"
sq = {"type":"Polygon","coordinates":[[[0,0],[2,0],[2,2],[0,2],[0,0]]]}
assert scrape.geom_centroid(sq) == (1.0, 1.0)

# end to end with a faked network
REAL = Path(__file__).resolve().parent.parent / "debug" / "crow_wing_list.pdf"
REAL_BYTES = REAL.read_bytes() if REAL.exists() else None   # read before anything else runs
tmp = Path(tempfile.mkdtemp())
scrape.ROOT = tmp; scrape.DATA = tmp; scrape.PROPS = tmp / "properties.json"; scrape.CHANGES = tmp / "changes.json"
class R:
    def __init__(s, content=b"", text=""): s.content, s.text = content, text
    def raise_for_status(s): pass
pdf = buf.getvalue()
page = '<a href="/DocumentCenter/View/23837">Tract List</a>'
scrape.requests.get = lambda url, **k: R(pdf, page) if "475" in url else R(pdf)
GIS_ACRES = {"22330999": 12.5}
def fake_geo(county, pins):
    return {p: {"geometry": sq, "attrs": {"OWNAME": "TAX FORFEITED", "Acres": GIS_ACRES.get(p, 5), "TDTDNM": "BAY LAKE"}} for p in pins}
scrape.build_county.__defaults__ = (scrape.requests.get, fake_geo)
scrape.access.assess = lambda county, prop, session: {"level": "unknown", "status": "unknown", "label": "stub"}
def _no_ring(*a, **k):
    raise RuntimeError("ring stubbed in tests")
scrape.ring.build = _no_ring
scrape.own.build = lambda *a, **k: ([], {}, {})
scrape.MIN_TRACTS = 3
assert scrape.main(["x", "crow_wing"]) == 0
d = json.loads(scrape.PROPS.read_text())
tracts = sorted(p["tract"] for p in d["properties"])
print("kept:", tracts)
# 10-acre rule: 03-13, 053-25 and P2 (9.91) are dropped; 64-12 (exactly 10.00) stays; 122-25 stays via GIS acres
assert tracts == sorted(["095-25", "B1", "042-19", "053-18", "F5", "122-25", "64-12"]), tracts
assert all(p["acres"] >= 10 for p in d["properties"])
p122 = [p for p in d["properties"] if p["tract"] == "122-25"][0]
assert p122["acres"] == 12.5 and p122["acres_from_gis"]
assert json.loads(scrape.CHANGES.read_text())["report"]["crow_wing"]["under_min_acres"] == 3
t1 = scrape.PROPS.stat().st_mtime_ns
assert scrape.main(["x", "crow_wing"]) == 0 and scrape.PROPS.stat().st_mtime_ns == t1   # unchanged -> untouched
scrape.MIN_TRACTS = 20
assert scrape.main(["x", "crow_wing"]) == 2                                              # broken parse refuses to overwrite
print("ALL OK")

# ---- against the real list saved by the workflow (skipped if absent)
if REAL_BYTES:
    b = REAL_BYTES
    rr = {r["tract"]: r for r in scrape.parse_list(b, scrape.pdf_pages_text(b))}
    big = [r for r in rr.values() if r["acres"] is None or r["acres"] >= 10]
    assert 40 <= len(big) <= 55, len(big)
    assert rr["F5"]["pins"] == ["22320524", "22320527", "22330504", "22330505", "22330506", "22330507"] and rr["F5"]["acres"] == 238.8
    assert rr["F1"]["acres"] == 91.8 and len(rr["F1"]["pins"]) == 3
    assert rr["B1"]["price"] == 117300.0 and rr["C1"]["acres"] == 57.8
    assert "No access" in rr["043-19"]["remarks"] and rr["043-19"]["timber"] == 11850.0
    assert rr["042-19"]["price"] == 17900.0 and rr["053-18"]["price"] == 7900.0
    assert rr["03-13"]["price"] == 293731.96
    print("REAL LIST OK:", len(rr), "tracts,", len(big), "at 10+ acres")
