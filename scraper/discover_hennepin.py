"""One-off discovery for Hennepin County: records what the tax-forfeited inventory portal and the county parcel GIS
actually return, so the real adapter can be written against facts. Output goes to debug/hennepin/."""
import json, re, sys, pathlib, requests

OUT = pathlib.Path(__file__).resolve().parent.parent / "debug" / "hennepin"
OUT.mkdir(parents=True, exist_ok=True)
PORTAL = "https://public-hennepin.epropertyplus.com/"
GIS_ROOTS = ["https://gis.hennepin.us/arcgis/rest/services", "https://gis.hennepin.us/arcgis/rest/services/HennepinData"]


def probe_gis():
    log = {}
    for root in GIS_ROOTS:
        try:
            r = requests.get(root, params={"f": "json"}, timeout=40)
            log[root] = r.json() if r.ok else r.status_code
        except Exception as e:
            log[root] = str(e)
    for svc in ("HennepinData/LAND_PROPERTY", "HennepinData/Parcels"):
        try:
            r = requests.get(f"https://gis.hennepin.us/arcgis/rest/services/{svc}/MapServer", params={"f": "json"}, timeout=40)
            log[svc] = r.json() if r.ok else r.status_code
        except Exception as e:
            log[svc] = str(e)
    (OUT / "gis_probe.json").write_text(json.dumps(log, indent=1)[:400000])


def probe_portal():
    from playwright.sync_api import sync_playwright
    seen = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1300, "height": 1000})

        def on_resp(resp):
            try:
                ct = resp.headers.get("content-type", "")
                if "json" in ct or "xml" in ct:
                    body = resp.text()[:300000]
                    seen.append({"url": resp.url, "status": resp.status, "method": resp.request.method,
                                 "post": (resp.request.post_data or "")[:2000], "body": body})
            except Exception:
                pass
        pg.on("response", on_resp)
        pg.goto(PORTAL, wait_until="networkidle", timeout=90000)
        pg.wait_for_timeout(4000)
        (OUT / "portal_home.txt").write_text(pg.inner_text("body")[:50000])
        pg.screenshot(path=str(OUT / "portal_home.png"))
        links = pg.eval_on_selector_all("a,button", "els=>els.map(e=>[e.tagName,(e.innerText||'').trim().slice(0,80),e.getAttribute('href')])")
        (OUT / "portal_links.json").write_text(json.dumps(links, indent=1))
        # click through anything that looks like a property search / sale list
        for i, word in enumerate(("search", "propert", "sale", "inventory", "auction", "tax")):
            try:
                el = pg.get_by_text(re.compile(word, re.I)).first
                if el.count():
                    el.click(timeout=5000)
                    pg.wait_for_load_state("networkidle", timeout=30000)
                    pg.wait_for_timeout(3000)
                    (OUT / f"portal_step{i}_{word}.txt").write_text(pg.inner_text("body")[:50000])
                    pg.screenshot(path=str(OUT / f"portal_step{i}_{word}.png"))
            except Exception as e:
                (OUT / f"portal_step{i}_{word}.err").write_text(str(e)[:2000])
        b.close()
    (OUT / "portal_network.json").write_text(json.dumps(seen, indent=1)[:2000000])


def probe_api():
    base = "https://public-hennepin.epropertyplus.com/landmgmtpub/remote/public/property/getPublishedProperties"
    out = {}
    for name, crit in (("all", []),):
        try:
            r = requests.get(base, params={"page": 1, "limit": 500, "json": json.dumps({"criterias": crit}),
                                           "sort": json.dumps([{"property": "currentStatus", "direction": "ASC"}])}, timeout=60)
            out[name] = {"status": r.status_code, "body": r.json() if r.ok else r.text[:2000]}
        except Exception as e:
            out[name] = str(e)
    (OUT / "api_all.json").write_text(json.dumps(out)[:3000000])
    try:
        r = requests.get("https://public-hennepin.epropertyplus.com/landmgmtpub/remote/tenant/getPublicSettings", timeout=60)
        (OUT / "public_settings.json").write_text(r.text[:400000])
    except Exception as e:
        (OUT / "public_settings.err").write_text(str(e))
    g = {}
    try:
        base_g = "https://gis.hennepin.us/arcgis/rest/services/HennepinData/LAND_PROPERTY/MapServer/1"
        g["layer"] = requests.get(base_g, params={"f": "json"}, timeout=40).json()
        g["sample"] = requests.get(base_g + "/query", params={"where": "1=1", "outFields": "*", "resultRecordCount": 2,
                                                              "returnGeometry": "false", "f": "json"}, timeout=40).json()
    except Exception as e:
        g["error"] = str(e)
    (OUT / "gis_parcels.json").write_text(json.dumps(g)[:300000])


if __name__ == "__main__":
    probe_api()
    probe_gis()
    try:
        probe_portal()
    except Exception as e:
        (OUT / "portal_error.txt").write_text(repr(e))
        print("portal probe failed:", e)
