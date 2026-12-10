"""Access research for a tract: does a mapped road touch it, is there recorded road right-of-way
nearby, and who owns the neighbouring parcels (a private neighbour is who you would need an easement from).

This reads the county's public GIS. It cannot see recorded easements (those live at the County Recorder),
so every result is a lead to confirm, not proof of legal access.
"""
import math
import re

FRONT_M = 25      # a road centreline within this many metres of the parcel edge counts as touching it
SEARCH_M = 1500   # how far to look for the nearest road

NO_ACCESS_WORDS = re.compile(r"\b(no\s+(legal\s+)?access|land\s?-?locked|no\s+road|no\s+public\s+access)\b", re.I)
PUBLIC_OWNER = re.compile(
    r"\b(STATE OF M|STATE OF MINN|MN DNR|DEPT OF NATURAL|DNR|COUNTY OF CROW|CROW WING COUNTY|UNITED STATES|U ?S ?A\b|"
    r"US FOREST|USFS|CITY OF|TOWNSHIP|TWP|SCHOOL DIST|INDEPENDENT SCHOOL|TAX FORFEITED|STATE OF)\b", re.I)

ROAD_CLASSES = {  # RDCODE on the county Roads layer
    1: ("US highway", "public"), 2: ("State highway", "public"), 3: ("County road", "public"),
    4: ("Township road", "public"), 5: ("City street", "public"), 6: ("Private road", "private"),
    7: ("Minimum-maintenance road", "minmaint"), 8: ("Public road, privately maintained", "public"),
}


# ------------------------------------------------------------------ geometry (local metres)
def _polys(geom):
    if not geom:
        return []
    return [geom["coordinates"]] if geom["type"] == "Polygon" else list(geom["coordinates"])


def _lines(geom):
    if not geom:
        return []
    if geom["type"] == "LineString":
        return [geom["coordinates"]]
    if geom["type"] == "MultiLineString":
        return list(geom["coordinates"])
    return []


def make_proj(lat0, lng0):
    kx, ky = 111320.0 * math.cos(math.radians(lat0)), 110540.0
    return lambda c: ((c[0] - lng0) * kx, (c[1] - lat0) * ky)


def _pt_seg(p, a, b):
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _ccw(a, b, c):
    return (c[1] - a[1]) * (b[0] - a[0]) > (b[1] - a[1]) * (c[0] - a[0])


def _cross(a, b, c, d):
    return _ccw(a, c, d) != _ccw(b, c, d) and _ccw(a, b, c) != _ccw(a, b, d)


def seg_seg(a, b, c, d):
    if _cross(a, b, c, d):
        return 0.0
    return min(_pt_seg(a, c, d), _pt_seg(b, c, d), _pt_seg(c, a, b), _pt_seg(d, a, b))


def edges(rings, proj):
    out = []
    for ring in rings:
        pts = [proj(c) for c in ring]
        out += list(zip(pts, pts[1:]))
    return out


def min_dist(edges_a, edges_b):
    best = float("inf")
    for a, b in edges_a:
        for c, d in edges_b:
            best = min(best, seg_seg(a, b, c, d))
            if best == 0.0:
                return 0.0
    return best


def parcel_edges(prop, proj):
    rings = [poly[0] for poly in _polys(prop["geometry"])]
    return edges(rings, proj)


def bbox_of(prop):
    pts = [c for poly in _polys(prop["geometry"]) for c in poly[0]]
    xs, ys = [c[0] for c in pts], [c[1] for c in pts]
    return min(xs), min(ys), max(xs), max(ys)


# ------------------------------------------------------------------ GIS queries
def gis_query(session, layer_url, bbox, distance_m, fields, geometry=True):
    """Features of a layer within distance_m of a bounding box, as GeoJSON features."""
    r = session.post(layer_url + "/query", data={
        "where": "1=1", "geometry": ",".join(f"{v:.6f}" for v in bbox), "geometryType": "esriGeometryEnvelope",
        "inSR": 4326, "spatialRel": "esriSpatialRelIntersects", "distance": distance_m, "units": "esriSRUnit_Meter",
        "outFields": fields, "returnGeometry": "true" if geometry else "false", "outSR": 4326, "f": "geojson",
    }, timeout=60)
    r.raise_for_status()
    j = r.json()
    if "error" in j:
        raise RuntimeError(j["error"].get("message", "GIS error"))
    return j.get("features", [])


PUBLIC_KINDS = {"state": "State land", "federal": "Federal land", "county": "County land", "municipal": "City/township land"}


def public_land(county, session, bb, pe, proj, own, neighbors):
    """Public-ownership polygons within 8 m of the tract edge, from the county's ownership layers.
    Falls back to public-looking owner names on neighbouring parcels if a layer can't be read."""
    out, seen = [], set()
    for kind, url in (county.get("public_layers") or {}).items():
        try:
            for f in gis_query(session, url, bb, 10, "*"):
                pr = f["properties"]
                pin = str(pr.get(county["parcel_pin_field"]) or "")
                if pin in own:
                    continue
                polys = [poly[0] for poly in _polys(f.get("geometry"))]
                if not polys:
                    continue
                d = min_dist(pe, edges(polys, proj))
                if d > 8:
                    continue
                owner = re.sub(r"\s+", " ", str(pr.get("OWNAME") or pr.get("OWNER") or PUBLIC_KINDS.get(kind, kind))).strip().title()
                key = (kind, owner)
                if key in seen:
                    continue
                seen.add(key)
                out.append({"kind": kind, "owner": owner, "acres": pr.get("Acres")})
        except Exception:
            continue
    have = {o["owner"].lower() for o in out}
    for n in neighbors:
        if n["public"] and n["owner"].lower() not in have:
            low = n["owner"].lower()
            kind = ("federal" if re.search(r"united states|usa|forest service|usfs", low) else
                    "state" if re.search(r"state of|dnr|natural", low) else
                    "municipal" if re.search(r"city of|township|twp|school", low) else "county")
            out.append({"kind": kind, "owner": n["owner"], "acres": None})
    order = {"state": 0, "federal": 1, "county": 2, "municipal": 3}
    return sorted(out, key=lambda o: order.get(o["kind"], 9))


