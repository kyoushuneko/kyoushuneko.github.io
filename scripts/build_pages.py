"""
Build the hand-written main-site pages for www.kyoushuneko.com.

Pages:  /  /merchants/  /join/  /where-to-buy/  /faq/  /commissions/  /404.html
Also:   redirect stubs for the old Google Sites addresses (/home, /support-us, /shop ...)

The page copy lives in this file. Faction counts on the home page come from
kyoushuneko_products.csv, so the nightly job keeps them current.
Usage: python scripts/build_pages.py
"""
import csv
import html
import json
import re
import urllib.request
from collections import Counter
from pathlib import Path

from product_catalog import product_collections, sync_sitemap_lastmods
from site_header import HEADER_CSS, header_html, sync_header  # one shared header

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://www.kyoushuneko.com"
MERCHANTS_API = "https://kyoushuneko-admin.kyoushuneko.workers.dev/public/merchants.json"
EMAIL = "kyoushuneko.miniatures@gmail.com"
PATREON = "https://www.patreon.com/c/Kyoushuneko_Miniatures"
PATREON_JOIN = "https://www.patreon.com/c/Kyoushuneko_Miniatures/membership"
PATREON_MERCHANT = "https://www.patreon.com/checkout/Kyoushuneko_Miniatures?rid=10095922"
MMF = "https://www.myminifactory.com/users/kyoushuneko"
MMF_TRIBES = "https://www.myminifactory.com/tribes/kyoushuneko"
MMF_STORE = "https://www.myminifactory.com/users/kyoushuneko?show=store"
CULTS = "https://cults3d.com/en/users/kyoushuneko_miniatures/3d-models"
DISCORD = "https://discord.gg/TsUdkq4"
FACEBOOK = "https://www.facebook.com/Kyoushuneko.Miniatures"
INSTAGRAM = "https://www.instagram.com/kyoushuneko_miniatures/"
ASSET_ROOT = "/"  # prefix for fetched assets

IMG = "https://assets.myminifactory.com/object-images/"
FALLBACK_HERO = [  # (image, alt, link): used for social previews and if the CSV is unavailable
    (IMG + "6289b0791e3d9/images/720X720-german-tiger-tank-mech-body.jpg",
     "German Tiger tank mech, Weird War WW2 STL miniature", "/factions/ww2-german-army/"),
    (IMG + "63163348bf12d/images/720X720-sci-02-usmc-heavy-assault-walker.jpg",
     "USMC heavy assault walker STL miniature", "/factions/ww2-usa/"),
    (IMG + "63b2445478bb9/images/720X720-scifi-07-soviet-medium-walker.jpg",
     "Soviet medium walker STL miniature", "/factions/ww2-soviet/"),
    (IMG + "661694b4c49438.39568929/images/720X720-sci-01-australian-heavy-armored-bush-ranger-nco-sgt-kelly-a.jpg",
     "Australian heavy armoured bush ranger NCO STL miniature", "/factions/ww2-australia/"),
    (IMG + "62c58adcd8acf/images/720X720-sci-01-japanese-heavy-attack-mech.jpg",
     "Japanese heavy attack mech STL miniature", "/factions/ww2-imperial-japan/"),
    (IMG + "62c2a3ac250f3/images/720X720-bef-automaton.jpg",
     "British automaton STL miniature", "/factions/ww2-great-britain/"),
]

# Factions shown on the home page (collection name in the CSV, page slug).
WW2_FACTIONS = ["WW2 Imperial Japan", "WW2 Finland", "WW2 Great Britain", "WW2 German Army",
                "WW2 Soviet", "WW2 Australia", "WW2 Chinese NRA / Nationalists", "WW2 USA", "WW2 India"]
FANTASY_FACTIONS = ["Japanese Samurai Army (9th Age / WP)", "Chinese Cathay (9th age/ WP)",
                    "Araby (9th age/ WP)", "Dwarf Army (9th Age / WP)", "Amazon (9th age/ WP)",
                    "High Elves Army (9th age / WP)", "Spanish Maid at Arms"]

def _merchant_href(m):
    for key in ("url", "otherUrls", "fb", "ig", "tiktok"):
        val = str(m.get(key) or "").strip()
        if val.startswith(("https://", "http://")):
            return val
    email = str(m.get("customerEmail") or "").strip()
    if email and "@" in email:
        return f"mailto:{email}"
    return ""


