"""One-off discovery for Public Surplus (where most Minnesota counties list tax-forfeited land).
v2: walks every list page for Real Estate (15) and Tax Sale (1506), then saves the auction pages that look like
tax-forfeit sales so the adapter can be written against real descriptions. Output: debug/ps/."""
import pathlib, re, json, requests

OUT = pathlib.Path(__file__).resolve().parent.parent / "debug" / "ps"
OUT.mkdir(parents=True, exist_ok=True)
for old in OUT.glob("*.html"):
    old.unlink()
S = requests.Session()
S.headers["User-Agent"] = "forfeit-finder/1.0 (personal research tool)"
log, rows = {}, {}


def txt(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip()


for cat in (15, 1506):
    for page in range(1, 15):
        url = f"https://www.publicsurplus.com/sms/all,mn/browse/cataucs?catid={cat}&page={page}"
        r = S.get(url, timeout=60)
        found = 0
        for tr in re.findall(r"<tr[^>]*>.*?</tr>", r.text, re.S):
            m = re.search(r"auc=(\d+)", tr)
            if m and m.group(1) not in rows:
                t = txt(tr)
                title = re.sub(r"^\d+\s+", "", t.split("&nbsp;")[0]).split(" MN ")[0].strip()
                rows[m.group(1)] = {"title": title[:200], "cat": cat}
                found += 1
        log[f"cat{cat}_p{page}"] = {"status": r.status_code, "new": found}
        if not found:
            break
(OUT / "list_rows.json").write_text(json.dumps(rows, indent=1))
n = 0
for aid, row in rows.items():
    if n >= 220:
        break
    if re.search(r"tax|forfeit|parcel|county", row["title"], re.I):
        try:
            r = S.get(f"https://www.publicsurplus.com/sms/all,mn/auction/view?auc={aid}", timeout=60)
            (OUT / f"auction_{aid}.html").write_text(r.text[:200000])
            n += 1
        except Exception as e:
            log[f"auc{aid}"] = str(e)
log["auction_pages"] = n
(OUT / "log.json").write_text(json.dumps(log, indent=1))
