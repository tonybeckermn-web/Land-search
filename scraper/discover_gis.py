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
BLM = "https://gis.blm.gov/arcgis/rest/services/Cadastral/BLM_Natl_PLSS_CadNSDI/MapServer"
r = get(BLM + "?f=json")
get("https://gis.blm.gov/arcgis/rest/services/Cadastral?f=json")
get("https://gis.blm.gov/arcgis/rest/services?f=json")
get("https://gis.blm.gov/arcgis/rest/services/Cadastral/BLM_Natl_PLSS_CadNSDI/MapServer/layers?f=json")
for i in (1, 2, 3):
    get(f"{BLM}/{i}?f=json")
# MN-specific / alternative PLSS sources
get("https://gis.blm.gov/arcgis/rest/services/Cadastral/BLM_Natl_PLSS_CadNSDI/MapServer/2/query?where=PLSSID%3D%27MN050480N0240W0%27+AND+FRSTDIVNO%3D%2705%27&outFields=*&f=geojson&returnGeometry=true")
get("https://services.arcgis.com/P3ePLMYs2RVChkJx/arcgis/rest/services?f=json")
# Aitkin
for u in ["https://gisweb.aitkincountymn.gov/arcgis/rest/services?f=json", "https://gis.aitkincountymn.gov/arcgis/rest/services?f=json",
          "https://gisweb.aitkincountymn.gov/link/wab/", "https://aitkincountymn.maps.arcgis.com/sharing/rest/search?q=parcels&f=json&num=10"]:
    get(u)
(OUT / "log.txt").write_text("\n".join(log))
print("\n".join(log))