def load_sellers():
    """Licensed merchants synced from Admin /public/merchants.json with data/sellers.csv fallback."""
    csv_rows = list(csv.DictReader(open(ROOT / "data" / "sellers.csv", encoding="utf-8")))
    for r in csv_rows:
        r["place"] = ", ".join(x for x in (r["city"], r["country"]) if x and x != "Online")
        if r["city"] == "Online":
            r["place"] = f"Online store, {r['country']}"
        r["official"] = "kyoushuneko" in r["name"].lower()

    try:
        req = urllib.request.Request(MERCHANTS_API, headers={"User-Agent": "kyoushuneko-site-build/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        live = payload.get("merchants") if isinstance(payload, dict) and payload.get("ok") else None
    except Exception:
        live = None

    if not live:
        return csv_rows

    rows = []
    seen = set()
    for m in live:
        name = str(m.get("store") or "").strip()
        if not name:
            continue
        seen.add(re.sub(r"[^a-z0-9]", "", name.lower()))
        city = str(m.get("city") or "").strip()
        state = str(m.get("state") or "").strip()
        country = str(m.get("country") or "").strip()
        place = str(m.get("location") or "").strip() or ", ".join(x for x in (city, state, country) if x)
        lat = m.get("lat")
        lng = m.get("lng")
        rows.append({
            "name": name,
            "url": _merchant_href(m),
            "city": city,
            "country": country,
            "region": str(m.get("region") or "Other").strip() or "Other",
            "lat": "" if lat is None else str(lat),
            "lng": "" if lng is None else str(lng),
            "place": place,
            "official": False,
        })

    for r in csv_rows:
        if r.get("official") and re.sub(r"[^a-z0-9]", "", r["name"].lower()) not in seen:
            rows.append(r)

    region_order = {"Europe": 0, "North America": 1, "Oceania": 2, "Australia": 2, "Asia": 3, "South America": 4, "Other": 5}
    rows.sort(key=lambda r: (region_order.get(r["region"], 9), r["name"].lower()))
    return rows


SELLERS = load_sellers()
STOCKISTS = {}
for _r in SELLERS:
    STOCKISTS.setdefault(_r["region"], []).append((_r["name"], _r["url"], _r["place"]))

# Old Google Sites addresses -> new pages
REDIRECTS = {
    "home": "/",
    "support-us": "/join/",
    "shop": "/where-to-buy/",
    "shop/digital-store": "/where-to-buy/#digital",
    "art-commission": "/commissions/",
    "kickstarter": "/",
    "kickstarter/creatures_of_the_night": "/",
    "faq/mmf-download-tutorial": "/faq/#download",
    "faq/cgt-tutorial": "/faq/#download",
    "faq/i-didnt-get-what-i-want": "/faq/#billing",
    "faq/double-charged": "/faq/#billing",
    # Old Squarespace "previous releases" pages (Google still had these on record, Dec 2026).
    "previous-releases": "/factions/",
    "previous-releases/ww2": "/factions/",
    "previous-releases/sci-fi": "/factions/",
    "previous-releases/sci-fi/cyberpunk": "/factions/",
    "previous-releases/fantasy": "/factions/",
    "game-scenarios": "/factions/",
    "game-scenarios/weird-war-47-scenario-assault-on-the-icebound-outpost": "/factions/",
    **{f"previous-releases/ww2/{s}": f"/factions/{s}/" for s in (
        "ww2-australia", "ww2-chinese-nra-nationalists", "ww2-finland", "ww2-german-army",
        "ww2-great-britain", "ww2-imperial-japan", "ww2-india", "ww2-papuan-new-guinea",
        "ww2-soviet", "ww2-usa")},
}



def esc(s):
    return html.escape(str(s), quote=True)


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def shell(path, title, desc, body, jsonld=None, image=None):
    canonical = SITE + path
    video_page = path in ("/", "/as-seen-on/")
    lds = jsonld if isinstance(jsonld, list) else ([jsonld] if jsonld else [])
    ld = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in lds)
    og_image = image or FALLBACK_HERO[0][0]
    site_css_v = 21 if path == "/where-to-buy/" else (20 if video_page else 19)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Kyoushuneko Miniatures">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{esc(og_image)}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/favicon.ico?v=2" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/icons/icon-32.png?v=2">
<link rel="apple-touch-icon" href="/icons/icon-180.png?v=2">
<link rel="stylesheet" href="/assets/site.css?v={site_css_v}">
<script>document.documentElement.classList.add('js')</script>
<script src="/assets/site.js?v=1" defer></script>
{HEADER_CSS}
{ld}
<link rel="stylesheet" href="/assets/privacy.css?v={3 if video_page else 2}">
<script src="/assets/privacy.js{'?v=2' if video_page else ''}" defer></script>
</head>
<body>
{header_html(path)}
<main>
{body}
</main>
<footer class="site-footer">
  <div class="wrap">
    <div>
      <img src="/Transparent-Black-Bg-Logo-Horizontal.png" alt="Kyoushuneko Miniatures" width="152" height="38">
      <p>3D-printable STL miniatures for tabletop wargaming: Weird War, WW2 and Fantasy armies, with new releases every month.</p>
    </div>
    <div>
      <h3>Explore</h3>
      <ul>
        <li><a href="/gallery/">Gallery</a></li>
        <li><a href="/factions/">Factions</a></li>
        <li><a href="/join/">Join Patreon or Tribes</a></li>
        <li><a href="/welcome/">New members: start here</a></li>
        <li><a href="/merchants/">Merchants</a></li>
        <li><a href="/where-to-buy/">Physical prints</a></li>
        <li><a href="/commissions/">Commissions</a></li>
        <li><a href="/as-seen-on/">As seen on</a></li>
        <li><a href="/about/">About us</a></li>
        <li><a href="/faq/">FAQ</a></li>
      </ul>
    </div>
    <div>
      <h3>Find us</h3>
      <ul>
        <li><a href="{PATREON}" rel="noopener">Patreon</a></li>
        <li><a href="{MMF}" rel="noopener">MyMiniFactory</a></li>
        <li><a href="{CULTS}" rel="noopener">Cults3D</a></li>
        <li><a href="{DISCORD}" rel="noopener">Discord</a></li>
        <li><a href="{FACEBOOK}" rel="noopener">Facebook</a></li>
        <li><a href="{INSTAGRAM}" rel="noopener">Instagram</a></li>
        <li><a href="mailto:{EMAIL}">Email</a></li>
      </ul>
    </div>
    <p class="copy">&copy; Kyoushuneko Miniatures. All rights reserved. Bolt Action and Konflikt '47 are trademarks of Warlord Games. Kyoushuneko Miniatures is an independent studio, not affiliated with or endorsed by Warlord Games. Game names are used only to describe compatibility.</p>
  </div>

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


def faction_counts():
    rows = list(csv.DictReader(open(ROOT / "kyoushuneko_products.csv", encoding="utf-8-sig")))
    counts = Counter()
    for r in rows:
        for col in product_collections(r):
            counts[col] += 1
    return len(rows), counts


def faction_list(names, counts):
    items = []
    for name in names:
        if counts.get(name, 0) < 3:
            continue
        label = re.sub(r"\s*\((9th|WP).*?\)", "", name, flags=re.I).replace("WW2 ", "")
        items.append(f'<li><a href="/factions/{slugify(name)}/"><span>{esc(label)}</span>'
                     f'<span class="n">{counts[name]} minis</span></a></li>')
    return f'<ul class="faction-list">{"".join(items)}</ul>'


ORG = {
    "@context": "https://schema.org", "@type": "Organization",
    "name": "Kyoushuneko Miniatures", "url": SITE + "/",
    "logo": SITE + "/icons/icon-512.png", "email": EMAIL,
    "sameAs": [PATREON, MMF, FACEBOOK, INSTAGRAM],
}


# ── Home page image grid: rotates every second day ─────────────────────────────
# 3 Weird War + 3 Fantasy minis; the big tile is always Weird War. Picked from each
# group's most-liked minis plus the newest releases, so it mixes proven favourites
# with fresh drops. The nightly gallery job rebuilds the page, so it changes on its own.
HERO_WW = re.compile(r"weird war|\bmechs?\b|walker|automaton|mutant|jetpack|alien|zombie", re.I)
HERO_SKIP = re.compile(r"\bheads?\b|\bbits\b|\bbases?\b|horse mount|\barms\b|weapons?\b|banner|"
                       r"release|bundle|\bpack\b|\bprops?\b|scenery|terrain", re.I)
HERO_SKIP_COLLECTIONS = ("Grimdark", "Anime", "FREE STL", "Dungeons and Dragons")
HERO_DAYS = 2           # new set every 2 days
HERO_TOP, HERO_NEW = 24, 12


def _hero_alt(name):
    alt = re.sub(r"\s+ww2\b", "", name, flags=re.I)
    alt = re.sub(r"\s*\|\s*", ", ", alt).strip(" ,")
    return f"{alt} STL miniature"


def _hero_link(collection, url):
    slug = slugify(collection)
    return f"/factions/{slug}/" if (ROOT / "factions" / slug / "index.html").exists() else url


def pick_hero(today=None):
    import datetime, random
    try:
        rows = list(csv.DictReader(open(ROOT / "kyoushuneko_products.csv", encoding="utf-8-sig")))
    except OSError:
        return FALLBACK_HERO
    ok = [r for r in rows if r.get("image_url") and not HERO_SKIP.search(r["name"])
          and not any(s in (r.get("collection") or "") for s in HERO_SKIP_COLLECTIONS)
          and not any("Anime" in c for c in product_collections(r))]
    ww = [r for r in ok if HERO_WW.search(r["name"])]
    fan = [r for r in ok if r.get("category") == "Fantasy" and not HERO_WW.search(r["name"])]
    day = (today or datetime.date.today()).toordinal() // HERO_DAYS
    rng = random.Random(day)

    def choose(pool, k):
        liked = sorted(pool, key=lambda r: -int(r.get("likes_count") or 0))[:HERO_TOP]
        newest = sorted(pool, key=lambda r: r.get("published_at") or "", reverse=True)[:HERO_NEW]
        cands = list({r["url"]: r for r in liked + newest}.values())
        rng.shuffle(cands)
        picked, seen = [], set()
        for r in cands:                       # different factions first
            if r["collection"] not in seen:
                picked.append(r); seen.add(r["collection"])
            if len(picked) == k:
                return picked
        return (picked + [r for r in cands if r not in picked])[:k]

    if len(ww) < 3 or len(fan) < 3:
        return FALLBACK_HERO
    w, f = choose(ww, 3), choose(fan, 3)
    order = [w[0], f[0], w[1], f[1], w[2], f[2]]   # big tile = Weird War; right column F/WW; bottom F/WW/F
    return [(r["image_url"], _hero_alt(r["name"]), _hero_link(r["collection"], r["url"])) for r in order]


# ── Home page showcase: 3 Weird War + 3 Fantasy factions, one slide each ───────
# Same picking rules as the old image grid (favourites + newest, new set every 2 days),
# but every slide is a different faction, so each tab can be named after its faction.
def faction_label(collection):
    label = re.sub(r"\s*\((9th|WP).*?\)", "", collection, flags=re.I).replace("WW2 ", "").strip()
    return {"Scifi": "Sci-Fi", "Chinese NRA / Nationalists": "Chinese NRA"}.get(label, label)


TAB_SHORT = {"Japanese Samurai Army": "Samurai Army", "High Elves Army": "High Elves"}
CAPTION_DROP = re.compile(r"weird war|\bww2\b|feudal jap|far east|9th age|\bsci-?fi\b", re.I)


def _slide_name(name):
    """'Assault Rifle | Rift Blood Commando | German Weird War' -> 'Assault Rifle · Rift Blood Commando'"""
    parts = [p.strip() for p in name.split("|") if p.strip()]
    keep = [p for p in parts if not CAPTION_DROP.search(p)] or parts[:1]
    return " · ".join(re.sub(r"\s+ww2$", "", p, flags=re.I) for p in keep[:2])


def pick_showcase(today=None):
    import datetime, random
    fallback = [{"img": src, "alt": alt, "link": link, "kind": "Weird War", "name": alt.replace(" STL miniature", ""),
                 "faction": faction_label(link.strip("/").split("/")[-1].replace("ww2-", "").replace("-", " ").title())}
                for src, alt, link in FALLBACK_HERO]
    try:
        rows = list(csv.DictReader(open(ROOT / "kyoushuneko_products.csv", encoding="utf-8-sig")))
    except OSError:
        return fallback
    ok = [r for r in rows if r.get("image_url") and r.get("collection") and not HERO_SKIP.search(r["name"])
          and "Bundle" not in r["collection"]
          and not any(s in r["collection"] for s in HERO_SKIP_COLLECTIONS)
          and not any("Anime" in c for c in product_collections(r))]
    ww = [r for r in ok if HERO_WW.search(r["name"]) and (r["collection"] in WW2_FACTIONS or r["collection"] == "Scifi")]
    fan = [r for r in ok if r.get("category") == "Fantasy" and not HERO_WW.search(r["name"])]
    rng = random.Random((today or datetime.date.today()).toordinal() // HERO_DAYS)

    def choose(pool, k):
        liked = sorted(pool, key=lambda r: -int(r.get("likes_count") or 0))
        newest = sorted(pool, key=lambda r: r.get("published_at") or "", reverse=True)
        front = list({r["url"]: r for r in liked[:HERO_TOP] + newest[:HERO_NEW]}.values())
        rng.shuffle(front)
        picked, seen = [], set()
        for r in front + liked:               # one mini per faction; widen the pool if needed
            if r["collection"] not in seen:
                picked.append(r); seen.add(r["collection"])
            if len(picked) == k:
                return picked
        return None

    w, f = choose(ww, 3), choose(fan, 3)
    if not w or not f:
        return fallback
    return [{"img": r["image_url"], "alt": _hero_alt(r["name"]), "link": _hero_link(r["collection"], r["url"]),
             "kind": kind, "name": _slide_name(r["name"]), "faction": faction_label(r["collection"])}
            for kind, group in (("Weird War", w), ("Fantasy", f)) for r in group]


def showcase_html():
    slides = pick_showcase()
    panes, rows = [], {}
    for i, s in enumerate(slides):
        on = i == 0
        panes.append(
            f'<a class="slide{" is-on" if on else ""}" id="sc-{i}" href="{s["link"]}" role="tabpanel" '
            f'aria-labelledby="sct-{i}"{"" if on else " hidden"}>'
            f'<span class="slide-img"><img src="{s["img"]}" alt="{esc(s["alt"])}" width="720" height="720" decoding="async"'
            f'{" fetchpriority=\"high\"" if on else " loading=\"lazy\""}></span>'
            f'<span class="slide-cap"><span class="slide-kind">{esc(s["kind"])} &middot; {esc(s["faction"])}</span>'
            f'<span class="slide-name">{esc(s["name"])}</span></span></a>')
        rows.setdefault(s["kind"], []).append(
            f'<button type="button" role="tab" id="sct-{i}" aria-controls="sc-{i}" '
            f'aria-selected="{"true" if on else "false"}" tabindex="{0 if on else -1}" title="{esc(s["faction"])}">'
            f'{esc(TAB_SHORT.get(s["faction"], s["faction"]))}</button>')
    tabs = "".join(f'<div class="sc-row"><span class="sc-group">{esc(k)}</span>{"".join(b)}</div>'
                   for k, b in rows.items())
    return (f'<div class="showcase" data-showcase><div class="sc-stage">{"".join(panes)}</div>'
            f'<div class="sc-tabs" role="tablist" aria-label="Featured factions">{tabs}</div></div>')


def home(total, counts):
    rounded = f"{(total // 100) * 100:,}+"
    countries = len({place.split(", ")[-1] for shops in STOCKISTS.values() for _, _, place in shops})
    seller_names = list(dict.fromkeys(n.replace(" (US store)", "") for shops in STOCKISTS.values() for n, _, _ in shops))
    sellers = "".join(f'<li>{esc(n)}</li>' for n in seller_names)
    ww2_links = " ".join(f'<a href="/factions/{slugify(n)}/">{esc(n.replace("WW2 ", ""))}</a>'
                         for n in WW2_FACTIONS if counts.get(n, 0) >= 3)
    fan_links = " ".join(f'<a href="/factions/{slugify(n)}/">{esc(re.sub(r"\s*\((9th|WP).*?\)", "", n, flags=re.I))}</a>'
                         for n in FANTASY_FACTIONS if counts.get(n, 0) >= 3)
    n_free = counts.get("FREE STL", 0)
    free_link = (f'\n      <p class="free-link">Not sure yet? <a href="/factions/free-stl/">Print {n_free} free models</a> '
                 f'first.</p>' if n_free >= 3 else "")
    body = f"""
<section class="hero">
  <div class="wrap">
    <div>
      <h1>Weird War armies, ready to print</h1>
      <p class="lead">Full 28mm Weird War and WW2 forces compatible with Bolt Action and Konflikt '47, plus
      32mm Fantasy regiments. Designed as complete units, so your army looks like one army. A new release every month.</p>
      <div class="btns">
        <a class="btn btn-red" href="/gallery/">Browse STL files</a>
        <a class="btn" href="/where-to-buy/">Buy physical prints</a>
        <a class="btn" href="#subscribe">Join monthly releases</a>
      </div>{free_link}
    </div>
    {showcase_html()}
  </div>
</section>

<section class="section panel">
  <div class="wrap">
    <h2>Print for your table, or for your shop</h2>
    <div class="choices">
      <div class="choice" id="subscribe">
        <h3>Print for your own table</h3>
        <p class="choice-price">From $9<small> / month</small></p>
        <ul>
          <li>Every monthly release for your tier, posted within the month</li>
          <li>A welcome pack of earlier files when you join</li>
          <li>Lychee files plus supported and unsupported STLs</li>
          <li>30% off our MyMiniFactory store</li>
          <li>Members' Discord channel and Facebook group</li>
        </ul>
        <div class="btns">
          <a class="btn btn-red" href="{PATREON_JOIN}" rel="noopener">Join on Patreon</a>
          <a class="btn btn-green" href="{MMF_TRIBES}" rel="noopener">Join on MyMiniFactory Tribes</a>
        </div>
        <p class="muted small"><a href="/join/">Compare the tiers</a></p>
      </div>
      <div class="choice choice-merchant" id="sell">
        <h3>Sell printed miniatures</h3>
        <p class="choice-price">$50<small> / month, Merchant tier</small></p>
        <ul>
          <li>A commercial licence to sell physical prints of our miniatures</li>
          <li>Every Weird War and Fantasy release, plus the welcome packs</li>
          <li><b>Your shop listed as a licensed merchant on kyoushuneko.com,</b> where buyers searching for our miniatures find you</li>
          <li>Our official renders for your shop listings</li>
          <li>50% off our MyMiniFactory store, for files you can print and sell too</li>
        </ul>
        <div class="btns">
          <a class="btn btn-red" href="{PATREON_MERCHANT}" rel="noopener">Become a licensed merchant</a>
          <a class="btn" href="/merchants/">Read the licence</a>
        </div>
      </div>
    </div>
  </div>
</section>

<section class="section">
  <div class="wrap sellers-band">
    <div>
      <h2>Licensed merchants in {countries} countries</h2>
      <p>No 3D printer? Buy finished prints from a licensed merchant near you. Run a print shop yourself?
      <a href="/merchants/">Join them</a>.</p>
      <div class="btns"><a class="btn" href="/where-to-buy/">Find a merchant near you</a></div>
    </div>
    <ul class="seller-names">{sellers}</ul>
  </div>
</section>

{seen_strip()}
<section class="section rule-top">
  <div class="wrap prose">
    <h2>Who we are</h2>
    <p>Kyoushuneko Miniatures started in 2020 with a simple goal: make the miniatures we wanted on our own
    tables and couldn't find anywhere else. It began as a solo studio and grew into a small team of artists.</p>
    <p>Our Weird War factions are grounded in real uniforms, real kit and believable military design, then
    given the twist. Our Fantasy line fills the gaps for underserved armies like Feudal Japan, Araby and
    Amazons. Either way, the goal is cohesive, tabletop-ready units that look like they belong on the same
    battlefield.</p>
    <p>Every subscription and purchase funds the next faction. Thank you for helping us build it.
    <a href="/about/">See how we make each release and meet the team</a>.</p>
    <p class="muted">Kyoushuneko Miniatures</p>
  </div>
</section>

<section class="section panel">
  <div class="wrap">
    <h2>Browse {rounded} miniatures</h2>
    <p class="faction-links"><b>Weird War and WW2:</b> {ww2_links}</p>
    <p class="faction-links"><b>Fantasy:</b> {fan_links}</p>
    <div class="btns">
      <a class="btn btn-red" href="/gallery/">Browse all {rounded} miniatures</a>
    </div>
  </div>
</section>
"""
    site_ld = {"@context": "https://schema.org", "@type": "WebSite", "name": "Kyoushuneko Miniatures",
               "url": SITE + "/", "publisher": ORG}
    return shell("/", "Kyoushuneko Miniatures | Weird War, WW2 & Fantasy STL Miniatures",
                 "3D-printable STL miniatures for wargaming: 28mm Weird War and WW2 armies compatible with Bolt Action "
                 "and Konflikt '47, plus 32mm Fantasy regiments. New releases every month.",
                 body, [ORG, site_ld])


MERCHANT_FAQ = [
    ("Which files does the licence cover?",
     "The monthly releases and welcome packs you access while your Merchant subscription is active, plus "
     "store files you buy with your 50% Merchant discount code. "
     "Cross-promotion files are excluded unless we say otherwise."),
    ("What happens if I cancel?",
     "The licence ends when the subscription ends, so you stop selling prints of our designs."),
    ("Can I sell on Etsy, eBay or my own shop?",
     "Yes. You can market Kyoushuneko prints on your own online store and on marketplaces, and use our "
     "official renders or your own photos of the prints in your listings."),
    ("Can I sell the STL files or cast copies?",
     "No. Digital resale of the files isn't allowed, and neither is mould casting or mass production. "
     "The licence covers physical 3D prints."),
    ("How do I credit you?",
     "Credit Kyoushuneko Miniatures with a link to www.kyoushuneko.com on your listings or shop page."),
    ("How do I get listed as a licensed merchant?",
     "Once you're on the Merchant tier, email us your shop name, location and link, and we'll add you to "
     "our licensed merchants page. Please also credit Kyoushuneko Miniatures with a link to www.kyoushuneko.com."),
    ("Is the Merchant tier on MyMiniFactory Tribes too?",
     "Yes. You can join the Merchant tier on Patreon or on MyMiniFactory Tribes."),
]


def merchants(counts):
    faq_html = "".join(f'<details><summary>{esc(q)}</summary><div class="answer"><p>{esc(a)}</p></div></details>'
                       for q, a in MERCHANT_FAQ)
    countries = len({place.split(", ")[-1] for shops in STOCKISTS.values() for _, _, place in shops})
    body = f"""
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / Merchants</div>
    <h1>A commercial print licence for Weird War and Fantasy miniatures</h1>
    <p class="lead">The Kyoushuneko Merchant tier is for print shops that sell physical resin or filament
    miniatures. Subscribe, print our monthly releases, and sell them in your store and on marketplaces.
    The licence covers physical prints only: the STL files themselves can never be sold or shared.</p>
    <div class="btns">
      <a class="btn btn-red" href="{PATREON_MERCHANT}" rel="noopener">Join the Merchant tier on Patreon</a>
      <a class="btn btn-green" href="{MMF}" rel="noopener">Join on MyMiniFactory Tribes</a>
    </div>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>What you get</h2>
    <div class="prose">
      <ul>
        <li><b>A commercial print licence</b> to sell physical 3D prints made from Kyoushuneko STL files.</li>
        <li><b>A listing as a licensed merchant</b> on our <a href="/where-to-buy/">licensed merchants page</a>, where buyers who search for Kyoushuneko prints find your shop.</li>
        <li><b>Every monthly release,</b> Weird War / sci-fi and Fantasy, plus the welcome packs.</li>
        <li><b>Files for resin printing:</b> Lychee files, unsupported STLs, and pre-supported STLs when available.</li>
        <li><b>Listing material:</b> use our official renders or photos of your prints in your shop listings.</li>
        <li><b>A 50% MyMiniFactory discount code</b> for our store. Files you buy with it are covered by your licence.</li>
        <li><b>Occasional merchant-focused packs,</b> chosen for print reliability and reuse.</li>
      </ul>
    </div>
  </div>
</section>

<section class="section panel">
  <div class="wrap">
    <h2>The licence in plain terms</h2>
    <div class="terms">
      <div class="yes">
        <h3>You can</h3>
        <ul>
          <li>Sell physical prints of files you accessed while subscribed</li>
          <li>Sell in your own online store and on marketplaces</li>
          <li>Use our official renders or your own photos in listings</li>
          <li>Print monthly releases and welcome-pack files</li>
        </ul>
      </div>
      <div class="no">
        <h3>You can't</h3>
        <ul>
          <li>Resell or share the STL files themselves</li>
          <li>Cast moulds or mass-produce copies</li>
          <li>Keep selling after your subscription ends</li>
          <li>Sell cross-promotion files, unless we say otherwise</li>
        </ul>
      </div>
    </div>
    <p class="muted" style="margin-top:22px;max-width:42em">Credit Kyoushuneko Miniatures with a link to <a href="https://www.kyoushuneko.com/">www.kyoushuneko.com</a>.
    We only revoke a licence for repeated or deliberate misuse.</p>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>How it works</h2>
    <ol class="steps">
      <li><h3>Subscribe</h3><p>Join the Merchant tier on Patreon or MyMiniFactory Tribes.</p></li>
      <li><h3>Download</h3><p>Get each month's release when it's posted, within the month.</p></li>
      <li><h3>Print and list</h3><p>Print the minis and list them with our renders or your photos.</p></li>
      <li><h3>Get listed</h3><p>Send us your shop link and we add you to our licensed merchants page.</p></li>
    </ol>
  </div>
</section>

<section class="section panel">
  <div class="wrap price-block">
    <div class="big-price">$50<small> / month on Patreon</small></div>
    <div>
      <p class="lead">Merchants in {countries} countries already sell Kyoushuneko prints, including
      Forge of Generals in Poland, Frumious Fantastical Foundry in the USA and Hot Goblin in Japan.</p>
      <div class="btns">
        <a class="btn btn-red" href="{PATREON_MERCHANT}" rel="noopener">Join the Merchant tier</a>
        <a class="btn" href="/where-to-buy/">See our licensed merchants</a>
      </div>
    </div>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>What sells</h2>
    <div class="faction-cols">
      <div><h3>Weird War and WW2</h3>{faction_list(WW2_FACTIONS, counts)}</div>
      <div><h3>Fantasy</h3>{faction_list(FANTASY_FACTIONS, counts)}</div>
    </div>
  </div>
</section>

<section class="section rule-top">
  <div class="wrap faq">
    <h2>Merchant questions</h2>
    {faq_html}
    <p style="margin-top:24px">Something else? Email <a href="mailto:{EMAIL}">{EMAIL}</a>.</p>
  </div>
</section>
"""
    faq_ld = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
        for q, a in MERCHANT_FAQ]}
    return shell("/merchants/", "Commercial Print Licence for 3D Print Shops | Kyoushuneko Merchant Tier",
                 "Sell physical 3D prints of Kyoushuneko Weird War, WW2 and Fantasy miniatures. The Merchant tier "
                 "includes a commercial print licence, every monthly release and listing renders.",
                 body, faq_ld, image=FALLBACK_HERO[1][0])


