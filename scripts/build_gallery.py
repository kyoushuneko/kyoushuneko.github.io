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
from datetime import datetime, timezone
import html as html_lib
import json
import os
import re
import sys
from pathlib import Path

from product_catalog import (
    load_seo_overrides,
    local_images,
    media_manifest,
    normalize_collection_name,
    normalize_release_bundle,
    parse_collections,
    product_collections,
    product_id,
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
PRERENDER_CARDS = 36

CATEGORY_MAP = {
    "Free STL": ["FREE STL"],
    "WW2": [
        "WW2 Finland", "WW2 Soviet", "WW2 German Army", "WW2 Australia",
        "WW2 Imperial Japan", "WW2 Chinese NRA / Nationalists", "WW2 Great Britain",
        "WW2 USA", "WW2 India", "WW2 Papuan New Guinea", "WW2 British Commonwealth",
    ],
    "Fantasy": [
        "Japanese Samurai Army (9th Age / WP)", "Chinese Cathay (9th age/ WP)",
        "Araby (9th age/ WP)", "Dwarf Army (9th Age / WP)",
        "High Elves Army (9th age / WP)", "Gaelic Wood Elf Army (9th Age / WP)",
        "Vampire Army (9th age / WP)", "Amazon (9th age/ WP)",
        "Krishnev Army (9th Age / WP)", "Krizhnev Army", "Japanese Dwarf Army",
        "Dungeons and Dragons", "Roman Orc Legion", "Green Skins Army",
        "Ordo Luminis", "Vikings Historical", "Sky Dwarves", "Spanish Maid at Arms",
    ],
    "Sci-Fi": [
        "Scifi", "Cyberpunk Dwarves (Grimdark)",
        "Sikh Desert Raiders (Grimdark)", "Shi Gun-Tai (Grimdark)",
        "Cyberpunk Green Skins (Grimdark)",
    ],
    "Historical": ["Mongol Horde"],
    "Modern Warfare": ["Rusian Modern Warfare", "Russian Modern Warfare"],
    "Anime Fan Art": ["Anime Fanart", "Anime Fan Art", "anime-fanart"],
    "Bundles": ["SCI-FI Bundle Set Collection", "Fantasy Bundle Set Collection"],
}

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
    col_to_cat = {col: cat for cat, cols in CATEGORY_MAP.items() for col in cols}
    cols = set()
    ww2_count = 0
    fantasy_count = 0
    for p in products:
        p_cols = product_collections(p)
        cols.update(p_cols)
        cat = p.get("category") or ""
        p_cats = {col_to_cat.get(c, "") for c in p_cols}
        if cat:
            p_cats.add(cat)
        if "WW2" in p_cats:
            ww2_count += 1
        elif "Fantasy" in p_cats:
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


def parse_published_at(value):
    text = (value or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def normalized_collection(product):
    col, cat = normalize_release_bundle(
        product.get("name"), product.get("collection"), product.get("category")
    )
    return col, cat


def catalog_categories(products):
    cat_map = {cat: list(cols) for cat, cols in CATEGORY_MAP.items()}
    col_to_cat = {col: cat for cat, cols in cat_map.items() for col in cols}
    present_cols = set()
    for p in products:
        primary_col, cat = normalized_collection(p)
        for col in product_collections(p):
            present_cols.add(col)
            if col not in col_to_cat:
                target_cat = (cat if col == primary_col else "") or "Other"
                cat_map.setdefault(target_cat, []).append(col)
                col_to_cat[col] = target_cat

    return cat_map, present_cols


def category_nav(products):
    cat_map, present = catalog_categories(products)

    def render(active=()):
        links = ['<a href="/gallery/">All Miniatures</a>']
        for cat, cols in cat_map.items():
            if present.isdisjoint(cols):
                continue
            key = esc(cat.lower().replace(" ", "-"))
            current = ' class="active"' if cat in active else ""
            links.append(f'<a href="/gallery/#cat={key}"{current}>{esc(cat)}</a>')
        return (
            '<nav class="category-nav" aria-label="Gallery categories">'
            f'<div><b>{len(products):,}</b> miniatures · <b>{len(present)}</b> collections</div>'
            + "".join(links) + "</nav>"
        )

    return render


def build_gallery_stats_and_sidebar(products):
    cat_map, present_cols = catalog_categories(products)
    stats_html = (
        f'    <div class="sidebar-stats"><b id="total-count">{len(products):,}</b> miniatures '
        f'· <b id="collection-count">{len(present_cols)}</b> collections</div>'
    )

    sections = []
    for cat, cols in cat_map.items():
        cat_cols = [c for c in cols if c in present_cols]
        if not cat_cols:
            continue
        cat_js = cat.replace("\\", "\\\\").replace("'", "\\'")
        if len(cat_cols) == 1:
            sections.append(
                '<div class="sidebar-section">\n'
                f'      <button class="sidebar-cat sidebar-cat-direct" type="button" onclick="setCategory(\'{esc(cat_js)}\',this)" data-cat="{esc(cat)}" data-col="{esc(cat_cols[0])}">\n'
                f'        {esc(cat)}\n'
                '      </button>\n'
                '    </div>'
            )
            continue
        all_btn = (
            f'<button class="sidebar-col sidebar-col-all" type="button" onclick="setCategory(\'{esc(cat_js)}\',this)" '
            f'data-cat-all="{esc(cat)}">All {esc(cat)}</button>'
        )
        col_buttons = all_btn + "".join(
            f'<button class="sidebar-col" type="button" onclick="setCollection(\'{esc(c.replace(chr(92), chr(92)*2).replace(chr(39), chr(92)+chr(39)))}\',this)" '
            f'data-col="{esc(c)}">{esc(c)}</button>'
            for c in cat_cols
        )
        sections.append(
            '<div class="sidebar-section">\n'
            f'      <button class="sidebar-cat" type="button" aria-expanded="false" onclick="toggleCat(this,\'{esc(cat_js)}\')" data-cat="{esc(cat)}">\n'
            f'        {esc(cat)} <span class="arrow">›</span>\n'
            '      </button>\n'
            '      <div class="sidebar-collections">\n'
            f'        {col_buttons}\n'
            '      </div>\n'
            '    </div>'
        )
    sidebar_html = f'    <div id="sidebar-cats">{"".join(sections)}</div>'
    results_html = (
        f'      <div class="results-count" id="results-count">'
        f'{len(products):,} of {len(products):,} miniatures</div>'
    )
    return stats_html, sidebar_html, results_html


def render_ssr_card(p, idx):
    price_val = 0.0
    try:
        price_val = float(p.get("price") or 0)
    except ValueError:
        price_val = 0.0
    is_free = str(p.get("is_free") or "").lower() == "true" or price_val == 0.0
    price_html = (
        '<span class="card-price free">FREE</span>'
        if is_free
        else f'<span class="card-price">${price_val:.2f}</span>'
    )
    w = p.get("w") or 720
    h = p.get("h") or 720
    load_attr = 'loading="eager" fetchpriority="high"' if idx < 6 else 'loading="lazy"'
    display_name = public_name(p.get("name"))
    img_url = p.get("image_url") or ""
    img_el = (
        f'<img class="card-img" src="{esc(img_url)}" width="{w}" height="{h}" '
        f'alt="{esc(display_name)}" {load_attr} decoding="async">'
        if img_url
        else ""
    )
    ph = f'<div class="card-placeholder" style="{"display:none" if img_url else ""}">⚔</div>'
    badge = '<span class="free-badge">Free</span>' if is_free else ""
    url = p.get("url") or "https://www.myminifactory.com/stores/kyoushuneko"
    detail = p.get("product_path") or ""
    media = f'<div class="card-img-wrap">{img_el}{ph}{badge}</div>'
    dt = parse_published_at(p.get("published_at"))
    date_tag = f'<div class="card-date">{dt.strftime("%b")} {dt.day}, {dt.year}</div>' if dt else ""
    col, _ = normalized_collection(p)
    col_label = col or "Uncategorized"
    media_html = (
        f'<a class="card-media-link" href="{esc(detail)}" aria-label="{esc(display_name)} details">{media}</a>'
        if detail
        else media
    )
    name_html = f'<a href="{esc(detail)}">{esc(display_name)}</a>' if detail else esc(display_name)
    return (
        '<div class="card ssr-card">\n'
        f'    {media_html}\n'
        '    <div class="card-body">\n'
        f'      <div class="card-collection">{esc(col_label)}</div>\n'
        f'      <div class="card-name">{name_html}</div>\n'
        f'      {date_tag}\n'
        f'      <div class="card-footer">{price_html}<a class="mmf-btn" href="{esc(url)}" target="_blank" rel="noopener">Get STL</a></div>\n'
        '    </div></div>'
    )


def build_gallery_grid(products, card_limit=PRERENDER_CARDS):
    groups = {}
    group_order = []
    for p in products:
        dt = parse_published_at(p.get("published_at"))
        key = f"{dt.year}-{dt.month:02d}" if dt else "Unknown"
        label = f"{dt.strftime('%B')} {dt.year}" if dt else "Unknown Date"
        if key not in groups:
            groups[key] = {"label": label, "items": []}
            group_order.append(key)
        groups[key]["items"].append(p)

    flat = []
    global_idx = 0
    for key in group_order:
        grp = groups[key]
        flat.append(("header", grp["label"], len(grp["items"])))
        for p in grp["items"]:
            flat.append(("card", p, global_idx))
            global_idx += 1

    rendered = []
    cards_emitted = 0
    cursor = 0
    for item in flat:
        if cards_emitted >= card_limit:
            break
        if item[0] == "header":
            _, label, count = item
            suffix = "" if count == 1 else "s"
            rendered.append(
                f'<div class="date-group-header"><span class="date-group-label">{esc(label)}</span>'
                f'<span class="date-group-count">{count} miniature{suffix}</span></div>'
            )
        else:
            _, p, idx = item
            rendered.append(render_ssr_card(p, idx))
            cards_emitted += 1
        cursor += 1

    total = len(products)
    grid_html = (
        f'      <div class="grid" id="product-grid" '
        f'data-prerendered-cursor="{cursor}" data-prerendered-total="{total}">\n'
        + "\n".join(rendered)
        + "\n      </div>\n"
        f'      <noscript><p class="noscript-note">Showing the {cards_emitted} newest miniatures. '
        f'Enable JavaScript to search and filter all {total:,} miniatures, or '
        f'<a href="/factions/">browse all factions</a>.</p></noscript>'
    )
    return grid_html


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
        item = {k: (r.get(k) or "").strip() for k in FIELDS}
        cols = parse_collections(r.get("collections"))
        if cols:
            item["collections"] = cols
        out.append(item)
    return out


def include_viewer(updated):
    for asset in (
        '<link rel="stylesheet" href="/gallery/viewer.css?v=2">',
        '<script defer src="/gallery/viewer.js?v=2"></script>',
    ):
        if asset not in updated:
            updated = updated.replace("</head>", asset + "\n</head>", 1)
    return updated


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
        p["collection"] = normalize_collection_name(p.get("collection"))
        old = old_by_url.get(p["url"])
        if old:
            for k in ("collection", "category"):
                if not p[k] and old.get(k):
                    val = normalize_collection_name(old[k]) if k == "collection" else old[k]
                    p[k] = val
                    kept.append(f"{p['name']} ({k} kept: {val})")
            if not p.get("collections") and old.get("collections"):
                old_cols = parse_collections(old.get("collections"))
                if old_cols:
                    p["collections"] = old_cols
        cols = product_collections(p)
        if len(cols) > 1:
            p["collections"] = cols
        else:
            p.pop("collections", None)
        if not p["is_free"]:
            p["is_free"] = "False"
    # New listing in a collection the scraper's category map doesn't know yet:
    # borrow the category its collection-mates already have on the site.
    col_cat = {}
    for src in (current, new):
        for q in src:
            q_col = normalize_collection_name(q.get("collection"))
            if q_col and q.get("category"):
                col_cat.setdefault(q_col, q["category"])
    for p in new:
        if not p["category"] and p["collection"] in col_cat:
            p["category"] = col_cat[p["collection"]]
            kept.append(f"{p['name']} (category from its collection: {p['category']})")
    # Duplicates by URL: keep the first occurrence.
    site_root = html_path.resolve().parent.parent
    manifest = media_manifest(site_root)
    product_overrides = load_seo_overrides(site_root).get("products", {})
    seen, deduped = set(), []
    for p in new:
        if p["url"] not in seen:
            seen.add(p["url"])
            ov = product_overrides.get(product_id(p)) or {}
            raw_tags = ov["tags"] if "tags" in ov and ov["tags"] else p.get("tags", "")
            p["tags"] = sanitize_tags(raw_tags)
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
    new = sorted(
        deduped,
        key=lambda p: (
            parse_published_at(p["published_at"]).timestamp()
            if parse_published_at(p["published_at"])
            else 0.0
        ),
        reverse=True,
    )

    added = [p["name"] for p in new if p["url"] not in old_by_url]
    new_urls = {p["url"] for p in new}
    removed = [p["name"] for p in current if p["url"] not in new_urls]

    data = json.dumps(new, ensure_ascii=False).replace("<", "\\u003c")
    updated = html[:m.start(2)] + data + html[m.end(2):]
    title, desc, meta_html = build_gallery_meta(new)
    stats_html, sidebar_html, results_html = build_gallery_stats_and_sidebar(new)
    updated = replace_block(updated, "gallery-meta", meta_html)
    updated = replace_block(updated, "gallery-jsonld", build_gallery_jsonld(new, title, desc))
    updated = replace_block(updated, "gallery-stats", stats_html)
    updated = replace_block(updated, "gallery-sidebar", sidebar_html)
    updated = replace_block(updated, "gallery-results-count", results_html)
    updated = replace_block(updated, "gallery-intro", build_gallery_intro(new))
    updated = replace_block(updated, "gallery-grid", build_gallery_grid(new))

    # The generated gallery doubles as the next build's input.
    script = '<script defer src="/assets/category-nav.js?v=2"></script>'
    updated = re.sub(
        r'<script defer src="/assets/category-nav\.js(?:\?v=\d+)?"></script>',
        script,
        updated,
    )
    if script not in updated:
        updated = updated.replace("</head>", script + "\n</head>", 1)
    updated = include_viewer(updated)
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
