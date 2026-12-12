import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scraper"))
import ring

# size parsing
assert ring.parse_size("x", "SW1/4 OF NW1/4 15 137 26")[:2] == (40.0, True)
assert ring.parse_size("x", "N1/2 OF SE1/4 EX RD")[:2] == (80.0, False)
assert ring.parse_size("Lot Size (Acres): 5", "")[0] == 5.0
assert ring.parse_size("SE1/4 OF SE1/4 .5 AC", "SE1/4 OF SE1/4 .5 AC")[0] == 0.5
assert ring.parse_size("ORIGINAL PLAT LOTS 1-3 BLK 2", "ORIGINAL PLAT LOTS 1-3 BLK 2")[0] is None
assert ring.parse_plss("Hobart Township (SECT-07 TWP-137 RANGE-040 PT GL 2)") == (7, 137, 40)
assert ring.parse_plss("SW1/4 OF NW1/4 15 137 26") == (15, 137, 26)
c = ring.ring_counties()
assert "Wright" in c and "Todd" in c and "Hennepin" not in c and "Otter Tail" in c and "Aitkin" not in c, c

# sub-box geometry: SW of NW of a unit section
poly = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
g, lat, lng = ring.sub_box(poly, "SW1/4 OF NW1/4")
xs = sorted({p[0] for p in g["coordinates"][0]}); ys = sorted({p[1] for p in g["coordinates"][0]})
assert xs == [0, 0.25] and ys == [0.5, 0.75], (xs, ys)    # NW quarter first, then its SW quarter

# end to end with fake pages
LIST = "".join(f'<tr><td>{4000+i}</td><td><a href="/sms/all,mn/auction/view?auc={4000+i}">Wright County Tax Forfeiture Parcel {i}</a></td><td>MN</td></tr>' for i in range(20))
LIST += '<tr><td>4999</td><td><a href="/sms/all,mn/auction/view?auc=4999">Otter Tail County Tax Forfeiture Parcel 9</a></td><td>MN</td></tr>'
def page(legal, price):
    return f"<html><body>Add to Watch List Description Parcel Number: 101-000-000010 Legal Description: {legal} Starting Bid: $ {price} Disclaimer ALL LAND SALES. WRIGHT COUNTY MAKES NO REPRESENTATIONS</body></html>"
class R:
    def __init__(s, t): s.text = t; s.status_code = 200
    def raise_for_status(s): pass
    def json(s): return {}
class S:
    def get(s, url, params=None, timeout=0):
        if "browse/cataucs" in url and "page=1&" in url + "&" and "catid=15" in url:
            return R(LIST)
        if "browse/cataucs" in url:
            return R("<html></html>")
        if "auc=4000" in url: return R(page("SW1/4 OF NW1/4 15 137 26", "75,700"))
        if "auc=4001" in url: return R(page("LOTS 1-3 BLK 2 ORIGINAL PLAT", "5,000"))
        if "auc=4002" in url: return R(page("NE1/4 OF NE1/4 .5 AC", "900"))
        return R(page("PART OF SE1/4 EX RD 3 120 30", "2,000"))
props, counties, stats = ring.build(S())
ids = {p["pin"]: p for p in props}
assert stats["kept"] >= 1 and stats["no_size"] >= 1 and stats["size_unverified"] >= 1, stats
assert all(p["acres"] >= 10 for p in props)
assert any(p["acres"] == 40.0 for p in props), props
assert all(k.startswith("ps_") for k in counties)
print("RING OK", stats)