def join():
    rows = [
        ("Sci-Fi Tier", "$9", "$10", "The monthly Sci-Fi and Weird War release, plus the Sci-Fi welcome pack (20+ STL files).", False),
        ("Fantasy Tier", "$10", "$10", "The monthly Fantasy release, plus the Fantasy welcome pack (40+ STL files).", False),
        ("Dual Tier", "$15", "$15", "Both monthly releases, Fantasy and Sci-Fi, plus both welcome packs (60+ STL files).", False),
        ("Merchant Tier", "$50", "$50", "Every monthly release plus a commercial licence to sell physical prints. "
                                  '<a href="/merchants/">Read the licence</a>.', True),
    ]
    trs = "".join(f'<tr{" class=\"highlight\"" if hl else ""}><th scope="row">{n}</th>'
                  f'<td class="price">{p}<small> / month</small></td>'
                  f'<td class="price">{t}<small> / month</small></td><td>{d}</td></tr>'
                  for n, p, t, d, hl in rows)
    body = f"""
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / Join</div>
    <h1>New units for your army, every month</h1>
    <p class="lead">Subscribe on Patreon or MyMiniFactory Tribes. Each month's release is
    posted within the month.</p>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>Tiers and prices</h2>
    <p>The same tiers are on both platforms. Prices are per month.</p>
    <table class="tiers">
      <thead><tr><th scope="col">Tier</th><th scope="col">Patreon</th><th scope="col">MyMiniFactory Tribes</th><th scope="col">What you get</th></tr></thead>
      <tbody>{trs}</tbody>
    </table>
    <div class="btns">
      <a class="btn btn-red" href="{PATREON_JOIN}" rel="noopener">Join on Patreon</a>
      <a class="btn btn-green" href="{MMF}" rel="noopener">Join on MyMiniFactory Tribes</a>
    </div>
  </div>
</section>

<section class="section panel">
  <div class="wrap prose">
    <h2>Every tier includes</h2>
    <ul>
      <li>Lychee files, unsupported STLs, and pre-supported STLs</li>
      <li>A 30% discount code for our MyMiniFactory store (50% on the Merchant tier)</li>
      <li>The members' channel on our Discord and our members' Facebook group</li>
    </ul>
  </div>
</section>

<section class="section">
  <div class="wrap prose">
    <h2>Patreon or Tribes?</h2>
    <p>Both get you the same monthly releases. The difference is billing: Patreon charges you on the day
    you join and then on that date each month, while MyMiniFactory Tribes bills everyone on the 1st.
    If you're joining near the end of a month, Patreon avoids a second charge a few days later.</p>
    <p>Prefer to buy single models? Everything is also sold individually in our
    <a href="{MMF_STORE}" rel="noopener">MyMiniFactory store</a>.</p>
    <p>Already a member? <a href="/welcome/">Start here</a> to get your welcome pack and first files.</p>
  </div>
</section>
"""
    return shell("/join/", "Join Kyoushuneko on Patreon or MMF Tribes | Monthly STL Miniatures",
                 "Kyoushuneko Patreon and MyMiniFactory Tribes tiers from $9 a month: monthly Weird War, "
                 "sci-fi and Fantasy STL releases, welcome packs and store discounts.", body)


