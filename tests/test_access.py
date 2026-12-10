import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
import access

# A 100 m x 100 m parcel near 46.4N, -94.2W, built in metres then converted to lng/lat
lat0, lng0 = 46.40, -94.20
kx, ky = 111320 * __import__("math").cos(__import__("math").radians(lat0)), 110540
def ll(x, y): return [lng0 + x / kx, lat0 + y / ky]
def rect(x0, y0, x1, y1): return [ll(x0, y0), ll(x1, y0), ll(x1, y1), ll(x0, y1), ll(x0, y0)]
parcel = {"id": "t-1", "pin": "1", "all_pins": ["1"], "lat": lat0, "lng": lng0, "remarks": "",
          "geometry": {"type": "Polygon", "coordinates": [rect(0, 0, 100, 100)]}}
proj = access.make_proj(lat0, lng0)
assert abs(access.min_dist(access.parcel_edges(parcel, proj), access.edges([[ll(-50, 40), ll(-50, 60)]], proj)) - 50) < 0.5
assert access.min_dist(access.parcel_edges(parcel, proj), access.edges([[ll(-10, 50), ll(110, 50)]], proj)) == 0.0   # road crosses it

COUNTY = {"road_layer": "R", "row_layer": "W", "parcel_layer": "P", "parcel_pin_field": "PIN",
          "road_name_field": "FULL_NAME", "road_class_field": "RDCODE"}

class S:  # fake session: layer url -> features
    def __init__(s, roads=(), row=(), parcels=()): s.d = {"R": list(roads), "W": list(row), "P": list(parcels)}
    def post(s, url, data=None, timeout=0):
        layer = url.split("/query")[0]
        class R:
            def raise_for_status(self): pass
            def json(self2): return {"features": s.d[layer]}
        return R()
def road(name, code, x0, y0, x1, y1):
    return {"properties": {"FULL_NAME": name, "RDCODE": code}, "geometry": {"type": "LineString", "coordinates": [ll(x0, y0), ll(x1, y1)]}}
def nb(owner, x0, y0, x1, y1, pin="9"):
    return {"properties": {"PIN": pin, "OWNAME": owner}, "geometry": {"type": "Polygon", "coordinates": [rect(x0, y0, x1, y1)]}}

# 1. township road along the edge -> green
r = access.assess(COUNTY, parcel, S(roads=[road("Pine Rd", 4, -10, -50, -10, 150)]))
assert r["level"] == "green" and "Pine Rd" in r["label"], r
# 2. only a private road -> yellow
r = access.assess(COUNTY, parcel, S(roads=[road("Drive", 6, -10, -50, -10, 150)]))
assert r["level"] == "yellow" and r["status"] == "private"
# 3. minimum maintenance -> yellow
assert access.assess(COUNTY, parcel, S(roads=[road("Old", 7, -10, -50, -10, 150)]))["status"] == "minmaint"
# 4. landlocked behind private neighbours, road 200 m away -> red, names neighbour
r = access.assess(COUNTY, parcel, S(roads=[road("Far Rd", 3, -200, -50, -200, 150)],
                                    parcels=[nb("Smith John", -100, 0, 0, 100), nb("State Of Minnesota", 100, 0, 200, 100, "8"), nb("SELF", 0, 0, 100, 100, "1")]))
assert r["level"] == "red" and r["status"] == "none" and "200 m" in r["label"], r
names = {n["owner"]: n["public"] for n in r["neighbors"]}
assert names == {"Smith John": False, "State Of Minnesota": True}, names
assert any("private land" in n for n in r["notes"]) and any("public land" in n for n in r["notes"])
# 5. right-of-way polygon only -> yellow
row = {"properties": {"ROAD_NAME": "CR 5", "EASEMENT_WIDTH": "66", "RECORD_TYPE": "Easement"}, "geometry": {"type": "Polygon", "coordinates": [rect(-20, 0, -5, 100)]}}
assert access.assess(COUNTY, parcel, S(row=[row]))["status"] == "row"
# 6. county remarks say no access while a road is mapped -> not green
p2 = dict(parcel, remarks="No legal access. Zoned RR 20")
r = access.assess(COUNTY, p2, S(roads=[road("Pine Rd", 4, -10, -50, -10, 150)]))
assert r["status"] == "conflict" and r["level"] == "yellow" and r["county_says_no_access"]
# 7. county says no access and nothing touches -> red
assert access.assess(COUNTY, p2, S())["level"] == "red"
# 8. failure never raises
class Bad:
    def post(s, *a, **k): raise RuntimeError("boom")
r = access.assess(COUNTY, parcel, Bad()); assert r["status"] == "unknown" and "boom" in r["notes"][-1]
print("ACCESS OK")


# ---- public land adjacency
def _test_public_land():
    import access
    proj = access.make_proj(46.5, -94.3)
    sq = lambda x0, y0, x1, y1: {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}
    tract = sq(-94.3, 46.5, -94.299, 46.501)
    pe = access.parcel_edges({"geometry": tract, "lat": 46.5, "lng": -94.3}, proj)
    touching = sq(-94.299, 46.5, -94.298, 46.501)      # shares an edge
    far = sq(-94.29, 46.5, -94.289, 46.501)
    class S:
        def post(self, url, data=None, timeout=0):
            g = {"state": touching, "federal": far}[url.split("/")[-2]]
            class R:
                def raise_for_status(self): pass
                def json(self_): return {"features": [{"properties": {"OWNAME": "STATE OF MINNESOTA DNR"}, "geometry": g}]}
            return R()
    county = {"parcel_pin_field": "PIN", "public_layers": {"state": "x/state", "federal": "x/federal"}}
    out = access.public_land(county, S(), (-94.3, 46.5, -94.299, 46.501), pe, proj, {"1"}, [])
    assert [o["kind"] for o in out] == ["state"], out
    out = access.public_land({"parcel_pin_field": "PIN"}, S(), (0, 0, 0, 0), pe, proj, set(),
                             [{"owner": "City Of Nisswa", "parcels": 1, "public": True}])
    assert out[0]["kind"] == "municipal", out


_test_public_land()
print("PUBLIC LAND OK")
