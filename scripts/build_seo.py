"""
Generate search-engine pages from the product data in gallery/index.html.

Creates (all regenerated every run, so they always match the gallery):
  factions/index.html            hub page: every faction, grouped by category
  factions/<slug>/index.html     one page per collection, real HTML Google can read
  products/<slug>/index.html     one page per eligible listing
  sitemap.xml, robots.txt

Run after build_gallery.py.  Usage: python scripts/build_seo.py
SITE_URL env var sets the public address (default https://www.kyoushuneko.com).
The sitemap also lists the hand-written main-site pages in STATIC_PAGES.
"""
import html
import json
from site_header import HEADER_CSS, header_html  # one shared header
import os
import re
import shutil
from datetime import datetime, timezone
from collections import Counter, defaultdict
from pathlib import Path

from build_products import build_product_pages
from product_catalog import DISPLAY_NAME, SEO_EXCLUDE, normalize_release_bundle, product_path

SITE_URL = os.environ.get("SITE_URL", "https://www.kyoushuneko.com").rstrip("/")
ROOT = Path(__file__).resolve().parent.parent
MAIN_SITE = SITE_URL
PATREON = "https://www.patreon.com/Kyoushuneko_Miniatures"
MMF_PROFILE = "https://www.myminifactory.com/users/kyoushuneko"
MMF_TRIBES = "https://www.myminifactory.com/users/kyoushuneko"

# Hand-written main-site pages (paths), added to the sitemap every run.
STATIC_PAGES = ["/merchants/", "/join/", "/where-to-buy/", "/faq/", "/welcome/", "/commissions/", "/as-seen-on/", "/about/", "/privacy-policy/", "/cookie-policy/", "/legal-notice/"]

# Category order on the hub page: Weird War first (core), Fantasy second (2027 focus), then the rest.
CATEGORY_ORDER = ["WW2", "Fantasy", "Sci-Fi", "Historical", "Modern Warfare", "Bundles", "Other"]

MIN_ITEMS = 3          # smaller collections are too thin for their own page

# Models that also belong on another faction page. MMF keeps each model in one
# collection, but players browse by army, so e.g. the Alien Invader models
# (MMF collection "Scifi") also show on the German Army page.
CROSS_LIST = [
    (re.compile(r"German Weird War", re.I), "WW2 German Army"),
    (re.compile(r"Chinese\s+Mutant Synths NRA", re.I), "WW2 Chinese NRA / Nationalists"),
]

# What's in each WW2 range, in one line (shown under the faction heading and used
# in the search description). Written from the catalogue's unit names. IP rules:
# no Warlord unit names, no stat lines, compatibility wording only.
FACTION_COPY = {
    "WW2 Australia": "Australian infantry squads, Bush Walker recon walkers, PIAT and medic teams, and heroes including General Thomas Blamey and Sgt. Kelly.",
    "WW2 Chinese NRA / Nationalists": "Nationalist riflemen, SMG and LMG teams, cavalry with dadao swords, pack mules, an M116 howitzer and light tanks.",
    "WW2 Finland": "Finnish riflemen, sniper and mortar teams, Weird War ice shock troopers, Frost Seers, Ice Trolls and the Sisu Ice Golem, plus the White Death hero.",
    "WW2 German Army": "Night Stalkers, Vampiric Werebat Mutants, Rift Blood Commandos, Luftwaffe officers and auxiliaries, and a Luftwaffe flying saucer.",
    "WW2 Great Britain": "British rifle, LMG and MMG teams, Heavy Tesla Rifle teams, a Corgi dog handler team, and Automaton walkers in skirmisher, artillery, anti-tank and anti-aircraft builds.",
    "WW2 Imperial Japan": "Imperial Japanese riflemen, SMG and HMG teams, Assault Shadow Ninja, naval escorts, armored infantry, the Type 9 Ika naval walker and Admiral Yamamoto.",
    "WW2 India": "Indian infantry with sniper, mortar, PIAT, anti-tank and HMG teams, a flamethrower, forward scouts and an Indian Pattern Carrier.",
    "WW2 Papuan New Guinea": "Papuan Infantry riflemen and NCOs for Pacific theatre forces.",
    "WW2 Soviet": "Maidens of War infantry and commissars, Armored Assault Bears, flamethrower teams and NCOs.",
    "WW2 USA": "USMC riflemen, BAR, bazooka, flamethrower and combat shotgun teams, armored shock infantry, a Heavy Assault Walker, a Jeep and an M3 105mm howitzer.",
    "Dungeons and Dragons": "32mm fantasy tabletop RPG adventurers and characters including dwarf magicians, desert rangers, gunslingers, explorers, fisherfolk and a musketeer, compatible with Dungeons and Dragons and similar RPGs.",
}