REGION_VIEWS = {  # map bounds per region: [[west, south], [east, north]]
    "World": [[-165, -50], [178, 72]],
    "Europe": [[-11, 35], [30, 59]],
    "North America": [[-126, 25], [-66, 50]],
    "Oceania": [[112, -44], [179, -10]],
    "Australia": [[112, -44], [155, -10]],
    "Asia": [[95, 15], [148, 46]],
    "South America": [[-82, -55], [-34, 13]],
    "Other": [[-165, -50], [178, 72]],
}


def _store_initials(name):
    words = re.findall(r"[A-Za-z0-9]+", str(name or ""))
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    return (words[0][:2] if words else "").upper()


def where_to_buy():
    regions_used = list(STOCKISTS)
    buttons = "".join(
        f'<button type="button" class="region-btn" data-region="{esc(r)}"{" aria-pressed=\"true\"" if r == "World" else " aria-pressed=\"false\""}>'
        f'{"All regions" if r == "World" else esc(r)}</button>'
        for r in ["World"] + regions_used)
    # Keep static HTML light (no ~175 KB of inline base64 logos); live JS swaps in merchant logos on load.
    items = "".join(
        f'<li data-i="{i}" data-region="{esc(r["region"])}"{" data-official=\"1\"" if r.get("official") else ""}>'
        + ('<span class="seller-logo"><img src="/icons/icon-180.png" alt="" width="40" height="40" loading="lazy" decoding="async"></span>'
           if r.get("official")
           else f'<span class="seller-logo seller-logo-fallback" aria-hidden="true">{esc(_store_initials(r["name"]))}</span>')
        + '<div class="seller-meta">'
        + (f'<a href="{esc(r["url"])}" rel="noopener">{esc(r["name"])}</a>' if r["url"] else f'<strong>{esc(r["name"])}</strong>')
        + f'<span>{esc(r["place"])}</span></div></li>'
        for i, r in enumerate(SELLERS))
    pins = [{"i": i, "name": r["name"], "place": r["place"], "lat": float(r["lat"]), "lng": float(r["lng"])}
            for i, r in enumerate(SELLERS) if r["lat"] and r["lng"]]
    official_rows = [
        {"store": r["name"], "logo": "/icons/icon-180.png", "url": r["url"], "location": r["place"],
         "country": r["country"], "region": r["region"], "lat": float(r["lat"]) if r["lat"] else None,
         "lng": float(r["lng"]) if r["lng"] else None, "official": True}
        for r in SELLERS if r.get("official")
    ]
    countries = len({r["country"] for r in SELLERS if r.get("country")})
    body = f"""
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / Physical prints</div>
    <h1>Licensed Kyoushuneko merchants</h1>
    <p class="lead">No 3D printer? These licensed merchants in <span id="merchant-country-count">{countries}</span> countries hold our
    commercial licence and sell physical prints of our designs. Contact each shop directly for prices,
    materials and shipping.</p>
    <p class="muted" style="max-width:42em;margin-top:12px">Kyoushuneko Miniatures makes digital STL files only. Each merchant
    is an independent business that handles its own orders, payments, print quality and shipping, so please
    contact the merchant about any purchase.</p>
  </div>
</section>
<section class="section-tight">
  <div class="wrap seller-finder">
    <div class="region-btns" id="region-btns" role="group" aria-label="Show merchants in">{buttons}</div>
    <div class="finder-grid">
      <div class="map-box" id="map" role="img" aria-label="World map of licensed Kyoushuneko merchants"></div>
      <ul class="stockists finder-list" id="seller-list">{items}</ul>
    </div>
    <p class="notice">Kyoushuneko Merchant but not on the list? Email <a href="mailto:{EMAIL}">{EMAIL}</a>
    with your shop name, location and link, and we'll add you once we've confirmed your Merchant subscription.</p>
  </div>
</section>
<section class="section panel" id="digital">
  <div class="wrap prose">
    <h2>Buy the STL files</h2>
    <p>If you do have a printer, single models and bundles are sold in our digital stores:</p>
    <ul>
      <li><a href="{MMF_STORE}" rel="noopener">MyMiniFactory store</a></li>
      <li><a href="{CULTS}" rel="noopener">Cults3D</a></li>
    </ul>
    <p>Or <a href="/join/">subscribe</a> for every monthly release.</p>
  </div>
</section>
<section class="section">
  <div class="wrap prose">
    <h2>Run a print shop?</h2>
    <p>Become a licensed merchant with the <a href="/merchants/">Merchant tier</a>: a commercial licence to sell
    prints of our miniatures, and a pin on this map.</p>
    <div class="btns"><a class="btn btn-red" href="/merchants/">Become a licensed merchant</a></div>
  </div>
</section>
<script src="https://cdn.jsdelivr.net/npm/d3@7.8.5/dist/d3.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/topojson-client@3.1.0/dist/topojson-client.min.js"></script>
<script>
{{
let PINS = {json.dumps(pins)};
const VIEWS = {json.dumps(REGION_VIEWS)};
const OFFICIAL_STORES = {json.dumps(official_rows)};
const MERCHANTS_API = {json.dumps(MERCHANTS_API)};
const REGION_ORDER = ['Europe', 'North America', 'Oceania', 'Australia', 'Asia', 'South America', 'Other'];
const box = document.getElementById('map'), list = document.getElementById('seller-list');
const regionBar = document.getElementById('region-btns'), countryCountEl = document.getElementById('merchant-country-count');
let land = null, region = 'World', active = null;
function select(i) {{
  active = i;
  list.querySelectorAll('li').forEach(li => li.classList.toggle('on', +li.dataset.i === i));
  draw();
  const li = list.querySelector('li[data-i="' + i + '"]');
  if (li) li.scrollIntoView({{block: 'nearest'}});
}}
function deoverlap(pins, minDist) {{
  const out = pins.map(p => ({{...p}}));
  for (let i = 0; i < out.length; i++) {{
    let hits = 0;
    for (let j = 0; j < i; j++) {{
      const dx = out[i].x - out[j].x, dy = out[i].y - out[j].y;
      if (Math.hypot(dx, dy) < minDist) hits++;
    }}
    if (hits > 0) {{
      const ang = (hits * 2.39996);
      out[i].x += Math.cos(ang) * minDist;
      out[i].y += Math.sin(ang) * minDist;
    }}
  }}
  return out;
}}
function draw() {{
  if (!land || !window.d3) return;
  const W = box.clientWidth, H = box.clientHeight, v = VIEWS[region] || VIEWS.World;
  const proj = d3.geoNaturalEarth1().fitExtent([[16, 16], [W - 16, H - 16]],
    {{type: 'MultiPoint', coordinates: [v[0], v[1], [v[0][0], v[1][1]], [v[1][0], v[0][1]]]}});
  const path = d3.geoPath(proj);
  const r = region === 'World' ? 6 : 8;
  const rawPins = PINS.map(p => {{ const xy = proj([p.lng, p.lat]); return xy ? {{...p, x: xy[0], y: xy[1]}} : null; }})
    .filter(p => p && p.x > -20 && p.x < W + 20 && p.y > -20 && p.y < H + 20);
  const pins = deoverlap(rawPins, r * 1.9);
  box.innerHTML = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '">' +
    '<path class="land" d="' + path(land) + '"/>' +
    pins.map(p => '<circle class="pin' + (p.i === active ? ' on' : '') + '" tabindex="0" data-i="' + p.i +
      '" cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="' + r + '"><title></title></circle>').join('') +
    '<text class="pin-label" id="pin-label"></text></svg>';
  const sel = pins.find(p => p.i === active), lab = box.querySelector('#pin-label');
  if (sel) {{ lab.textContent = sel.name; const right = sel.x < W - 180;
    lab.setAttribute('x', right ? sel.x + 12 : sel.x - 12); lab.setAttribute('y', sel.y + 5);
    lab.setAttribute('text-anchor', right ? 'start' : 'end'); }}
  box.querySelectorAll('.pin').forEach(c => {{
    const p = PINS.find(q => q.i === +c.dataset.i);
    if (!p) return;
    c.querySelector('title').textContent = p.name + (p.place ? ' (' + p.place + ')' : '');
    c.addEventListener('click', () => select(p.i));
    c.addEventListener('keydown', e => {{ if (e.key === 'Enter' || e.key === ' ') {{ e.preventDefault(); select(p.i); }} }});
  }});
}}
function setRegion(nextRegion) {{
  region = nextRegion;
  regionBar.querySelectorAll('.region-btn').forEach(x => x.setAttribute('aria-pressed', String(x.dataset.region === region)));
  list.querySelectorAll('li').forEach(li => li.hidden = region !== 'World' && li.dataset.region !== region);
  draw();
}}
regionBar.addEventListener('click', e => {{
  const b = e.target.closest('.region-btn');
  if (b) setRegion(b.dataset.region);
}});
list.addEventListener('mouseover', e => {{ const li = e.target.closest('li'); if (li) box.querySelectorAll('.pin').forEach(c => c.classList.toggle('hot', c.dataset.i === li.dataset.i)); }});
list.addEventListener('mouseleave', () => box.querySelectorAll('.pin').forEach(c => c.classList.remove('hot')));
function merchantHref(m) {{
  for (const k of ['url', 'otherUrls', 'fb', 'ig', 'tiktok']) {{
    const v = String(m[k] || '').trim();
    if (/^https?:\\/\\//i.test(v)) return v;
  }}
  const em = String(m.customerEmail || '').trim();
  return em && em.includes('@') ? 'mailto:' + em : '';
}}
function safeLogo(v) {{
  const s = String(v || '').trim();
  if (/^data:image\\/(webp|jpeg|jpg|png);base64,[A-Za-z0-9+/=]+$/i.test(s)) return s;
  if (/^(https?:\\/\\/|\\/icons\\/)/i.test(s)) return s;
  return '';
}}
function storeInitials(name) {{
  const w = String(name || '').match(/[A-Za-z0-9]+/g) || [];
  return (w.length >= 2 ? w[0][0] + w[1][0] : (w[0] || '').slice(0, 2)).toUpperCase();
}}
function makeLogoFallback(name) {{
  const el = document.createElement('span');
  el.className = 'seller-logo seller-logo-fallback';
  el.setAttribute('aria-hidden', 'true');
  el.textContent = storeInitials(name);
  return el;
}}
function applyLiveMerchants(merchants) {{
  const seen = new Set();
  const rows = [];
  for (const m of merchants) {{
    const name = String(m.store || '').trim();
    if (!name) continue;
    seen.add(name.toLowerCase().replace(/[^a-z0-9]/g, ''));
    rows.push({{
      name,
      logo: safeLogo(m.logo),
      href: merchantHref(m),
      place: String(m.location || [m.city, m.state, m.country].filter(Boolean).join(', ')).trim(),
      country: String(m.country || '').trim(),
      region: String(m.region || 'Other').trim() || 'Other',
      lat: typeof m.lat === 'number' && isFinite(m.lat) ? m.lat : null,
      lng: typeof m.lng === 'number' && isFinite(m.lng) ? m.lng : null,
    }});
  }}
  for (const off of OFFICIAL_STORES) {{
    const key = String(off.store || '').toLowerCase().replace(/[^a-z0-9]/g, '');
    if (!seen.has(key)) {{
      rows.push({{
        name: off.store,
        logo: safeLogo(off.logo),
        href: off.url || '',
        place: off.location || '',
        country: off.country || '',
        region: off.region || 'Europe',
        lat: typeof off.lat === 'number' ? off.lat : null,
        lng: typeof off.lng === 'number' ? off.lng : null,
      }});
    }}
  }}
  rows.sort((a, b) => {{
    const ra = REGION_ORDER.indexOf(a.region), rb = REGION_ORDER.indexOf(b.region);
    return (ra < 0 ? 9 : ra) - (rb < 0 ? 9 : rb) || a.name.localeCompare(b.name);
  }});
  const regionsUsed = [...new Set(rows.map(r => r.region))];
  if (region !== 'World' && !regionsUsed.includes(region)) region = 'World';
  regionBar.innerHTML = '';
  for (const r of ['World', ...regionsUsed]) {{
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'region-btn';
    btn.dataset.region = r;
    btn.setAttribute('aria-pressed', String(r === region));
    btn.textContent = r === 'World' ? 'All regions' : r;
    regionBar.appendChild(btn);
  }}
  list.innerHTML = '';
  const nextPins = [];
  rows.forEach((r, i) => {{
    const li = document.createElement('li');
    li.dataset.i = String(i);
    li.dataset.region = r.region;
    if (region !== 'World' && r.region !== region) li.hidden = true;
    if (r.logo) {{
      const wrap = document.createElement('span');
      wrap.className = 'seller-logo';
      const img = document.createElement('img');
      img.src = r.logo;
      img.alt = '';
      img.width = 40;
      img.height = 40;
      img.loading = 'lazy';
      img.decoding = 'async';
      img.addEventListener('error', () => wrap.replaceWith(makeLogoFallback(r.name)));
      wrap.appendChild(img);
      li.appendChild(wrap);
    }} else {{
      li.appendChild(makeLogoFallback(r.name));
    }}
    const meta = document.createElement('div');
    meta.className = 'seller-meta';
    if (r.href) {{
      const a = document.createElement('a');
      a.href = r.href;
      a.rel = 'noopener';
      a.textContent = r.name;
      meta.appendChild(a);
    }} else {{
      const strong = document.createElement('strong');
      strong.textContent = r.name;
      meta.appendChild(strong);
    }}
    const sp = document.createElement('span');
    sp.textContent = r.place;
    meta.appendChild(sp);
    li.appendChild(meta);
    list.appendChild(li);
    if (r.lat !== null && r.lng !== null) {{
      nextPins.push({{i, name: r.name, place: r.place, lat: r.lat, lng: r.lng}});
    }}
  }});
  PINS = nextPins;
  active = null;
  const distinctCountries = new Set(rows.map(r => r.country).filter(Boolean)).size;
  if (countryCountEl && distinctCountries > 0) countryCountEl.textContent = String(distinctCountries);
  draw();
}}
fetch('{ASSET_ROOT}assets/world-110m.json').then(r => r.json()).then(w => {{
  land = topojson.feature(w, w.objects.land); draw();
  new ResizeObserver(draw).observe(box);
}}).catch(() => box.hidden = true);
fetch(MERCHANTS_API).then(r => r.ok ? r.json() : null).then(d => {{
  if (d && d.ok && Array.isArray(d.merchants) && d.merchants.length) applyLiveMerchants(d.merchants);
}}).catch(() => {{}});
}}
</script>
"""
    return shell("/where-to-buy/", "Licensed Kyoushuneko Merchants | Buy Printed Miniatures",
                 "Find a licensed merchant selling printed Kyoushuneko Weird War, WW2 and Fantasy miniatures on our world "
                 "map: licensed merchants in Europe, North America, Australia and Japan.", body)