# ------------------------------------------------------------------ the assessment
def assess(county, prop, session):
    """Return an `access` dict for one property (never raises; failures become status 'unknown')."""
    flag = bool(NO_ACCESS_WORDS.search(prop.get("remarks") or ""))
    res = {"level": "unknown", "status": "unknown", "label": "Access not checked", "county_says_no_access": flag,
           "roads": [], "row": [], "neighbors": [], "public_land": [], "notes": []}
    try:
        if not prop.get("geometry") or "road_layer" not in county:
            res["notes"].append("No parcel outline or road data available.")
            return res
        lat0, lng0 = prop["lat"], prop["lng"]
        proj = make_proj(lat0, lng0)
        pe = parcel_edges(prop, proj)
        bb = bbox_of(prop)
        cf, nf = county["road_name_field"], county["road_class_field"]

        # 1. roads near the parcel
        roads = []
        for f in gis_query(session, county["road_layer"], bb, SEARCH_M, f"{cf},{nf}"):
            lines = _lines(f.get("geometry"))
            if not lines:
                continue
            d = min_dist(pe, edges(lines, proj))
            code = f["properties"].get(nf)
            name, kind = ROAD_CLASSES.get(code, (f"Road class {code}", "public"))
            roads.append({"name": (f["properties"].get(cf) or "unnamed").strip() or "unnamed", "class": name,
                          "kind": kind, "dist_m": round(d)})
        roads.sort(key=lambda r: r["dist_m"])
        res["roads"] = roads[:4]
        touching = [r for r in roads if r["dist_m"] <= FRONT_M]

        # 2. recorded road right-of-way polygons
        if county.get("row_layer"):
            for f in gis_query(session, county["row_layer"], bb, FRONT_M, "ROAD_NAME,EASEMENT_WIDTH,RECORD_TYPE"):
                pr = f["properties"]
                polys = [poly[0] for poly in _polys(f.get("geometry"))]
                if polys and min_dist(pe, edges(polys, proj)) <= FRONT_M:
                    res["row"].append({"name": (pr.get("ROAD_NAME") or "").strip(), "width": pr.get("EASEMENT_WIDTH"),
                                       "type": pr.get("RECORD_TYPE")})

        # 3. neighbouring parcels
        own = set(prop.get("all_pins") or [prop["pin"]])
        seen = {}
        for f in gis_query(session, county["parcel_layer"], bb, 10, f"{county['parcel_pin_field']},OWNAME"):
            pr = f["properties"]
            if str(pr.get(county["parcel_pin_field"])) in own:
                continue
            polys = [poly[0] for poly in _polys(f.get("geometry"))]
            if polys and min_dist(pe, edges(polys, proj)) <= 8:
                o = re.sub(r"\s+", " ", (pr.get("OWNAME") or "unknown")).strip().title()
                seen[o] = seen.get(o, 0) + 1
        res["neighbors"] = [{"owner": o, "parcels": n, "public": bool(PUBLIC_OWNER.search(o))} for o, n in sorted(seen.items())]
        # 3b. public land that touches the tract (county, municipal, federal, state ownership layers)
        res["public_land"] = public_land(county, session, bb, pe, proj, own, res["neighbors"])
        private_nb = [n for n in res["neighbors"] if not n["public"]]
        public_nb = [n for n in res["neighbors"] if n["public"]]

        # 4. verdict
        best = None
        for kind in ("public", "minmaint", "private"):
            best = next((r for r in touching if r["kind"] == kind), None)
            if best:
                break
        if best and best["kind"] == "public":
            res.update(status="road", level="green", label=f"Touches {best['name']} ({best['class']})")
        elif best and best["kind"] == "minmaint":
            res.update(status="minmaint", level="yellow",
                       label=f"Touches {best['name']}, a minimum-maintenance road (public, but not plowed or graded)")
        elif best:
            res.update(status="private", level="yellow",
                       label=f"Only a private road ({best['name']}) touches it: confirm a recorded easement")
        elif res["row"]:
            r0 = res["row"][0]
            res.update(status="row", level="yellow",
                       label=f"Recorded road right-of-way next to it ({r0['name'] or 'unnamed'}), but no mapped road")
        else:
            near = roads[0] if roads else None
            where = f"; nearest road is {near['name']} ({near['class']}), {near['dist_m']} m away" if near else f"; no road within {SEARCH_M} m"
            res.update(status="none", level="red", label="No mapped road touches this parcel" + where)
            if private_nb:
                res["notes"].append("Reaching it would likely cross private land (" + ", ".join(n["owner"] for n in private_nb[:3]) +
                                    "), so you would need a recorded easement or a cartway petition.")
            if public_nb:
                res["notes"].append("It borders public land (" + ", ".join(n["owner"] for n in public_nb[:3]) +
                                    "). That does not by itself give you a right to cross it.")
        if flag:
            res["notes"].insert(0, "County remarks say: " + prop["remarks"])
            if res["level"] == "green":
                res.update(level="yellow", status="conflict",
                           label=res["label"] + ", but the county's remarks say no access: ask Land Services why")
            elif res["level"] != "red":
                res["level"] = "red"
        res["notes"].append("GIS check only. Recorded easements are held by the County Recorder and are not in this data.")
        return res
    except Exception as e:  # network or layer trouble must never break the refresh
        res["notes"].append(f"Access check failed: {e}")
        return res