# Intro text per category. Compatibility language follows the studio's IP rules:
# Bolt Action / Konflikt '47 for WW2 only; no Games Workshop names anywhere.
CATEGORY_COPY = {
    "WW2": ("WW2 STL miniatures",
            "historical and Weird War WW2 miniatures for 28mm tabletop wargames, "
            "compatible with Bolt Action and Konflikt '47"),
    "Sci-Fi": ("Sci-Fi STL miniatures",
               "grimdark sci-fi infantry, heroes and vehicles for sci-fi wargaming"),
    "Fantasy": ("Fantasy STL miniatures",
                "32mm Fantasy wargaming army miniatures: rank-and-file regiments, "
                "command groups and heroes for mass-battle and skirmish games"),
    "Historical": ("Historical STL miniatures", "historical wargaming miniatures"),
    "Modern Warfare": ("Modern Warfare STL miniatures",
                       "modern warfare operators and squads for skirmish games"),
    "Bundles": ("Monthly release bundles",
                "complete monthly release bundles: a whole army drop in one download"),
    "Other": ("Free & other STL miniatures", "3D-printable tabletop miniatures"),
}


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "collection"


def esc(s):
    return html.escape(str(s or ""), quote=True)


def load_products():
    h = (ROOT / "gallery" / "index.html").read_text(encoding="utf-8")
    m = re.search(r"allProducts = (\[.*?\]);\n", h, re.S)
    products = json.loads(m.group(1))
    for p in products:  # same rule as the gallery: monthly release bundles live under Bundles
        col, cat = normalize_release_bundle(p.get("name"), p.get("collection"), p.get("category"))
        if col != (p.get("collection") or ""):
            p["collection"] = col
            p["category"] = cat
    for p in products:
        p["product_path"] = product_path(p)
    for p in products:
        if p.get("collection") in DISPLAY_NAME:
            p["collection"] = DISPLAY_NAME[p["collection"]]
    return products


def price_label(p):
    if str(p.get("is_free")) == "True" or p.get("price") in ("0", "0.00", "", None):
        return "Free"
    return f"${float(p['price']):.2f}"