def welcome():
    body = f"""
<link rel="stylesheet" href="/assets/welcome.css?v=2">
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / Welcome</div>
    <h1>Welcome aboard</h1>
    <p class="lead">Thanks for joining. Here's how to get your welcome pack, your monthly files and your
    store discount, whether you joined on Patreon or MyMiniFactory Tribes.</p>
    <nav class="dash" aria-label="Member quick links">
      <a href="https://www.myminifactory.com/old-library?v=shared&amp;s=all/kyoushuneko" rel="noopener"><b>Your STL library</b><span>Every file shared with you, on MyMiniFactory</span></a>
      <a href="/gallery/"><b>Previous releases</b><span>Browse every army and model we've released</span></a>
      <a href="/factions/free-stl/"><b>Free STL files</b><span>Free models to test your printer settings</span></a>
      <a href="/where-to-buy/"><b>Physical print stores</b><span>Licensed merchants who sell printed minis</span></a>
    </nav>
  </div>
</section>

<section class="section-tight">
  <div class="wrap">
    <h2>Your first steps</h2>
    <div class="choices">
      <div class="choice choice-patreon" id="patreon">
        <h3>Joined on Patreon</h3>
        <ol class="choice-steps">
          <li>Read your Patreon welcome note. It has your discount code for our MyMiniFactory store.</li>
          <li>Create a free <a href="https://www.myminifactory.com/" rel="noopener">MyMiniFactory</a> account
          if you don't have one, <b>using the same email as your Patreon account</b>. That's where your files are delivered.</li>
          <li>Check the email on your Patreon account for a redeem link to your welcome pack. Open it while
          signed in to MyMiniFactory.</li>
          <li>When each month's release is posted, a new redeem link arrives by email.</li>
        </ol>
        <div class="btns"><a class="btn btn-red" href="{PATREON}" rel="noopener">Open our Patreon</a></div>
      </div>
      <div class="choice choice-tribes" id="tribes">
        <h3>Joined on MyMiniFactory Tribes</h3>
        <ol class="choice-steps">
          <li>Your welcome pack is already in your MyMiniFactory Library, under <b>Objects shared with me</b>.</li>
          <li>Open the pinned <b>Start here</b> post on our Tribe page. It has your discount code for our
          MyMiniFactory store.</li>
          <li>When each month's release is posted, it's shared to your MyMiniFactory Library
          automatically.</li>
        </ol>
        <div class="btns"><a class="btn btn-green" href="{MMF}" rel="noopener">Open our Tribe</a></div>
      </div>
    </div>
  </div>
</section>

<section class="section panel" id="download">
  <div class="wrap prose">
    <h2>Find and download your files</h2>
    <ol>
      <li>Sign in to <a href="https://www.myminifactory.com/" rel="noopener">MyMiniFactory</a>.</li>
      <li>Open the menu and go to <b>Library</b>.</li>
      <li>Choose <b>Objects shared with me</b>, then the <b>Kyoushuneko Miniatures</b> tab.</li>
      <li>Open a model and download it. Each one comes with a Lychee file, pre-supported STLs and
      unsupported STLs.</li>
    </ol>
    <p class="notice"><b>Patreon members: use the same email on Patreon and MyMiniFactory.</b> We send your
    redeem links to the email on your Patreon account. If your MyMiniFactory account uses a different email,
    your files won't show up in your Library. Change one of them so they match, or <a href="{DISCORD}" rel="noopener">message us on Discord</a> and we'll sort it out.
    MyMiniFactory Tribes members don't need to do anything: your files appear in your Library automatically.</p>
    <p class="notice">Patreon member with no redeem link? Check your spam and promotions folders first. Still nothing
    after a day? <a href="{DISCORD}" rel="noopener">Message us on Discord</a> with the name and email on your membership.
    That's where we reply fastest. You can also email <a href="mailto:{EMAIL}">{EMAIL}</a>.</p>
  </div>
</section>

<section class="section" id="discord">
  <div class="wrap prose">
    <h2>Join the members' channel on Discord</h2>
    <ol>
      <li>Join our <a href="{DISCORD}" rel="noopener">Discord server</a>.</li>
      <li>Message a moderator with proof of your Patreon or Tribes membership, such as a screenshot of your
      membership page.</li>
      <li>We'll give you the members' role, which opens the members' channel.</li>
    </ol>
    <div class="btns"><a class="btn" href="{DISCORD}" rel="noopener">Join the Discord</a></div>
  </div>
</section>

<section class="section panel">
  <div class="wrap prose">
    <h2>Good to know</h2>
    <ul>
      <li><b>Store discount:</b> use your code in our <a href="{MMF_STORE}" rel="noopener">MyMiniFactory
      store</a> for 30% off single models (50% on the Merchant tier, and merchants can print and sell those files too).</li>
      <li><b>Billing:</b> Patreon charges on the day you joined each month; Tribes bills on the 1st.
      <a href="/faq/#billing">How billing works</a>.</li>
      <li><b>Merchant tier:</b> read <a href="/merchants/">the commercial licence</a>, then email us your
      shop link to be listed under <a href="/where-to-buy/">Physical prints</a>.</li>
      <li><b>Stuck?</b> Ask on <a href="{DISCORD}" rel="noopener">Discord</a> or email
      <a href="mailto:{EMAIL}">{EMAIL}</a>.</li>
    </ul>
  </div>
</section>
"""
    return shell("/welcome/", "Welcome, New Members | Kyoushuneko Miniatures",
                 "New Kyoushuneko Patreon or MyMiniFactory Tribes member? How to get your welcome pack, download "
                 "monthly STL releases, use your store discount and join the members' Discord.", body)


