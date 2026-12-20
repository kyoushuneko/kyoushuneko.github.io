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
import html as html_lib
import json
import os
import re
import sys
from pathlib import Path

from product_catalog import (
    local_images,
    media_manifest,
    normalize_release_bundle,
    product_path,
    public_name,
    sanitize_tags,
    webp_dimensions,
)

SITE_URL = os.environ.get("SITE_URL", "https://www.kyoushuneko.com").rstrip("/")
GALLERY_URL = f"{SITE_URL}/gallery/"
OG_IMAGE_URL = f"{SITE_URL}/assets/og-gallery.jpg"
OG_IMAGE_ALT = (
    "Kyoushuneko Miniatures STL Gallery showcasing 28mm Weird War WW2, "
    "feudal Japanese Fantasy, and Grimdark Sci-Fi miniatures"
)
ITEM_LIST_LIMIT = 36

FIELDS = ["name", "url", "category", "price", "image_url",
          "is_free", "published_at", "tags", "collection", "currency"]
PATTERN = re.compile(r"(allProducts = )(\[.*?\])(;\n)", re.S)


def esc(value):
    return html_lib.escape(str(value or ""), quote=True)


def replace_block(page, marker, content):
    start, end = f"<!-- {marker} -->", f"<!-- /{marker} -->"
    pat = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if not pat.search(page):
        sys.exit(f"ERROR: could not find `{start}...{end}` markers in gallery/index.html")
    return pat.sub(lambda _: f"{start}\n{content}\n{end}", page, count=1)


def build_gallery_meta(products):
    total = len(products)
    rounded = f"{(total // 100) * 100:,}+"
    title = f"STL Gallery: {rounded} Weird War & WW2 Miniatures | Kyoushuneko"
    desc = (
        f"Browse {total:,} STL miniatures for 3D printing: 28mm Weird War WW2, "
        "feudal Japanese & 32mm Fantasy, Sci-Fi & Grimdark, Historical & Modern tabletop lines."
    )
    meta_html = "\n".join([
        f'<link rel="canonical" href="{esc(GALLERY_URL)}">',
        f"<title>{esc(title)}</title>",
        f'<meta name="description" content="{esc(desc)}">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="Kyoushuneko Miniatures">',
        f'<meta property="og:title" content="{esc(title)}">',
        f'<meta property="og:description" content="{esc(desc)}">',
        f'<meta property="og:url" content="{esc(GALLERY_URL)}">',
        f'<meta property="og:image" content="{esc(OG_IMAGE_URL)}">',
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        f'<meta property="og:image:alt" content="{esc(OG_IMAGE_ALT)}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{esc(title)}">',
        f'<meta name="twitter:description" content="{esc(desc)}">',
        f'<meta name="twitter:image" content="{esc(OG_IMAGE_URL)}">',
        f'<meta name="twitter:image:alt" content="{esc(OG_IMAGE_ALT)}">',
    ])
    return title, desc, meta_html


def build_gallery_jsonld(products, title, desc):
    newest = [p for p in products if p.get("product_path")][:ITEM_LIST_LIMIT]
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "CollectionPage",
                "@id": f"{GALLERY_URL}#collection",
                "name": title,
                "description": desc,
                "url": GALLERY_URL,
                "isPartOf": {
                    "@type": "WebSite",
                    "name": "Kyoushuneko Miniatures",
                    "url": f"{SITE_URL}/",
                },
                "breadcrumb": {"@id": f"{GALLERY_URL}#breadcrumb"},
                "mainEntity": {"@id": f"{GALLERY_URL}#newest-items"},
            },
            {
                "@type": "BreadcrumbList",
                "@id": f"{GALLERY_URL}#breadcrumb",
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": 1,
                        "name": "Home",
                        "item": f"{SITE_URL}/",
                    },
                    {
                        "@type": "ListItem",
                        "position": 2,
                        "name": "Gallery",
                        "item": GALLERY_URL,
                    },
                ],
            },
            {
                "@type": "ItemList",
                "@id": f"{GALLERY_URL}#newest-items",
                "name": "Newest STL Miniatures",
                "numberOfItems": len(newest),
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": idx,
                        "url": f"{SITE_URL}{p['product_path']}",
                        "name": public_name(p["name"]),
                    }
                    for idx, p in enumerate(newest, 1)
                ],
            },
        ],
    }
    payload = json.dumps(graph, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{payload}</script>'


def build_gallery_intro(products):
    total = len(products)
    cols = set()
    ww2_count = 0
    fantasy_count = 0
    for p in products:
        col, _ = normalize_release_bundle(p.get("name"), p.get("collection"), p.get("category"))
        if col:
            cols.add(col)
        cat = p.get("category") or ""
        if cat == "WW2":
            ww2_count += 1
        elif cat == "Fantasy":
            fantasy_count += 1
    return (
        '<section class="gallery-intro" aria-labelledby="gallery-heading">\n'
        '      <h1 id="gallery-heading">STL Miniature Gallery</h1>\n'
        f'      <p>Browse {total:,} 3D-printable STL miniatures across {len(cols)} collections, '
        f'including {ww2_count:,} 28mm Weird War and historical WW2 figures compatible with Bolt Action '
        f"and Konflikt &#x27;47, {fantasy_count:,} feudal Japanese and 32mm Fantasy models, plus Sci-Fi, "
        'Grimdark, Historical, and Modern lines. Available on MyMiniFactory and Patreon, or find physical '
        'prints via our <a href="/merchants/">licensed merchants</a> and '
        '<a href="/factions/">browse by faction</a>.</p>\n'
        '    </section>'
    )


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
            p["tags"] = sanitize_tags(p.get("tags", ""))
            p["product_path"] = product_path(p)
            dims = None
            if p["product_path"]:
                cached = local_images(p, site_root, manifest)
                if cached:
                    p["image_url"] = cached[0]
                    dims = webp_dimensions(site_root / cached[0].lstrip("/"))
            if dims and dims != (720, 720):
                p["w"], p["h"] = dims
            deduped.append(p)
    new = sorted(deduped, key=lambda p: p["published_at"], reverse=True)

    added = [p["name"] for p in new if p["url"] not in old_by_url]
    new_urls = {p["url"] for p in new}
    removed = [p["name"] for p in current if p["url"] not in new_urls]

    data = json.dumps(new, ensure_ascii=False).replace("<", "\\u003c")
    updated = html[:m.start(2)] + data + html[m.end(2):]
    title, desc, meta_html = build_gallery_meta(new)
    updated = replace_block(updated, "gallery-meta", meta_html)
    updated = replace_block(updated, "gallery-jsonld", build_gallery_jsonld(new, title, desc))
    updated = replace_block(updated, "gallery-intro", build_gallery_intro(new))

    if updated == html:
        print(f"No changes. {len(new)} listings.")
        return

    html_path.write_text(updated, encoding="utf-8", newline="\n")
    print(f"Gallery updated: {len(current)} -> {len(new)} listings")
    for label, items in (("Added", added), ("Removed", removed), ("Blank field protected", kept)):
        if items:
            print(f"\n{label} ({len(items)}):")
            for n in items[:50]:
                print(f"  - {n}")


if __name__ == "__main__":
    main()
