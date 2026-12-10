"""
Rebuild the product data inside gallery/index.html (the gallery page) from kyoushuneko_products.csv.

Replaces only the embedded `allProducts = [...]` array. Layout and code are untouched.

Safety rules (these replace the manual checks Claude used to do):
  - A blank collection or category in the CSV keeps the value already on the site,
    so a scraper gap never drops an item out of its sidebar category.
  - If the CSV is much smaller than the current gallery (default: lost more than 5%),
    the build stops and changes nothing. That protects the live site from a failed
    or partial scrape.
  - Only listings with status "approved" (or no status column) are published.

Usage:  python scripts/build_gallery.py [--csv PATH] [--html PATH] [--max-drop 0.05]
Exit codes: 0 = updated or no change, 1 = safety stop / error.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

from product_catalog import local_images, media_manifest, product_path

FIELDS = ["name", "url", "category", "price", "image_url",
          "is_free", "published_at", "tags", "collection", "currency"]
PATTERN = re.compile(r"(allProducts = )(\[.*?\])(;\n)", re.S)


def load_current(html: str):
    m = PATTERN.search(html)
    if not m:
        sys.exit("ERROR: could not find `allProducts = [...]` in index.html")
    return m, json.loads(m.group(2))


def load_csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        if not (r.get("name") or "").strip() or not (r.get("url") or "").strip():
            continue
        if (r.get("status") or "approved").strip().lower() != "approved":
            continue
        out.append({k: (r.get(k) or "").strip() for k in FIELDS})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="kyoushuneko_products.csv")
    ap.add_argument("--html", default="gallery/index.html")
    ap.add_argument("--max-drop", type=float, default=0.05)
    a = ap.parse_args()

    html_path, csv_path = Path(a.html), Path(a.csv)
    html = html_path.read_text(encoding="utf-8")
    m, current = load_current(html)
    new = load_csv(csv_path)

    old_by_url = {p["url"]: p for p in current}

    # Safety stop: a scrape that lost a lot of listings is almost certainly broken.
    if current and len(new) < len(current) * (1 - a.max_drop):
        print(f"SAFETY STOP: CSV has {len(new)} listings, site has {len(current)}. "
              f"Nothing changed. Check the scraper.")
        sys.exit(1)

    kept = []
    for p in new:
        old = old_by_url.get(p["url"])
        if old:
            for k in ("collection", "category"):
                if not p[k] and old.get(k):
                    p[k] = old[k]
                    kept.append(f"{p['name']} ({k} kept: {old[k]})")
        if not p["is_free"]:
            p["is_free"] = "False"
    # New listing in a collection the scraper's category map doesn't know yet:
    # borrow the category its collection-mates already have on the site.
    col_cat = {}
    for src in (current, new):
        for q in src:
            if q.get("collection") and q.get("category"):
                col_cat.setdefault(q["collection"], q["category"])
    for p in new:
        if not p["category"] and p["collection"] in col_cat:
            p["category"] = col_cat[p["collection"]]
            kept.append(f"{p['name']} (category from its collection: {p['category']})")
    # Duplicates by URL: keep the first occurrence.
    site_root = html_path.resolve().parent.parent
    manifest = media_manifest(site_root)
    seen, deduped = set(), []
    for p in new:
        if p["url"] not in seen:
            seen.add(p["url"])
            p["product_path"] = product_path(p)
            if p["product_path"]:
                cached = local_images(p, site_root, manifest)
                if cached:
                    p["image_url"] = cached[0]
            deduped.append(p)
    new = sorted(deduped, key=lambda p: p["published_at"], reverse=True)

    added = [p["name"] for p in new if p["url"] not in old_by_url]
    new_urls = {p["url"] for p in new}
    removed = [p["name"] for p in current if p["url"] not in new_urls]

    data = json.dumps(new, ensure_ascii=False).replace("<", "\\u003c")
    updated = html[:m.start(2)] + data + html[m.end(2):]
    # Keep the "Browse 1,300+ ..." count in the page description in step with the catalogue.
    rounded = f"{(len(new) // 100) * 100:,}+"
    updated = re.sub(r'(<meta name="description" content="Browse )[\d,]+\+', lambda mm: mm.group(1) + rounded, updated, count=1)

    if updated == html:
        print(f"No changes. {len(new)} listings.")
        return

    html_path.write_text(updated, encoding="utf-8")
    print(f"Gallery updated: {len(current)} -> {len(new)} listings")
    for label, items in (("Added", added), ("Removed", removed), ("Blank field protected", kept)):
        if items:
            print(f"\n{label} ({len(items)}):")
            for n in items[:50]:
                print(f"  - {n}")


if __name__ == "__main__":
    main()