FAQ = [
    ("about", "What is Kyoushuneko Miniatures?",
     "<p>We're a studio that designs 3D-printable tabletop miniatures: Weird War and WW2 armies at 28mm, "
     "and Fantasy armies at 32mm. Our armies are generic, so they fit alongside the collections and games "
     "you already play. See everything we've released in the <a href=\"/gallery/\">gallery</a>.</p>"),
    ("stl", "What is an STL file?",
     "<p>STL is the most common file format for 3D printing. You open it in a slicer such as Lychee or "
     "Chitubox, which prepares it for your printer.</p>"),
    ("prints", "I don't have a 3D printer. Can I buy physical prints?",
     '<p>Yes. Our <a href="/where-to-buy/">licensed merchants</a> sell physical prints worldwide.</p>'),
    ("get-files", "How do I get the STL files?",
     f'<p>Subscribe on <a href="{PATREON_JOIN}" rel="noopener">Patreon</a> or '
     f'<a href="{MMF}" rel="noopener">MyMiniFactory Tribes</a> from $9 a month, or buy single models in our '
     f'<a href="/where-to-buy/#digital">digital stores</a>. See <a href="/join/">the tiers</a>.</p>'),
    ("previous", "Can I see your previous releases?",
     '<p>Yes. Browse every army and model we\'ve released in the <a href="/gallery/">gallery</a>.</p>'),
    ("download", "How do I download the monthly files?",
     "<ol><li>Create a free account at <a href=\"https://www.myminifactory.com/\" rel=\"noopener\">MyMiniFactory</a>.</li>"
     "<li>Open the menu and go to <b>Library</b>.</li>"
     "<li>Choose <b>Objects shared with me</b>, then the <b>Kyoushuneko Miniatures</b> tab.</li>"
     "<li>Open the object you want and download it.</li></ol>"
     "<p>Patreon members get a MyMiniFactory redeem link by email when each release is posted. Check the email address on your Patreon account, and make sure your MyMiniFactory account uses the same email, or the files won't show up.</p>"
     "<p>New member? See <a href=\"/welcome/\">the welcome guide</a>.</p>"),
    ("rar", "I only got a .rar file. Where are the STLs?",
     "<p>Your STL files are inside the .rar file. We compress them to keep the download smaller. This doesn't change the size or detail of your miniatures. On Windows, open the .rar file with <a href=\"https://www.win-rar.com/start.html\" rel=\"noopener\">WinRAR</a>, choose <b>Extract To</b>, and select a folder. Then open the .stl files from that folder in your slicer.</p>"),
    ("schedule", "When are new miniatures released?",
     "<p>Each month's release is posted within the month. Watch your email for the download links.</p>"),
    ("billing", "When will I be charged, and which month's files do I get?",
     "<p><b>Patreon</b> charges you on the day you join, then on that date every month.</p>"
     "<p><b>MyMiniFactory Tribes</b> bills everyone on the 1st of the month. If you join on Tribes near the end "
     "of a month, you'll be charged again on the 1st. If that happens, email us and we'll make sure you get "
     "both months' releases.</p>"
     f"<p>Missing a release you expected? Email <a href=\"mailto:{EMAIL}\">{EMAIL}</a> with your billing history "
     "and we'll sort it out.</p>"),
    ("sell", "Can I sell prints of your miniatures?",
     '<p>Yes, with the <a href="/merchants/">Merchant tier</a>. It includes a commercial licence to sell '
     "physical prints while you're subscribed.</p>"),
    ("commission", "Do you take commissions?",
     '<p>Yes. See <a href="/commissions/">commissions</a>.</p>'),
]


def faq():
    items = "".join(f'<details id="{i}"><summary>{esc(q)}</summary><div class="answer">{a}</div></details>'
                    for i, q, a in FAQ)
    body = f"""
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / FAQ</div>
    <h1>Questions and answers</h1>
  </div>
</section>
<section class="section-tight">
  <div class="wrap faq">{items}
    <p style="margin-top:28px">Still stuck? Ask on <a href="{DISCORD}" rel="noopener">Discord</a> or email
    <a href="mailto:{EMAIL}">{EMAIL}</a>.</p>
  </div>
</section>
<script>if(location.hash){{var d=document.querySelector(location.hash);if(d&&d.tagName==='DETAILS')d.open=true;}}</script>
"""
    faq_ld = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q,
         "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"<[^>]+>", "", a)}}
        for _, q, a in FAQ]}
    return shell("/faq/", "FAQ | Kyoushuneko Miniatures",
                 "How to get and download Kyoushuneko STL files, when releases go out, how Patreon and "
                 "MyMiniFactory Tribes billing works, and where to buy prints.", body, faq_ld)


