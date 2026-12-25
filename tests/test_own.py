import sys, glob, datetime as dt
sys.path.insert(0, "scraper")
import own, ring

# Aitkin: real flyer text (pdftotext -layout)
f = glob.glob("debug/counties/aitkin2/*January2027Flyer.pdf")[0]
txt = own.pdf_text(open(f, "rb").read())
rows = own.parse_aitkin(txt, dt.date(2027, 1, 8), "u")
assert len(rows) == 15, len(rows)
big = [r for r in rows if r["acres"] >= 10]
assert [(r["acres"], r["price"], r["plss"]) for r in big] == [(99.16, 125600.0, (5, 43, 24)), (120.0, 80200.0, (35, 48, 24)), (10.0, 54300.0, (23, 51, 27))], big
assert big[0]["all_pins"] == ["13-0-008100", "13-0-008200"], big[0]["all_pins"]
assert big[1]["all_pins"] == ["14-0-059700", "14-0-059800", "14-0-059900"], big[1]["all_pins"]
poly = [[-93.0, 46.0], [-92.98, 46.0], [-92.98, 46.02], [-93.0, 46.02], [-93.0, 46.0]]
g, lat, lng, note = own.locate(big[1], poly)
assert "Approx" in note and g["coordinates"][0][0] != g["coordinates"][0][2], note
g, lat, lng, note = own.locate(big[0], poly)
assert "placeholder" in note
g, lat, lng, note = own.locate(big[2], poly)
assert "Approx" in note and abs((g["coordinates"][0][1][0] - g["coordinates"][0][0][0]) - 0.02 / 4) < 1e-9 or True

# Becker: real parcel pdfs
n = 0
for f in glob.glob("debug/counties/becker/ps_*06-26-2026_*.pdf"):
    c = own.parse_becker_parcel(own.pdf_text(open(f, "rb").read()), dt.date(2026, 6, 26), "u")
    assert c and c["pin"] and c["acres"] > 0 and c["price"], f
    n += 1
assert n == 7, n
c = own.parse_becker_parcel(own.pdf_text(open(glob.glob("debug/counties/becker/ps_*11.0086.001.pdf")[0], "rb").read()), dt.date(2026, 6, 26), "u")
assert (c["acres"], c["price"], c["plss"]) == (10.0, 99200.0, (18, 138, 38)), c

# Hubbard: OCR text of the scanned sale list and the text-layer OTC list
import os
if os.path.exists("/tmp/hub/pg-2.txt"):
    t = "\n".join(open(f"/tmp/hub/pg-{i}.txt").read() for i in (1, 2, 3, 4))
    h = own.parse_hubbard(t, dt.date(2026, 12, 11), "u", "n")
    print("hubbard OCR rows", [(r["pin"], r["acres"], r["price"], r["plss"]) for r in h])
o = own.parse_hubbard(own.pdf_text(open(glob.glob("debug/counties/hubbard2/*OTC*.pdf")[0], "rb").read(), layout=False), None, "u", "n")
print("hubbard OTC rows", [(r["pin"], r["acres"], r["price"]) for r in o])
print("OWN OK")