def page(title, description, canonical, body, jsonld=None, disclaimer=None):
    ld = (f'<script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False)}</script>'
          if jsonld else "")
    note = disclaimer or "Bolt Action and Konflikt '47 are trademarks of Warlord Games. Kyoushuneko Miniatures is an independent studio, not affiliated with or endorsed by Warlord Games."
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:type" content="website">
<meta property="og:image" content="{SITE_URL}/icons/icon-512.png">
<link rel="icon" href="/favicon.ico?v=2" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/icons/icon-32.png?v=2">
<link rel="apple-touch-icon" href="/icons/icon-180.png?v=2">
{HEADER_CSS}
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:Barlow,system-ui,sans-serif;color:#1a1a1a;background:#fff;line-height:1.55}}
a{{color:inherit}}
main{{max-width:1200px;margin:0 auto;padding:28px 24px 60px}}
.crumbs{{font-size:14px;color:#666;margin-bottom:10px}} .crumbs a{{color:#666}}
h1{{font-family:Oswald,sans-serif;font-size:34px;line-height:1.15;text-transform:uppercase;letter-spacing:.01em}}
h2{{font-family:Oswald,sans-serif;font-size:22px;text-transform:uppercase;margin:36px 0 12px;border-bottom:2px solid #e02020;display:inline-block}}
.lead{{max-width:760px;margin:12px 0 18px;color:#333;font-size:17px}}
.cta{{display:flex;gap:10px;flex-wrap:wrap;margin:6px 0 8px}}
.btn{{font-family:Oswald,sans-serif;text-transform:uppercase;font-size:14px;letter-spacing:.04em;padding:9px 16px;border:2px solid #e02020;text-decoration:none;border-radius:3px}}
.btn.red{{background:#c9231d;color:#fff}} .btn:hover{{background:#aa1c17;color:#fff;border-color:#aa1c17}}
.btn.green{{background:#15743b;border-color:#15743b;color:#fff}} .btn.green:hover{{background:#105e2f;border-color:#105e2f}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(195px,1fr));gap:14px;margin-top:18px}}
.card{{background:#fff;border:1px solid #e0e0e0;border-radius:4px;overflow:hidden;transition:transform .18s,border-color .18s,box-shadow .18s}}
.card:hover{{transform:translateY(-2px);border-color:#e02020;box-shadow:0 4px 20px rgba(224,32,32,0.12)}}
.card-img-wrap{{position:relative;width:100%;aspect-ratio:1;overflow:hidden;background:#efefef}}
.card-img{{width:100%;height:100%;object-fit:cover;display:block;transition:transform .3s}}
.card:hover .card-img{{transform:scale(1.05)}}
.card-body{{padding:9px 11px 11px;border-top:1px solid #e0e0e0}}
.card-collection{{font-size:9px;font-family:Oswald,sans-serif;letter-spacing:.1em;color:#e02020;margin-bottom:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-transform:uppercase}}
.card-name{{font-size:13px;font-weight:500;line-height:1.3;margin-bottom:8px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;min-height:34px}}
.card-date{{font-size:11px;color:#676d75;margin-bottom:4px;letter-spacing:.03em}}
.card-footer{{display:flex;align-items:center;justify-content:space-between;gap:6px}}
.card-price{{font-family:Oswald,sans-serif;font-size:14px;font-weight:700}}
.card-price.free{{color:#e02020;font-size:11px}}
.mmf-btn{{display:inline-block;padding:4px 12px;background:#c9231d;color:#fff;font-family:Oswald,sans-serif;font-size:10px;letter-spacing:.08em;text-decoration:none;border-radius:2px;transition:background .15s;white-space:nowrap;text-transform:uppercase}}
.mmf-btn:hover{{background:#aa1c17}}
@media(max-width:600px){{.grid{{grid-template-columns:1fr 1fr;gap:10px}}}}
.cats{{margin-top:28px;display:flex;flex-direction:column;gap:10px}}
details.cat{{border:1px solid #e0e0e0;border-radius:4px;background:#fff}}
details.cat[open]{{border-color:#e02020}}
details.cat summary{{list-style:none;cursor:pointer;display:flex;align-items:center;gap:14px;padding:16px 18px;user-select:none}}
details.cat summary::-webkit-details-marker{{display:none}}
details.cat summary:hover{{background:#fafafa}}
.cat-name{{font-family:Oswald,sans-serif;font-weight:700;font-size:20px;text-transform:uppercase;letter-spacing:.01em}}
.cat-meta{{color:#666;font-size:14px}}
.chev{{margin-left:auto;font-size:26px;line-height:1;color:#e02020;transition:transform .2s;transform:rotate(90deg)}}
details.cat[open] .chev{{transform:rotate(-90deg)}}
details.cat .cols{{padding:0 18px 18px}}
.cols{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px;margin-top:6px}}
.col{{display:flex;gap:12px;align-items:center;border:1px solid #e0e0e0;border-radius:4px;padding:8px;text-decoration:none}}
.col:hover{{border-color:#e02020}}
.col img{{width:64px;height:64px;object-fit:cover;border-radius:3px;background:#f5f5f5}}
.col b{{font-family:Oswald,sans-serif;font-weight:500;display:block;line-height:1.2}} .col span{{font-size:13px;color:#666}}
footer{{border-top:1px solid #e0e0e0;padding:22px 24px;font-size:14px;color:#666;text-align:center}}
html[data-theme="dark"]{{color-scheme:dark}}
html[data-theme="dark"] body{{background:#121417;color:#eceef0}}
html[data-theme="dark"] .crumbs,html[data-theme="dark"] .crumbs a{{color:#9aa1aa}}
html[data-theme="dark"] .lead{{color:#c6cbd1}}
html[data-theme="dark"] .btn:not(.red):not(.green){{color:#eceef0;border-color:#e02020;background:transparent}}
html[data-theme="dark"] .btn:not(.red):not(.green):hover{{background:#c9231d;color:#fff}}
html[data-theme="dark"] .card,html[data-theme="dark"] details.cat,html[data-theme="dark"] .col{{background:#1a1d21;border-color:#2a2e33;color:#eceef0}}
html[data-theme="dark"] .card-img-wrap,html[data-theme="dark"] .col img{{background:#23272d}}
html[data-theme="dark"] .card-body{{border-top-color:#2a2e33}}
a:focus-visible,summary:focus-visible{{outline:2px solid #b5201a;outline-offset:2px}}
.card-img-wrap:focus-visible,.card .mmf-btn:focus-visible{{outline-offset:-2px}}
html[data-theme="dark"] a:focus-visible,html[data-theme="dark"] summary:focus-visible{{outline-color:#ff827a}}
html[data-theme="dark"] .card-collection,html[data-theme="dark"] .card-price.free,html[data-theme="dark"] .chev{{color:#ff827a}}
html[data-theme="dark"] .card-date,html[data-theme="dark"] .cat-meta,html[data-theme="dark"] .col span{{color:#9aa1aa}}
html[data-theme="dark"] details.cat summary:hover{{background:#22262c}}
html[data-theme="dark"] details.cat[open],html[data-theme="dark"] .col:hover,html[data-theme="dark"] .card:hover{{border-color:#e02020}}
html[data-theme="dark"] footer{{border-top-color:#2a2e33;color:#9aa1aa}}
</style>
{ld}
<link rel="stylesheet" href="/assets/fonts.css">
<link rel="stylesheet" href="/assets/privacy.css?v=2">
<script src="/assets/privacy.js" defer></script>
</head>
<body>
{header_html("/factions/")}
<main>
{body}
</main>
<footer>Kyoushuneko Miniatures: 3D-printable STL tabletop miniatures. Files available on
<a href="{PATREON}" rel="noopener">Patreon</a> and <a href="{MMF_PROFILE}" rel="noopener">MyMiniFactory</a>.<br>
<small>{html.escape(str(note), quote=False)}</small>
<nav class="legal-links" aria-label="Legal">
  <a href="/privacy-policy/">Privacy Policy</a>
  <a href="/cookie-policy/">Cookie Policy</a>
  <a href="/legal-notice/">Legal Notice (Aviso Legal)</a>
  <a href="/cookie-policy/#cookie-settings" data-cookie-settings>Cookie Settings</a>
</nav>
</footer>
</body>
</html>
"""


def product_card(p, free_samples=False):
    free = price_label(p) == "Free"
    price = ('<span class="card-price free">FREE</span>' if free
             else f'<span class="card-price">{price_label(p)}</span>')
    action = "Download free STL" if free_samples and free else "Get STL"
    date = ""
    if p.get("published_at"):
        try:
            dt = datetime.fromisoformat(p["published_at"].replace("Z", "+00:00"))
            date = f"{dt.strftime('%b')} {dt.day}, {dt.year}"
        except ValueError:
            pass
    detail_url = p["product_path"] or p["url"]
    return (f'<div class="card"><a class="card-img-wrap" href="{esc(detail_url)}" rel="noopener" style="display:block">'
            f'<img class="card-img" src="{esc(p["image_url"])}" alt="{esc(p["name"])} STL miniature" loading="lazy"></a>'
            f'<div class="card-body"><div class="card-collection">{esc(p.get("collection") or "")}</div>'
            f'<div class="card-name"><a href="{esc(detail_url)}">{esc(p["name"])}</a></div>'
            + (f'<div class="card-date">{date}</div>' if date else "")
            + f'<div class="card-footer">{price}<a class="mmf-btn" href="{esc(p["url"])}" rel="noopener">{action}</a></div>'
            f'</div></div>')



def static_lastmods():
    """lastmod for the hand-written pages: the day each page's HTML last changed.
    Hashes live in data/page_dates.json so the date only moves when the page really changes."""
    import hashlib
    store = ROOT / "data" / "page_dates.json"
    try:
        known = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = {}
    for path in STATIC_PAGES:
        f = ROOT / path.strip("/") / "index.html"
        if not f.exists():
            out[path] = ""
            continue
        digest = hashlib.sha1(f.read_bytes()).hexdigest()
        entry = known.get(path)
        if not entry or entry.get("hash") != digest:
            entry = {"hash": digest, "date": today}
        known[path] = entry
        out[path] = entry["date"]
    store.parent.mkdir(exist_ok=True)
    store.write_text(json.dumps(known, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return out

def main():
    products = load_products()
    by_col = defaultdict(list)
    for p in products:
        if p.get("collection"):
            by_col[p["collection"]].append(p)

    # Collection -> category (majority vote of its products; blank -> Other)
    col_cat = {}
    for col, items in by_col.items():
        cats = Counter(p.get("category") or "Other" for p in items)
        col_cat[col] = cats.most_common(1)[0][0]
        if col_cat[col] not in CATEGORY_COPY:
            CATEGORY_COPY[col_cat[col]] = CATEGORY_COPY["Other"]
            CATEGORY_ORDER.insert(-1, col_cat[col])

    # Cross-list (after the category vote, so a guest model never changes a page's category)
    for p in products:
        for pat, target in CROSS_LIST:
            if target in by_col and p.get("collection") != target and pat.search(p.get("name", "")):
                by_col[target].append(p)

    # Fresh output folder every run so removed collections disappear.
    out_dir = ROOT / "factions"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir()

    pages = []  # (url, lastmod)
    hub_sections = defaultdict(list)
    for col, items in sorted(by_col.items()):
        if col in SEO_EXCLUDE or len(items) < MIN_ITEMS:
            continue
        items.sort(key=lambda p: p.get("published_at", ""), reverse=True)
        cat = col_cat[col]
        noun, blurb = CATEGORY_COPY[cat]
        slug = slugify(col)
        url = f"{SITE_URL}/factions/{slug}/"
        newest = items[0]
        intro = FACTION_COPY.get(col, "")
        if cat == "WW2":
            title = f"{col}: Weird War & WW2 STL Miniatures, 28mm | Kyoushuneko"
            heading = f"{col}: Weird War & WW2 STL miniatures"
        elif slug == "dungeons-and-dragons":
            title = "Dungeons and Dragons-Compatible Fantasy STL Miniatures | Kyoushuneko"
            heading = "Dungeons and Dragons-compatible fantasy STL miniatures"
        else:
            title = f"{col} STL Miniatures | Kyoushuneko"
            heading = f"{col} STL miniatures"
        if slug == "dungeons-and-dragons":
            desc = (f"{len(items)} 3D-printable fantasy RPG miniatures compatible with Dungeons and Dragons: "
                    f"{intro} Print-ready STL files.")[:300]
        elif intro:
            desc = (f"{intro} {len(items)} print-ready 28mm STL files, "
                    f"compatible with Bolt Action and Konflikt '47.")[:300]
        else:
            desc = (f"{len(items)} 3D-printable {col} miniatures from Kyoushuneko: {blurb}. "
                    f"Print-ready STL files.")[:300]
        latest = newest.get("published_at", "")[:10]
        free_samples = slug == "free-stl"
        if free_samples:
            title = "Free STL Samples | Kyoushuneko"
            heading = "Free STL samples"
            desc = "Download free resin-printable STL samples from Kyoushuneko Miniatures."
        grid = f'<div class="grid">{"".join(product_card(p, free_samples=free_samples) for p in items)}</div>'
        cta = f"""<div class="cta"><a class="btn red" href="{PATREON}" rel="noopener">Join Patreon</a>
<a class="btn green" href="{MMF_TRIBES}" rel="noopener">Join MMF Tribes</a>
<a class="btn" href="/merchants/">Sell prints? Commercial licence</a></div>"""
        lead_text = (
            f"{len(items)} 3D-printable tabletop fantasy miniatures compatible with Dungeons and Dragons: {esc(intro)}"
            if slug == "dungeons-and-dragons"
            else f"{len(items)} 3D-printable {esc(col)} miniatures: {esc(blurb)}.{f' {esc(intro)}' if intro else ''}"
        )
        body = f"""<div class="crumbs"><a href="/factions/">Factions</a> › {esc(cat)}</div>
<h1>{esc(heading)}</h1>
<p class="lead">{lead_text}
Every file is print-ready for resin printing. Latest addition: <b>{esc(newest['name'])}</b>{f' ({latest})' if latest else ''}.</p>
{grid if free_samples else cta}
{cta if free_samples else grid}"""
        jsonld = {
            "@context": "https://schema.org", "@type": "CollectionPage",
            "name": ("Dungeons and Dragons-Compatible Fantasy STL Miniatures"
                     if slug == "dungeons-and-dragons" else f"{col} STL Miniatures"),
            "description": desc, "url": url,
            "isPartOf": {"@type": "WebSite", "name": "Kyoushuneko Miniatures", "url": SITE_URL + "/"},
            "mainEntity": {"@type": "ItemList", "numberOfItems": len(items), "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "url": p["url"], "name": p["name"]}
                for i, p in enumerate(items)]},
        }
        d = out_dir / slug
        d.mkdir(parents=True, exist_ok=True)
        dnd_note = (
            "Dungeons & Dragons is a trademark of Wizards of the Coast. "
            "Kyoushuneko Miniatures is an independent studio, not affiliated with or endorsed by Wizards of the Coast."
            if slug == "dungeons-and-dragons" else None
        )
        (d / "index.html").write_text(page(title, desc, url, body, jsonld, disclaimer=dnd_note), encoding="utf-8", newline="\n")
        pages.append((url, latest))
        hub_sections[cat].append((col, slug, len(items), newest))

    # Hub page
    total = len(products)
    blocks = []
    for cat in CATEGORY_ORDER:
        cols = hub_sections.get(cat)
        if not cols:
            continue
        noun = CATEGORY_COPY[cat][0]
        links = "".join(
            f'<a class="col" href="/factions/{slug}/"><img src="{esc(nw["image_url"])}" alt="{esc(col)}" loading="lazy">'
            f'<div><b>{esc(col)}</b><span>{n} miniatures</span></div></a>'
            for col, slug, n, nw in sorted(cols, key=lambda c: -c[2]))
        n_minis = sum(c[2] for c in cols)
        blocks.append(
            f'<details class="cat"><summary><span class="cat-name">{esc(noun)}</span>'
            f'<span class="cat-meta">{len(cols)} faction{"s" if len(cols) != 1 else ""} · {n_minis:,} miniatures</span>'
            f'<span class="chev" aria-hidden="true">›</span></summary>'
            f'<div class="cols">{links}</div></details>')
    hub_desc = (f"Browse {total:,} 3D-printable STL miniatures from Kyoushuneko: Weird War and "
                "historical WW2 armies compatible with Bolt Action and Konflikt '47, and 32mm Fantasy "
                "wargaming armies. New army releases every month.")
    hub_body = f"""<h1>Kyoushuneko STL miniatures by faction</h1>
<p class="lead">{total:,} print-ready miniatures for tabletop wargaming: 28mm Weird War and historical WW2 forces
compatible with Bolt Action and Konflikt '47, and complete 32mm Fantasy armies, plus a back catalog of grimdark sci-fi.
A new, usable army release lands every month.</p>
<div class="cta"><a class="btn red" href="{PATREON}" rel="noopener">Join Patreon</a>
<a class="btn green" href="{MMF_TRIBES}" rel="noopener">Join MMF Tribes</a>
<a class="btn" href="/gallery/">Search the full gallery</a></div>
<div class="cats">{''.join(blocks)}</div>"""
    hub_ld = {"@context": "https://schema.org", "@type": "WebSite",
              "name": "Kyoushuneko Miniatures", "url": SITE_URL + "/",
              "publisher": {"@type": "Organization", "name": "Kyoushuneko Miniatures",
                            "url": MAIN_SITE, "logo": SITE_URL + "/icons/icon-512.png",
                            "sameAs": [PATREON, MMF_PROFILE]}}
    (out_dir / "index.html").write_text(
        page("Kyoushuneko Miniatures: Weird War, WW2 & Fantasy Army STL Miniatures",
             hub_desc, SITE_URL + "/factions/", hub_body, hub_ld), encoding="utf-8", newline="\n")

    product_pages = build_product_pages(products, ROOT, SITE_URL)
    newest_all = max((p.get("published_at", "")[:10] for p in products), default="")
    urls = ([(SITE_URL + "/", newest_all), (SITE_URL + "/gallery/", newest_all), (SITE_URL + "/factions/", newest_all)]
            + [(SITE_URL + path, lm) for path, lm in static_lastmods().items()] + pages + product_pages)
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u, lm in urls:
        sm.append(f"  <url><loc>{esc(u)}</loc>" + (f"<lastmod>{lm}</lastmod>" if lm else "") + "</url>")
    sm.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(sm) + "\n", encoding="utf-8", newline="\n")
    (ROOT / "robots.txt").write_text(
        f"User-agent: *\nDisallow: /scripts/\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8", newline="\n")

    print(f"SEO pages: hub + {len(pages)} collection pages + {len(product_pages)} product pages, sitemap with {len(urls)} URLs")


if __name__ == "__main__":
    main()