def commissions():
    body = f"""
<link rel="stylesheet" href="/assets/commission.css?v=5">
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / Commissions</div>
    <h1>Commission a custom miniature</h1>
    <p class="lead">Need a character, unit or centrepiece that doesn't exist yet? We'll sculpt it and
    deliver it ready to print, in the same formats as our monthly releases.</p>
  </div>
</section>
<section class="section">
  <div class="wrap">
    <div class="rate">
      <span class="rate-label">BASE RATE</span>
      <div class="rate-price">$400<small>USD</small></div>
      <p>One character, one pose, ready to print. <b>Each extra pose is +$50</b>, so a
      5-pose squad is $600. Vehicles, walkers and large creatures are quoted once we've seen your brief.</p>
    </div>
    <div class="deliver">
      <div><h3>What you get</h3>
        <ul><li><b>STL</b>, unsupported</li><li><b>Pre-supported STL</b>, ready for resin</li><li><b>Lychee file</b> with our supports</li></ul></div>
      <div><h3>Built to customise</h3>
        <p>Every sculpt is multi-shelled in the file: heads, arms and weapons are separate shells you can
        rearrange, swap or kitbash in free tools like Meshmixer or Blender before you print. Want physically separate parts that print and
        assemble on their own? We can do that too. Just ask in your brief.</p></div>
    </div>
    <div class="notice timing">
      <b>Commissions take time.</b> We sculpt them alongside our monthly Patreon and MyMiniFactory releases,
      so please don't expect a quick turnaround. We'll give you a realistic timeline with your quote. If you
      have a hard deadline, tell us up front so we can say honestly whether we can meet it.
    </div>
    <h2 class="terms-title">How commissions work</h2>
    <ol class="steps terms-steps">
      <li><h3>Brief and quote</h3><p>Send your brief. We reply with a price and a realistic timeline.</p></li>
      <li><h3>50% deposit</h3><p>Half the price up front to book your slot and start sculpting.</p></li>
      <li><h3>Sculpt and revisions</h3><p>Small adjustments are included. A major overhaul or a change of
      concept after we've started is charged extra.</p></li>
      <li><h3>Final 50%, then files</h3><p>Pay the balance and we deliver your STL, pre-supported STL and
      Lychee files.</p></li>
    </ol>
    <div class="notice own">
      <b>You own your design,</b> including commercial use: you can sell prints of it at no extra cost.
      We may reuse parts and assets from it, such as heads, weapons and gear, in our own official releases.
      Your full design stays yours.
    </div>
  </div>
</section>
<section class="section rule-top">
  <div class="wrap brief-grid">
    <div class="brief-side prose">
      <h2>Build your brief</h2>
      <p>Fill in the form and press <b>Review your brief</b>. You'll get a written brief you can email to us
      in one click, or copy and send however you like. Nothing is sent until you send it.</p>
      <p>The more we know up front, the faster we can quote:</p>
      <ul>
        <li>Who or what it is, and how it should feel</li>
        <li>The pose, gear and details that matter most</li>
        <li>Reference images or a mood board</li>
        <li>Where it'll be used: your table, an event, or a product you'll sell</li>
      </ul>
      <p class="muted">Price and timing are confirmed with you by email before work starts.</p>
    </div>
    <div class="brief">
      <h2>Your commission brief</h2>
      <p class="hint">Fields marked required need filling in. Everything else helps.</p>
      <form id="brief-form" data-email="{EMAIL}" novalidate>
        <div class="fields">
          <div class="field"><label for="f-name">Your name<span class="req">(required)</span></label>
            <input id="f-name" name="name" autocomplete="name"><span class="err">Add your name.</span></div>
          <div class="field"><label for="f-project">Project name<span class="req">(required)</span></label>
            <input id="f-project" name="project" placeholder="e.g. Finnish ski-trooper captain"><span class="err">Give the project a name.</span></div>
          <div class="field"><label for="f-kind">What should we sculpt?</label>
            <select id="f-kind" name="kind">
              <option>Character / hero</option><option>Squad (several poses of one unit)</option>
              <option>Walker or vehicle</option><option>Monster or creature</option><option>Other</option>
            </select></div>
          <div class="field"><label for="f-range">Range or setting</label>
            <select id="f-range" name="range">
              <option>Weird War / WW2</option><option>Fantasy</option><option>Other</option>
            </select></div>
          <div class="field"><label for="f-scale">Scale</label>
            <select id="f-scale" name="scale">
              <option>28mm (our Weird War scale)</option><option>32mm (our Fantasy scale)</option><option>Other: I'll say in the description</option>
            </select></div>
          <div class="field"><label for="f-poses">Number of poses</label>
            <input id="f-poses" name="poses" type="number" min="1" value="1" inputmode="numeric">
            <small>$400 for the first pose, +$50 for each extra pose.</small></div>
          <div class="field full"><label for="f-parts">Physically separate parts?</label>
            <select id="f-parts" name="parts">
              <option>No, multi-shelled file is fine</option>
              <option>Yes, I'd like parts that print separately and assemble</option>
            </select>
            <small>Every sculpt is multi-shelled in the file, ready to customise in Meshmixer or Blender. Physically separate parts are optional.</small></div>
          <div class="field full"><label for="f-use">Intended use</label>
            <select id="f-use" name="use">
              <option>My own table or collection</option><option>An event, gift or club</option>
              <option>Selling prints or a product (included: you own the design)</option><option>Other</option>
            </select></div>
          <div class="field full"><label for="f-vision">Describe it<span class="req">(required)</span></label>
            <textarea id="f-vision" name="vision" placeholder="Who or what it is, pose, weapons and gear, mood, base size, and anything that must be included"></textarea>
            <span class="err">Tell us what you'd like sculpted.</span></div>
          <div class="field full"><label for="f-refs">Reference links</label>
            <textarea class="short" id="f-refs" name="refs" placeholder="Links to reference images, artwork or a mood board"></textarea>
            <small>Have image files instead? You can attach them to the email in the next step.</small></div>
          <div class="field"><label for="f-budget">Budget (USD)</label>
            <input id="f-budget" name="budget" placeholder="e.g. $400–600, or open"></div>
          <div class="field"><label for="f-deadline">Deadline</label>
            <input id="f-deadline" name="deadline" placeholder="Target date, or flexible">
            <small>Commissions run alongside our monthly releases, so allow extra time.</small></div>
        </div>
        <div class="btns"><button class="btn btn-red" type="submit">Review your brief</button></div>
      </form>
      <div class="review" id="brief-review" hidden>
        <h3>Your brief is ready</h3>
        <p class="muted">Check it over, then send it to us. <b>Have reference images?</b> Attach them to the email
        before you press Send.</p>
        <pre id="brief-text"></pre>
        <div class="btns">
          <a class="btn btn-red" id="brief-email" href="mailto:{EMAIL}">Email this brief to us</a>
          <button class="btn" type="button" id="brief-copy">Copy brief</button>
        </div>
        <p class="status" id="brief-status" aria-live="polite"></p>
        <p class="small muted">Email not opening? Copy the brief and send it to <a href="mailto:{EMAIL}">{EMAIL}</a>.</p>
      </div>
    </div>
  </div>
</section>
<script src="/assets/commission.js?v=5" defer></script>
"""
    return shell("/commissions/", "Custom Miniature Commissions from $400 | Kyoushuneko Miniatures",
                 "Commission a custom tabletop miniature from Kyoushuneko. Character sculpts start at $400 USD "
                 "for one pose, +$50 per extra pose. You get STL, pre-supported STL and Lychee files, multi-shelled "
                 "for kitbashing. Build your brief online.", body)


# ── As seen on: community videos, posts and painted armies ─────────────────────
# Add a video: (YouTube id, title, channel or "", "video" or "short").
SEEN_VIDEOS = [
    ("kRP1f57AF7A", "The Samurai Army Of Your Dreams? Kyoushuneko on #OTTWeekender", "OnTableTop", "video"),
    ("vSIk2oVO1PQ", "Adventures in 3D Printing: Kyoushuneko Miniatures WW2 Japanese", "All Miniatures Great and Small", "video"),
    ("F1E1jldJ_pk", "Painting FDM Printed Zombies for Konflikt 47", "", "video"),
    ("fRQfPPUoo14", "Kyoushuneko Samurai figures!", "Obscurities in Miniature", "video"),
    ("KOdBkRWVn0s", "Kyoushuneko Minis: Let's start a Cathay army!", "", "video"),
    ("qhnjU4x4qcE", "Miniature Camel Fest: 32/28mm 3D printed miniatures by Kyoushuneko", "Great Southern Ancient Miniature Man", "video"),
    ("u2IbxS1K0ps", "Sky Dwarves, Admiral", "", "video"),
    ("BSS1xCJmRJg", "3D Printed Bear Rider, Kyoushuneko Miniatures", "Zymetheuy", "video"),
    ("nGR3K2vjNh8", "Kyoushuneko breaks WEIRD!!! (Weird WWII minis livestream)", "Weird WWII", "video"),
    ("u0CsQWq2XQ0", "28mm WW2 Kettenkrad by Kyoushuneko", "The Old Wargamer", "video"),
    ("zs0MLgH9HDY", "Kyoushuneko Miniatures: Ninja, Tengu, and Oni (oh my)!", "Obscurities in Miniature", "video"),
    ("MVu0ilm8Qo8", "Sky Dwarves, Kyoushuneko Miniatures", "Gamers Web", "video"),
    ("AAxSfMU3C6s", "Nippon Samurai army, painted", "Xp3zai", "video"),
    ("z_5KOfQPNtk", "Sikh Desert Raiders: Hobby Progress Report", "Miniature Empires", "video"),
    ("LGV_HWo1HBc", "Spanish Maid at Arms at Forja3D", "Forja3D, licensed merchant", "short"),
    ("xPFQNlAPyOw", "Kyoushuneko Samurai", "", "short"),
    ("qkzSK3dA3N8", "Samurai from Kyoushuneko Minis", "Obscurities in Miniature", "short"),
]
# Link directly to the Kyoushuneko segment of a longer video (seconds).
SEEN_START = {"kRP1f57AF7A": 4196}  # OnTableTop, segment at 1:09:56
# Add a community post: (title, where, url).
SEEN_POSTS = [
    ("German Weird War Falcon Infantry, painted", "r/Konflikt47_v2 on Reddit",
     "https://www.reddit.com/r/Konflikt47_v2/comments/1xs09c3/german_weird_war_falcon_infantry_a_b_finished/"),
    ("Kyoushuneko recommended for Chinese forces in Bolt Action", "r/boltaction on Reddit",
     "https://www.reddit.com/r/boltaction/comments/1l8eq33/the_limit_of_endurance_china_19371945/"),
    ("Australian Heavy Quad Bush Walker in a Konflikt '47 game", "Guru Pig blog",
     "https://gurupig.com/2026/02/page/2/"),
]
# Painted miniatures on Instagram, featured with the painter's permission: post URLs.
SEEN_INSTAGRAM = []
INSTAGRAM_HANDLE = "kyoushuneko_miniatures"


