"""One-off discovery: crawl Aitkin, Becker and Hubbard land-sale pages, save html, PDFs and PDF text to debug/counties/."""
import re, pathlib, sys, urllib.parse as up
import requests
OUT = pathlib.Path("debug/counties"); OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (compatible; land-search discovery)"}
SEEDS = {
 "aitkin2": ["https://www.aitkincountymn.gov/departments/land/land-sales.php"],
 "hubbard2": ["https://hubbardctymn.govoffice.com/vertical/Sites/%7B69951765-51AC-4263-9C6C-7BB940BBB3F9%7D/uploads/2026_Fall_Land_Sale_Resolution_with_Terms_Date_Values.pdf",
              "https://hubbardctymn.govoffice.com/vertical/Sites/%7B69951765-51AC-4263-9C6C-7BB940BBB3F9%7D/uploads/OTC__4-10-2026.pdf"],
 "becker": ["https://www.beckercountymn.gov/dept/natural_resource/tax_forfeited_sales.aspx"],
 "hubbard": ["https://www.hubbardcounty.gov/tfl"],
 "aitkin": ["https://www.aitkincountymn.gov/departments/land", "https://www.aitkincountymn.gov/departments/land/tax-forfeited-land-for-sale",
            "https://www.aitkincountymn.gov/departments/land/index.php"],
}
KEY = re.compile(r"forfeit|land.?sale|for.?sale|parcel|auction|otc|over.?the.?counter|sale.?list|booklet|\.pdf", re.I)
def safe(s): return re.sub(r"[^A-Za-z0-9._-]+", "_", s)[-90:]
s = requests.Session(); s.headers.update(UA)
log = []
SKIP = ("becker", "hubbard", "aitkin")
for name, seeds in SEEDS.items():
    if name in SKIP: continue
    d = OUT / name; d.mkdir(exist_ok=True)
    seen, queue, pdfs = set(), [(u, 0) for u in seeds], []
    host = up.urlparse(seeds[0]).netloc
    while queue and len(seen) < 25:
        u, depth = queue.pop(0)
        if u in seen: continue
        seen.add(u)
        try:
            r = s.get(u, timeout=40)
        except Exception as e:
            log.append(f"{name} ERR {u} {e!r}"); continue
        log.append(f"{name} {r.status_code} {len(r.content)} {r.headers.get('content-type','')} {u}")
        if r.status_code != 200: continue
        ct = r.headers.get("content-type", "")
        if "pdf" in ct or u.lower().split("?")[0].endswith(".pdf"):
            p = d / safe(u); p.write_bytes(r.content); pdfs.append(p); continue
        (d / ("page_" + safe(u) + ".html")).write_text(r.text, errors="ignore")
        for m in re.finditer(r'href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', r.text, re.S | re.I):
            href, txt = m.group(1), re.sub(r"<[^>]+>|\s+", " ", m.group(2))
            full = up.urljoin(u, href.replace(" ", "%20"))
            if full.startswith("mailto") or full.startswith("tel"): continue
            pdf = full.lower().split("?")[0].endswith(".pdf")
            same = up.urlparse(full).netloc == host or "govoffice" in full
            if (pdf or (same and depth < 2 and KEY.search(full + " " + txt))) and full not in seen and not re.search(r'Emergency|Safety|Birth|Death|Phone_List|Flood|Thin_Ice|Skywarn|Family', full):
                queue.append((full, depth + 1))
            if pdf: log.append(f"{name} LINK {txt.strip()[:60]!r} {full}")
    # pdf text
    try:
        import pdfplumber
        for p in pdfs:
            try:
                with pdfplumber.open(p) as pdf:
                    t = "\n\n".join((pg.extract_text() or "") for pg in pdf.pages[:20])
                (p.with_suffix(".txt")).write_text(t)
            except Exception as e:
                log.append(f"{name} PDFERR {p.name} {e!r}")
    except ImportError:
        pass
(OUT / "log2.txt").write_text("\n".join(log))
print("\n".join(log[-80:]))
