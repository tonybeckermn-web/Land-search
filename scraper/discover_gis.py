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
get(BLM + "/2/query?where=PLSSID+LIKE+%27MN05048%25%27&outFields=PLSSID,FRSTDIVID,FRSTDIVNO,FRSTDIVTXT&resultRecordCount=6&returnGeometry=false&f=json")
get(BLM + "/2/query?where=STATEABBR%3D%27MN%27&outFields=PLSSID,FRSTDIVID,FRSTDIVNO&resultRecordCount=3&returnGeometry=false&f=json")
get(BLM + "/2?f=json")
AI = "https://gisweb.aitkincountymn.gov/arcgis/rest/services"
for f in ("ACLD", "Hosted", "Forestry"):
    get(f"{AI}/{f}?f=json")
get(AI + "?f=json")
(OUT / "log2.txt").write_text("\n".join(log))
print("\n".join(log))