SEEN_HOME = ["vSIk2oVO1PQ", "fRQfPPUoo14", "F1E1jldJ_pk"]  # the three videos shown on the home page


def video_thumbnail(video_id):
    filename = f"{video_id}.jpg"
    if not (ROOT / "assets" / "video-thumbs" / filename).is_file():
        return ""
    return (f'<img src="/assets/video-thumbs/{filename}" alt="" width="480" height="270" '
            'loading="lazy" decoding="async">')


def youtube_link_attrs(video_id, title):
    start = f"&t={SEEN_START[video_id]}s" if video_id in SEEN_START else ""
    url = f"https://www.youtube.com/watch?v={video_id}{start}"
    return (f'href="{esc(url)}" target="_blank" rel="noopener noreferrer" '
            f'aria-label="{esc(title)} (opens on YouTube in a new tab)"')


def seen_strip():
    vids = {v[0]: v for v in SEEN_VIDEOS}
    picks = [vids[i] for i in SEEN_HOME if i in vids]
    if not picks:
        return ""
    thumbs = "".join(
        f'<a {youtube_link_attrs(vid_id, title)}><span class="th" aria-hidden="true">{video_thumbnail(vid_id)}</span>'
        f'<b>{esc(title)}</b>{f"<small>{esc(channel)}</small>" if channel else ""}</a>'
        for vid_id, title, channel, _ in picks)
    names = [v[2] for v in SEEN_VIDEOS if v[2] and "merchant" not in v[2]]
    names = list(dict.fromkeys(names))[:2]
    return f"""
<section class="section seen-strip">
  <div class="wrap">
    <h2>As seen on YouTube</h2>
    <p class="muted">Reviewed and painted by {esc(" and ".join(names))}, and players around the world.</p>
    <div class="seen-thumbs">{thumbs}</div>
    <div class="btns"><a class="btn" href="/as-seen-on/">See more reviews and armies</a></div>
  </div>
</section>"""


def as_seen_on():
    def vid(v):
        vid_id, title, channel, kind = v
        variant = " short" if kind == "short" else ""
        credit = f"<p>{esc(channel)}</p>" if channel else ""
        return (f'<a class="video-link" {youtube_link_attrs(vid_id, title)}>'
                f'<figure class="video{variant}" id="v-{vid_id}">'
                f'<div class="frame" aria-hidden="true">{video_thumbnail(vid_id)}</div>'
                f'<figcaption><h3>{esc(title)}</h3>{credit}</figcaption></figure></a>')
    longs = "".join(vid(v) for v in SEEN_VIDEOS if v[3] == "video")
    shorts = "".join(vid(v) for v in SEEN_VIDEOS if v[3] == "short")
    posts = "".join(f'<li><a href="{esc(u)}" rel="noopener">{esc(t)}</a> <span class="muted">· {esc(w)}</span></li>'
                    for t, w, u in SEEN_POSTS)
    insta_posts = "".join(f'<div><a href="{esc(u)}" rel="noopener">View on Instagram</a></div>'
                          for u in SEEN_INSTAGRAM)
    insta = (f'<div class="insta-grid">{insta_posts}</div>'
             if SEEN_INSTAGRAM else "")
    body = f"""
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / As seen on</div>
    <h1>Kyoushuneko on the tabletop</h1>
    <p class="lead">Since 2020, players and painters around the world have printed our miniatures, painted them
    and taken them to the table. Here are some of the reviews, painting videos and armies they've shared.</p>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>On YouTube</h2>
    <div class="videos">{longs}</div>
    <h3 class="sub">Shorts</h3>
    <div class="videos shorts">{shorts}</div>
  </div>
</section>

<section class="section panel">
  <div class="wrap prose">
    <h2>From the community</h2>
    <ul class="seen-posts">{posts}</ul>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <h2>Painted by you</h2>
    <p class="prose">Painted some Kyoushuneko miniatures? Tag <a href="{INSTAGRAM}" rel="noopener">@{INSTAGRAM_HANDLE}</a>
    on Instagram or share them in our <a href="{DISCORD}" rel="noopener">Discord</a>, and we may feature your work here, with credit.</p>
    {insta}
    <div class="btns">
      <a class="btn btn-red" href="/join/">Get the monthly releases</a>
      <a class="btn" href="/where-to-buy/">Buy printed miniatures</a>
    </div>
  </div>
</section>
"""
    return shell("/as-seen-on/", "As Seen On: Kyoushuneko Miniatures Reviews, Painting Videos and Armies",
                 "YouTube reviews, painting videos and community armies featuring Kyoushuneko Weird War, WW2 "
                 "and Fantasy STL miniatures.", body)


def about():
    team = [("andrei", "Studio founder", "Creative Director"), ("niko", "Niko", "Fantasy Project Lead"),
            ("tito-boi", "Tito Boi", "Hard Surface Sculptor"), ("dreo", "Dreo", "Lead Character Sculptor"),
            ("jean", "Jean", "Presupport Artist")]
    cards = "".join(
        f'<li><picture><source srcset="/assets/team/{slug}.webp" type="image/webp">'
        f'<img src="/assets/team/{slug}.jpg" alt="{name}" width="112" height="112" loading="lazy"></picture>'
        f'<b>{name}</b><span>{role}</span>'
        + '</li>' for slug, name, role in team)
    body = f"""
<link rel="stylesheet" href="/assets/about.css?v=3">
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / About</div>
    <h1>How we make an army</h1>
    <p class="lead">A small studio team releasing a complete, playable
    army every month since 2020.</p>
  </div>
</section>
<section class="section">
  <div class="wrap">
    <h2>Our process</h2>
    <ol class="process">
      <li><h3>Idea</h3><p>Every release starts with a question: which army is missing from the table? A Weird
      War faction that deserves its own force, or a Fantasy army players have been proxying for years.</p>
      <span class="tag">A complete, playable army, not one cool model</span></li>
      <li><h3>Research</h3><p>Before anything is sculpted, we dig in: real uniforms, weapons, kit and vehicles
      for Weird War; cultures, armour and archetypes for Fantasy.</p>
      <span class="tag">Grounded first, then the twist</span></li>
      <li><h3>Community feedback</h3><p>We share concepts and early direction with our community before
      sculpting starts, so your input shapes unit choices, loadouts and poses while there's still room to
      change them.</p></li>
      <li><h3>Production</h3><p>Our sculptors build the characters, vehicles and war machines with consistent
      scale and swappable heads, so everything fits together and kitbashes across the range.</p></li>
      <li><h3>Pre-supporting</h3><p>Our pre-support team supports every file in Lychee. You get the Lychee
      files too, so you can adjust the supports for your own printer.</p></li>
      <li><h3>Release</h3><p>The complete army goes out to Patreon and MyMiniFactory Tribe members as one
      monthly release: squads, support and a centrepiece, ready for the table. Each release later moves to
      the MyMiniFactory Store.</p></li>
    </ol>
  </div>
</section>
<section class="section panel">
  <div class="wrap">
    <h2>The team</h2>
    <ul class="team">{cards}</ul>
    <div class="btns"><a class="btn btn-red" href="/join/">Get this month's release</a>
    <a class="btn" href="/as-seen-on/">See our minis on other people's tables</a></div>
  </div>
</section>
"""
    return shell("/about/", "About Kyoushuneko Miniatures | Our Process and Team",
                 "How Kyoushuneko Miniatures makes a complete Weird War or Fantasy army every month, from idea "
                 "and research to community feedback, sculpting and pre-supports, and the team behind it.", body)


def not_found():
    body = """
<section class="page-head" style="padding-bottom:64px">
  <div class="wrap">
    <h1>That page isn't here</h1>
    <p class="lead">It may have moved when we rebuilt the site. Try the gallery or the home page.</p>
    <div class="btns"><a class="btn btn-red" href="/gallery/">Open the gallery</a><a class="btn" href="/">Go to the home page</a></div>
  </div>
</section>"""
    return shell("/404.html", "Page not found | Kyoushuneko Miniatures", "Page not found.", body).replace(
        '<link rel="canonical" href="https://www.kyoushuneko.com/404.html">', '<meta name="robots" content="noindex">')


def redirect(target):
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<title>Kyoushuneko Miniatures</title>
<link rel="canonical" href="{SITE}{target.split('#')[0]}">
<meta name="robots" content="noindex">
<meta http-equiv="refresh" content="0; url={target}">
<script>location.replace("{target}");</script>
</head><body><a href="{target}">Continue to Kyoushuneko Miniatures</a></body></html>
"""


def write(rel, text):
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def main():
    total, counts = faction_counts()
    write("index.html", home(total, counts))
    write("merchants/index.html", merchants(counts))
    write("join/index.html", join())
    write("where-to-buy/index.html", where_to_buy())
    write("welcome/index.html", welcome())
    write("onboarding.html", redirect("/welcome/"))  # old patron onboarding page
    write("faq/index.html", faq())
    write("as-seen-on/index.html", as_seen_on())
    write("commissions/index.html", commissions())
    write("about/index.html", about())
    write("404.html", not_found())
    for old, new in REDIRECTS.items():
        write(f"{old}/index.html", redirect(new))
    # The gallery page isn't generated here, but it carries the same header: keep it in sync.
    gallery = ROOT / "gallery" / "index.html"
    if gallery.exists():
        page = gallery.read_text(encoding="utf-8")
        synced = sync_header(page, "/gallery/")
        if synced != page:
            gallery.write_text(synced, encoding="utf-8", newline="\n")
    sync_sitemap_lastmods(
        ROOT,
        SITE,
        ["/", "/merchants/", "/where-to-buy/", "/gallery/"],
    )
    print(f"Main site: 8 pages + {len(REDIRECTS)} redirects (gallery header synced)")


if __name__ == "__main__":
    main()
