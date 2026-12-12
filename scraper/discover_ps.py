"""One-off discovery for Public Surplus (where most Minnesota counties list tax-forfeited land).
Saves raw list pages and a few auction pages to debug/ps/ so the real adapter can be written against facts."""
import pathlib, re, requests, json

OUT = pathlib.Path(__file__).resolve().parent.parent / "debug" / "ps"
OUT.mkdir(parents=True, exist_ok=True)
S = requests.Session()
S.headers["User-Agent"] = "forfeit-finder/1.0 (personal research tool)"
log = {}


def get(name, url):
    try:
        r = S.get(url, timeout=60)
        log[name] = {"url": url, "status": r.status_code, "len": len(r.text)}
        (OUT / f"{name}.html").write_text(r.text[:600000])
        return r.text
    except Exception as e:
        log[name] = {"url": url, "error": str(e)}
        return ""


lists = {}
for cat in (15, 1506):                       # Real Estate, Tax Sale
    for page in (1, 2, 3):
        t = get(f"all_mn_cat{cat}_p{page}", f"https://www.publicsurplus.com/sms/all,mn/browse/cataucs?catid={cat}&page={page}")
        lists[(cat, page)] = t
# agency-specific pages for ring counties (names as they appear in Public Surplus)
for key, url in {
    "wright": "https://www.publicsurplus.com/sms/wrightcore,mn/browse/cataucs?catid=15",
    "stearns": "https://www.publicsurplus.com/sms/stearnsco,mn/browse/home",
    "mcleod": "https://www.publicsurplus.com/sms/mcleodco,mn/list/current?orgid=54058",
    "renville": "https://www.publicsurplus.com/sms/all,mn/browse/cataucs?catid=15",
}.items():
    get("agency_" + key, url)
# sample auction pages found in the lists
ids = []
for t in lists.values():
    ids += re.findall(r"auc=(\d{6,8})", t)
ids = list(dict.fromkeys(ids))[:12]
for i in ids:
    get(f"auction_{i}", f"https://www.publicsurplus.com/sms/all,mn/auction/view?auc={i}")
(OUT / "log.json").write_text(json.dumps({"log": log, "ids": ids}, indent=1))
