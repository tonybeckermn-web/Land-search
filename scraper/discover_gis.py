"""One-off: find a working PLSS lookup (BLM) and Aitkin's parcel service. Output: debug/gis/log.txt"""
import json, pathlib, requests
OUT = pathlib.Path("debug/gis"); OUT.mkdir(parents=True, exist_ok=True)
s = requests.Session(); s.headers["User-Agent"] = "Mozilla/5.0 (compatible; land-search discovery)"
log = []
def get(u, **kw):
    try:
        r = s.get(u, timeout=40, **kw)
        log.append(f"{r.status_code} {len(r.content)} {u}\n    {r.text[:400]!r}")
        return r
    except Exception as e:
        log.append(f"ERR {u} {e!r}")
import re
r = s.get("https://imageserver.gisdata.mn.gov/cgi-bin/wmsll?VERSION=1.3.0&SERVICE=WMS&REQUEST=GetCapabilities", timeout=60)
(OUT / "wms_caps.xml").write_text(r.text)
log.append(f"caps {r.status_code} {len(r.text)}")
names = re.findall(r"<Name>([^<]+)</Name>", r.text)
log.append("layers: " + ", ".join(n for n in names if re.search(r"hill|shd|shade", n, re.I)))
log.append("crs: " + ", ".join(sorted(set(re.findall(r"<(?:CRS|SRS)>([^<]+)</", r.text)))[:30]))
log.append("formats: " + ", ".join(re.findall(r"<Format>(image/[^<]+)</Format>", r.text)))
m = s.get("https://imageserver.gisdata.mn.gov/cgi-bin/wmsll", params={"SERVICE":"WMS","VERSION":"1.3.0","REQUEST":"GetMap","LAYERS":"hillshd","STYLES":"","CRS":"EPSG:3857","BBOX":"-10440000,5740000,-10420000,5760000","WIDTH":256,"HEIGHT":256,"FORMAT":"image/png","TRANSPARENT":"TRUE"}, timeout=60)
log.append(f"getmap {m.status_code} {m.headers.get('content-type')} {len(m.content)} {m.text[:200] if 'xml' in m.headers.get('content-type','') else ''}")
(OUT / "log3.txt").write_text("\n".join(log))
print("\n".join(log))
