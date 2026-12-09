#!/usr/bin/env python3
"""Turns docs/data/changes.json into a GitHub issue body when something new appeared."""
import json, os
from pathlib import Path

data = Path(__file__).resolve().parent.parent / "docs" / "data"
rep = json.loads((data / "changes.json").read_text()).get("report", {})
props = {p["id"]: p for p in json.loads((data / "properties.json").read_text())["properties"]}
repo = os.environ.get("GITHUB_REPOSITORY", "/")
site = "https://{}.github.io/{}/".format(*repo.split("/")) if "/" in repo and repo != "/" else ""
lines, new = [], False
for key, r in rep.items():
    if r.get("added"):
        new = True
        lines.append(f"### {len(r['added'])} new tract(s) in {key.replace('_', ' ').title()} County")
        for pid in r["added"][:40]:
            p = props.get(pid, {})
            lines.append(f"- Tract {p.get('tract')} · {p.get('jurisdiction')} · {p.get('acres')} ac · ${p.get('price', 0):,.0f}")
        if len(r["added"]) > 40:
            lines.append(f"- …and {len(r['added']) - 40} more")
    if r.get("removed"):
        lines.append(f"{len(r['removed'])} tract(s) no longer listed.")
    if r.get("price_changed"):
        lines.append(f"{len(r['price_changed'])} price change(s).")
    if r.get("new_documents"):
        new = True
        lines.append("**New document(s) on the county sale page** (may be an auction list this scraper does not read yet):")
        lines += [f"- [{d['label'] or d['url']}]({d['url']})" for d in r["new_documents"]]
    if r.get("no_parcel_match"):
        lines.append(f"Tracts with no map match: {', '.join(r['no_parcel_match'][:20])}")
if site:
    lines.append(f"\nSee them on the map: {site}")
Path("issue_body.md").write_text("\n".join(lines))
with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
    f.write(f"has_new={'true' if new else 'false'}\n")
print("\n".join(lines) or "Nothing new.")
