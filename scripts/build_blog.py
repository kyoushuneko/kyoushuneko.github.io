"""
Build static Blog and Monthly Release archive pages for www.kyoushuneko.com.

Reads:   data/blog_posts.json
Writes:
  blog/index.html                   newest-first post index (page 1, 10 per page)
  blog/page/<n>/index.html          numbered archive pages (when >10 posts)
  blog/category/<slug>/index.html   static category archive pages
  blog/<slug>/index.html            individual blog post pages
  blog/rss.xml                      RSS 2.0 feed of published posts & releases
  releases/index.html               monthly releases grouped by year
  releases/<year>-<month>/index.html individual monthly release pages

Usage: python scripts/build_blog.py
"""
from datetime import datetime, timezone
from email.utils import format_datetime
import html
import json
import math
from pathlib import Path
import re
import shutil

from site_header import HEADER_CSS, header_html

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://www.kyoushuneko.com"
PATREON = "https://www.patreon.com/c/Kyoushuneko_Miniatures"
PATREON_JOIN = "https://www.patreon.com/c/Kyoushuneko_Miniatures/membership"
MMF = "https://www.myminifactory.com/users/kyoushuneko"
MMF_TRIBES = "https://www.myminifactory.com/profile/kyoushuneko/tribe"
CULTS = "https://cults3d.com/en/users/kyoushuneko_miniatures/3d-models"
DISCORD = "https://discord.gg/TsUdkq4"
FACEBOOK = "https://www.facebook.com/Kyoushuneko.Miniatures"
INSTAGRAM = "https://www.instagram.com/kyoushuneko_miniatures/"
EMAIL = "kyoushuneko.miniatures@gmail.com"
FALLBACK_IMAGE = (
    "https://assets.myminifactory.com/object-images/"
    "6289b0791e3d9/images/720X720-german-tiger-tank-mech-body.jpg"
)

CATEGORIES = ["Guides", "Studio news", "Community"]
POSTS_PER_PAGE = 10

# Guardrail: prevent competitor IP names or banned merchant phrasing from publishing.
BANNED_TERMS = [
    (re.compile(r"\bwarhammer\b", re.I), "Warhammer"),
    (re.compile(r"\bl5r\b", re.I), "L5R"),
    (re.compile(r"\bclan\s+wars\b", re.I), "Clan Wars"),
    (re.compile(r"\bfestung\s+europa\b", re.I), "Festung Europa"),
    (re.compile(r"\bpike\s+and\s+shotte\b", re.I), "Pike and Shotte"),
    (re.compile(r"\bauthorized\s+sellers?\b", re.I), "authorized seller(s)"),
]

SAFE_URL_RE = re.compile(r"^(https?://|/|mailto:)", re.I)
RELEASE_SLUG_RE = re.compile(r"^\d{4}-\d{2}$")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

AFFILIATE_DISCLOSURE_TEXT = (
    "Disclosure: Some links in this article are affiliate links. If you buy through them, "
    "Kyoushuneko Miniatures may earn a small commission at no extra cost to you."
)

ORG = {
    "@type": "Organization",
    "name": "Kyoushuneko Miniatures",
    "url": SITE + "/",
    "logo": {
        "@type": "ImageObject",
        "url": SITE + "/Logo-Kyoushuneko-Miniatures.png",
    },
}


def esc(value):
    return html.escape(str(value or ""), quote=True)


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")


def category_slug(cat):
    return slugify(cat)


def safe_url(url):
    val = str(url or "").strip()
    if SAFE_URL_RE.match(val):
        return val
    return ""


def abs_url(url):
    val = safe_url(url)
    if not val:
        return FALLBACK_IMAGE
    if val.startswith(("http://", "https://")):
        return val
    if val.startswith("/"):
        return SITE + val
    return FALLBACK_IMAGE


def format_date_human(iso_date):
    try:
        dt = datetime.strptime(str(iso_date)[:10], "%Y-%m-%d")
        return dt.strftime("%d %b %Y").lstrip("0")
    except Exception:
        return str(iso_date or "")


def format_month_label(slug):
    try:
        dt = datetime.strptime(slug, "%Y-%m")
        return dt.strftime("%B %Y")
    except Exception:
        return slug


def rfc2822_date(iso_date):
    try:
        dt = datetime.strptime(str(iso_date)[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return format_datetime(dt)
    except Exception:
        return format_datetime(datetime.now(timezone.utc))


def optimize_image(src_path, dest_path, max_width=1200, quality=82):
    """Resize and convert a local image to WebP when Pillow is available."""
    src = Path(src_path)
    dest = Path(dest_path)
    if not src.is_file():
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image
    except ImportError:
        shutil.copy2(src, dest)
        return dest
    with Image.open(src) as img:
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        if img.width > max_width:
            ratio = max_width / float(img.width)
            img = img.resize((max_width, max(1, int(img.height * ratio))), Image.LANCZOS)
        out = dest.with_suffix(".webp")
        img.save(out, format="WEBP", quality=quality, method=6)
        return out


def check_guardrails(post):
    """Raise ValueError if published copy contains disallowed IP terms."""
    combined = "\n".join(
        str(post.get(k) or "")
        for k in ("title", "summary", "body_markdown", "body_html", "cover_alt")
    )
    hits = [label for pattern, label in BANNED_TERMS if pattern.search(combined)]
    if hits:
        raise ValueError(
            f"Post '{post.get('slug')}' contains disallowed public copy terms: {', '.join(hits)}"
        )


def _render_inline(text):
    """Escape plain text and render minimal inline Markdown (links, bold, italic, code)."""
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)

    def _link(match):
        label = match.group(1)
        href = safe_url(html.unescape(match.group(2)))
        if not href:
            return label
        rel = ' rel="noopener"' if href.startswith(("http://", "https://")) else ""
        return f'<a href="{esc(href)}"{rel}>{label}</a>'

    out = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _link, out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", out)
    return out


def markdown_to_html(md_text):
    """Convert clean Markdown to safe static HTML with lazy-loaded images."""
    lines = str(md_text or "").replace("\r\n", "\n").split("\n")
    blocks = []
    para = []
    list_type = None
    list_items = []
    quote_lines = []

    def flush_para():
        nonlocal para
        if para:
            joined = " ".join(x.strip() for x in para if x.strip())
            if joined:
                blocks.append(f"<p>{_render_inline(joined)}</p>")
            para = []

    def flush_list():
        nonlocal list_type, list_items
        if list_items:
            tag = list_type or "ul"
            inner = "".join(f"<li>{_render_inline(item)}</li>" for item in list_items)
            blocks.append(f"<{tag}>{inner}</{tag}>")
            list_type = None
            list_items = []

    def flush_quote():
        nonlocal quote_lines
        if quote_lines:
            joined = " ".join(x.strip() for x in quote_lines if x.strip())
            if joined:
                blocks.append(f"<blockquote><p>{_render_inline(joined)}</p></blockquote>")
            quote_lines = []

    img_re = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")
    ul_re = re.compile(r"^[-*]\s+(.+)$")
    ol_re = re.compile(r"^\d+\.\s+(.+)$")
    h_re = re.compile(r"^(#{2,4})\s+(.+)$")

    for raw in lines:
        line = raw.strip()
        if not line:
            flush_para()
            flush_list()
            flush_quote()
            continue

        m_img = img_re.match(line)
        if m_img:
            flush_para()
            flush_list()
            flush_quote()
            alt_text, src = m_img.group(1), safe_url(m_img.group(2))
            if src:
                cap = f"<figcaption>{esc(alt_text)}</figcaption>" if alt_text else ""
                blocks.append(
                    f'<figure><img src="{esc(src)}" alt="{esc(alt_text)}" '
                    f'loading="lazy" decoding="async">{cap}</figure>'
                )
            continue

        m_h = h_re.match(line)
        if m_h:
            flush_para()
            flush_list()
            flush_quote()
            level = len(m_h.group(1))
            blocks.append(f"<h{level}>{_render_inline(m_h.group(2).strip())}</h{level}>")
            continue

        if line.startswith(">"):
            flush_para()
            flush_list()
            quote_lines.append(line.lstrip(">").strip())
            continue

        m_ul = ul_re.match(line)
        if m_ul:
            flush_para()
            flush_quote()
            if list_type == "ol":
                flush_list()
            list_type = "ul"
            list_items.append(m_ul.group(1).strip())
            continue

        m_ol = ol_re.match(line)
        if m_ol:
            flush_para()
            flush_quote()
            if list_type == "ul":
                flush_list()
            list_type = "ol"
            list_items.append(m_ol.group(1).strip())
            continue

        flush_list()
        flush_quote()
        para.append(line)

    flush_para()
    flush_list()
    flush_quote()
    return "\n".join(blocks)


def sanitize_body_html(raw_html):
    """Strip unsafe script/style/iframe tags and ensure images lazy-load."""
    cleaned = re.sub(r"<(script|style|iframe|object|embed)\b[^>]*>.*?</\1>", "", str(raw_html or ""), flags=re.I | re.S)
    cleaned = re.sub(r"\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", cleaned, flags=re.I)

    def _add_lazy(match):
        tag = match.group(0)
        if "loading=" not in tag.lower():
            tag = tag[:-1] + ' loading="lazy">'
        if "decoding=" not in tag.lower():
            tag = tag[:-1] + ' decoding="async">'
        return tag

    return re.sub(r"<img\b[^>]*>", _add_lazy, cleaned, flags=re.I)


def render_body(post):
    if post.get("body_markdown"):
        return markdown_to_html(post["body_markdown"])
    if post.get("body_html"):
        return sanitize_body_html(post["body_html"])
    return ""


def reading_minutes(post):
    text = re.sub(r"<[^>]+>", " ", str(post.get("body_markdown") or post.get("body_html") or ""))
    words = len(text.split())
    return max(1, math.ceil(words / 220))


def load_blog_data(root=ROOT):
    data_path = Path(root) / "data" / "blog_posts.json"
    if not data_path.is_file():
        return {"version": 1, "categories": list(CATEGORIES), "posts": []}
    return json.loads(data_path.read_text(encoding="utf-8"))


def normalize_posts(raw_data):
    """Return validated, published (posts, releases) sorted newest-first."""
    raw_posts = raw_data.get("posts") if isinstance(raw_data, dict) else []
    posts = []
    releases = []
    seen_routes = set()

    for item in raw_posts or []:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "draft").strip().lower()
        if status != "published":
            continue
        post_type = str(item.get("type") or "post").strip().lower()
        slug = str(item.get("slug") or "").strip().lower()
        title = str(item.get("title") or "").strip()
        if not slug or not title:
            continue
        if post_type == "release":
            if not RELEASE_SLUG_RE.match(slug):
                raise ValueError(f"Release slug must be YYYY-MM, got '{slug}'")
            route = f"/releases/{slug}/"
        else:
            if not SLUG_RE.match(slug):
                raise ValueError(f"Invalid blog slug '{slug}'")
            route = f"/blog/{slug}/"
        if route in seen_routes:
            raise ValueError(f"Duplicate published route '{route}'")
        seen_routes.add(route)

        check_guardrails(item)
        cat = str(item.get("category") or "Studio news").strip()
        if post_type != "release" and cat not in CATEGORIES:
            cat = "Studio news"
        pub_date = str(item.get("published_at") or "").strip()[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", pub_date):
            pub_date = f"{slug}-01" if post_type == "release" else datetime.now(timezone.utc).strftime("%Y-%m-%d")
        upd_date = str(item.get("updated_at") or pub_date).strip()[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", upd_date):
            upd_date = pub_date

        entry = {
            **item,
            "type": post_type,
            "slug": slug,
            "route": route,
            "title": title,
            "summary": str(item.get("summary") or "").strip(),
            "category": "Monthly releases" if post_type == "release" else cat,
            "published_at": pub_date,
            "updated_at": upd_date,
            "cover_image": safe_url(item.get("cover_image") or ""),
            "cover_alt": str(item.get("cover_alt") or title).strip(),
            "has_affiliate_links": bool(item.get("has_affiliate_links")),
            "noindex": bool(item.get("noindex")),
            "related_factions": [str(x).strip().strip("/") for x in (item.get("related_factions") or []) if str(x).strip()],
            "related_products": [str(x).strip() for x in (item.get("related_products") or []) if str(x).strip()],
        }
        if post_type == "release":
            releases.append(entry)
        else:
            posts.append(entry)

    posts.sort(key=lambda p: (p["published_at"], p["slug"]), reverse=True)
    releases.sort(key=lambda r: (r["slug"], r["published_at"]), reverse=True)
    return posts, releases


def get_blog_sitemap_routes(root=ROOT):
    """Return list of (route, lastmod) for sitemap.xml."""
    raw = load_blog_data(root)
    posts, releases = normalize_posts(raw)
    routes = []

    newest_post = posts[0]["updated_at"] if posts else ""
    newest_release = releases[0]["updated_at"] if releases else ""
    routes.append(("/blog/", newest_post))
    routes.append(("/releases/", newest_release))

    for p in posts:
        if not p["noindex"]:
            routes.append((p["route"], p["updated_at"]))
    for r in releases:
        if not r["noindex"]:
            routes.append((r["route"], r["updated_at"]))
    return routes


def blog_subnav(active_path):
    items = [
        ("/blog/", "All posts"),
        ("/releases/", "Monthly releases"),
        ("/gallery/", "Gallery"),
        ("/blog/rss.xml", "RSS"),
    ]
    links = "".join(
        f'<a href="{href}"{" aria-current=\"page\"" if active_path == href else ""}>{esc(label)}</a>'
        for href, label in items
    )
    return (
        '<nav class="blog-subnav" aria-label="Blog and archive">'
        f'<div class="wrap"><div class="blog-subnav-links">{links}</div></div>'
        "</nav>"
    )


def shell(path, title, desc, body, jsonld=None, image=None, og_type="website", noindex=False):
    canonical = SITE + path
    lds = jsonld if isinstance(jsonld, list) else ([jsonld] if jsonld else [])
    ld = "".join(
        f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False).replace("</", "<\\/")}</script>'
        for x in lds
    )
    og_image = abs_url(image)
    robots_tag = '\n<meta name="robots" content="noindex,follow">' if noindex else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{canonical}">{robots_tag}
<link rel="alternate" type="application/rss+xml" title="Kyoushuneko Miniatures Blog" href="{SITE}/blog/rss.xml">
<meta property="og:type" content="{esc(og_type)}">
<meta property="og:site_name" content="Kyoushuneko Miniatures">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{esc(og_image)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="{esc(og_image)}">
<link rel="icon" type="image/x-icon" href="/favicon.ico">
<link rel="icon" type="image/png" sizes="32x32" href="/icons/favicon-32.png">
<link rel="apple-touch-icon" sizes="180x180" href="/icons/apple-touch-icon.png">
{HEADER_CSS}
<link rel="stylesheet" href="/assets/site.css?v=27">
<link rel="stylesheet" href="/assets/blog.css?v=1">
{ld}
<link rel="stylesheet" href="/assets/privacy.css?v=4">
<script src="/assets/privacy.js" defer></script>
</head>
<body>
{header_html(path)}
<main>
{blog_subnav(path)}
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
        <li><a href="/blog/">Blog &amp; archive</a></li>
        <li><a href="/releases/">Monthly releases</a></li>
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


def render_post_card(item, eager=False):
    cover = item.get("cover_image")
    loading = 'fetchpriority="high"' if eager else 'loading="lazy"'
    media = (
        f'<a class="post-card-media" href="{esc(item["route"])}">'
        f'<img src="{esc(cover)}" alt="{esc(item["cover_alt"])}" {loading} decoding="async"></a>'
        if cover
        else ""
    )
    cat_html = (
        f'<a class="post-cat" href="/blog/category/{category_slug(item["category"])}/">{esc(item["category"])}</a>'
        if item["type"] != "release"
        else f'<span class="post-cat">{esc(format_month_label(item["slug"]))}</span>'
    )
    summary = f'<p>{esc(item["summary"])}</p>' if item.get("summary") else ""
    return (
        '<article class="post-card">'
        f"{media}"
        '<div class="post-card-body">'
        f'<div class="post-meta">{cat_html}'
        f'<time datetime="{esc(item["published_at"])}">{esc(format_date_human(item["published_at"]))}</time></div>'
        f'<h2><a href="{esc(item["route"])}">{esc(item["title"])}</a></h2>'
        f"{summary}"
        f'<a class="post-readmore" href="{esc(item["route"])}">Read more &rarr;</a>'
        "</div></article>"
    )


def render_category_bar(active_cat=None):
    pills = [
        f'<a class="cat-pill" href="/blog/"{" aria-current=\"page\"" if active_cat is None else ""}>All</a>'
    ]
    for cat in CATEGORIES:
        href = f"/blog/category/{category_slug(cat)}/"
        cur = ' aria-current="page"' if active_cat == cat else ""
        pills.append(f'<a class="cat-pill" href="{href}"{cur}>{esc(cat)}</a>')
    return f'<nav class="cat-bar" aria-label="Blog categories">{"".join(pills)}</nav>'


def render_pagination(base_path, page_num, total_pages):
    if total_pages <= 1:
        return ""

    def page_href(n):
        return base_path if n == 1 else f"{base_path}page/{n}/"

    parts = []
    if page_num > 1:
        parts.append(f'<a href="{page_href(page_num - 1)}">&larr; Newer</a>')
    for n in range(1, total_pages + 1):
        if n == page_num:
            parts.append(f'<span class="is-current" aria-current="page">{n}</span>')
        else:
            parts.append(f'<a href="{page_href(n)}">{n}</a>')
    if page_num < total_pages:
        parts.append(f'<a href="{page_href(page_num + 1)}">Older &rarr;</a>')
    return f'<nav class="pagination" aria-label="Archive pages">{"".join(parts)}</nav>'


def render_related_box(post):
    links = []
    for slug in post.get("related_factions") or []:
        label = slug.replace("-", " ").title()
        links.append(f'<li><a href="/factions/{esc(slug)}/">{esc(label)}</a></li>')
    for prod in post.get("related_products") or []:
        href = prod if prod.startswith("/") else f"/products/{prod.strip('/')}/"
        label = href.strip("/").split("/")[-1].replace("-", " ").title()
        links.append(f'<li><a href="{esc(href)}">{esc(label)}</a></li>')
    links.append('<li><a href="/gallery/">Browse full STL gallery</a></li>')
    links.append('<li><a href="/releases/">All monthly releases</a></li>')
    return (
        '<aside class="related-box" aria-label="Related armies and models">'
        "<h2>Explore related miniatures</h2>"
        f'<ul class="related-links">{"".join(links)}</ul>'
        "</aside>"
    )


def render_prev_next(items, idx):
    prev_item = items[idx + 1] if idx + 1 < len(items) else None
    next_item = items[idx - 1] if idx - 1 >= 0 else None
    if not prev_item and not next_item:
        return ""
    left = (
        f'<a href="{esc(prev_item["route"])}"><small>&larr; Previous</small>'
        f'<strong>{esc(prev_item["title"])}</strong></a>'
        if prev_item
        else "<div></div>"
    )
    right = (
        f'<a class="next" href="{esc(next_item["route"])}"><small>Next &rarr;</small>'
        f'<strong>{esc(next_item["title"])}</strong></a>'
        if next_item
        else "<div></div>"
    )
    return f'<nav class="post-nav" aria-label="Adjacent posts">{left}{right}</nav>'


def render_single_page(post, items, idx):
    is_release = post["type"] == "release"
    section_href = "/releases/" if is_release else "/blog/"
    section_label = "Monthly releases" if is_release else "Blog"
    meta_cat = (
        f'<span class="post-cat">{esc(format_month_label(post["slug"]))}</span>'
        if is_release
        else f'<a class="post-cat" href="/blog/category/{category_slug(post["category"])}/">{esc(post["category"])}</a>'
    )
    cover_html = (
        f'<figure class="article-cover"><img src="{esc(post["cover_image"])}" '
        f'alt="{esc(post["cover_alt"])}" fetchpriority="high" decoding="async"></figure>'
        if post.get("cover_image")
        else ""
    )
    disclosure = (
        f'<p class="affiliate-disclosure" role="note">{esc(AFFILIATE_DISCLOSURE_TEXT)}</p>'
        if post.get("has_affiliate_links")
        else ""
    )
    source_note = ""
    if post.get("source") == "patreon" and safe_url(post.get("source_url")):
        source_note = (
            f'<p class="source-note">Originally shared on '
            f'<a href="{esc(safe_url(post["source_url"]))}" rel="noopener">Patreon</a>.</p>'
        )
    cta_heading = "Get this month's STL files" if is_release else "Subscribe for monthly STL releases"
    body = f"""
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / <a href="{section_href}">{section_label}</a> / {esc(post["title"])}</div>
    <h1>{esc(post["title"])}</h1>
    {f'<p class="lead">{esc(post["summary"])}</p>' if post.get("summary") else ""}
  </div>
</section>
<section class="section-tight">
  <div class="wrap article-wrap">
    <div class="post-meta" style="margin-bottom:20px">
      {meta_cat}
      <time datetime="{esc(post["published_at"])}">{esc(format_date_human(post["published_at"]))}</time>
      <span>&middot; {reading_minutes(post)} min read</span>
    </div>
    {cover_html}
    {disclosure}
    <div class="article-body">
      {render_body(post)}
    </div>
    {source_note}
    {render_related_box(post)}
    {render_prev_next(items, idx)}
  </div>
</section>
<section class="section panel">
  <div class="wrap prose">
    <h2>{cta_heading}</h2>
    <p>Join on Patreon or MyMiniFactory Tribes for monthly Weird War, WW2 and Fantasy STL releases, welcome packs and store discounts.</p>
    <div class="btns">
      <a class="btn btn-red" href="{PATREON_JOIN}" rel="noopener">Join on Patreon</a>
      <a class="btn btn-green" href="{MMF_TRIBES}" rel="noopener">Join on MyMiniFactory Tribes</a>
    </div>
  </div>
</section>
"""
    ld = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": post["title"],
        "description": post["summary"] or post["title"],
        "datePublished": post["published_at"],
        "dateModified": post["updated_at"],
        "mainEntityOfPage": SITE + post["route"],
        "url": SITE + post["route"],
        "image": abs_url(post.get("cover_image")),
        "author": ORG,
        "publisher": ORG,
        "articleSection": post["category"],
    }
    page_title = f"{post['title']} | Kyoushuneko Miniatures"
    desc = post["summary"] or f"{post['title']} — Kyoushuneko Miniatures."
    return shell(
        post["route"],
        page_title,
        desc,
        body,
        jsonld=ld,
        image=post.get("cover_image"),
        og_type="article",
        noindex=post["noindex"],
    )


def render_blog_index(posts, page_num, total_pages, active_cat=None):
    base_path = f"/blog/category/{category_slug(active_cat)}/" if active_cat else "/blog/"
    route = base_path if page_num == 1 else f"{base_path}page/{page_num}/"
    heading = active_cat if active_cat else "Blog & studio archive"
    lead = (
        f"{active_cat} articles, guides and updates from Kyoushuneko Miniatures."
        if active_cat
        else "Articles, Weird War & Fantasy hobby guides, studio news and release highlights from Kyoushuneko Miniatures."
    )
    if posts:
        cards = "".join(render_post_card(p, eager=(i == 0)) for i, p in enumerate(posts))
        content = f'<div class="post-grid">{cards}</div>'
    else:
        content = (
            '<div class="empty-state">'
            "<h2>Archive launching soon</h2>"
            "<p>Our first articles and studio posts are being prepared now. In the meantime, browse every model "
            'we have released in the <a href="/gallery/">STL gallery</a> or explore our <a href="/factions/">factions</a>.</p>'
            '<div class="btns">'
            '<a class="btn btn-red" href="/gallery/">Browse the gallery</a>'
            '<a class="btn" href="/releases/">Monthly releases</a>'
            "</div></div>"
        )
    page_suffix = f" (Page {page_num})" if page_num > 1 else ""
    body = f"""
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / <a href="/blog/">Blog</a>{f" / {esc(active_cat)}" if active_cat else ""}</div>
    <h1>{esc(heading)}</h1>
    <p class="lead">{esc(lead)}</p>
  </div>
</section>
<section class="section-tight">
  <div class="wrap">
    {render_category_bar(active_cat)}
    {content}
    {render_pagination(base_path, page_num, total_pages)}
  </div>
</section>
"""
    ld = {
        "@context": "https://schema.org",
        "@type": "Blog",
        "name": f"Kyoushuneko Miniatures — {heading}",
        "url": SITE + route,
        "publisher": ORG,
    }
    return shell(route, f"{heading}{page_suffix} | Kyoushuneko Miniatures", lead, body, jsonld=ld)


def render_releases_index(releases):
    if releases:
        by_year = {}
        for r in releases:
            yr = r["slug"][:4]
            by_year.setdefault(yr, []).append(r)
        sections = []
        for yr in sorted(by_year.keys(), reverse=True):
            cards = "".join(render_post_card(r, eager=(yr == max(by_year.keys()) and i == 0)) for i, r in enumerate(by_year[yr]))
            sections.append(f'<div class="release-year"><h2>{esc(yr)}</h2><div class="post-grid">{cards}</div></div>')
        content = "".join(sections)
    else:
        content = (
            '<div class="empty-state">'
            "<h2>Monthly release archive launching soon</h2>"
            "<p>Every upcoming monthly Weird War, WW2 and Fantasy release will be posted here first with full unit "
            'breakdowns. Browse all existing models in our <a href="/gallery/">STL gallery</a>.</p>'
            '<div class="btns">'
            '<a class="btn btn-red" href="/gallery/">Browse all miniatures</a>'
            '<a class="btn btn-green" href="' + MMF_TRIBES + '" rel="noopener">Join on MyMiniFactory Tribes</a>'
            "</div></div>"
        )
    lead = "Monthly Weird War, WW2 and Fantasy STL miniature releases from Kyoushuneko Miniatures, archived by year."
    body = f"""
<section class="page-head">
  <div class="wrap">
    <div class="crumbs"><a href="/">Home</a> / Monthly releases</div>
    <h1>Monthly releases</h1>
    <p class="lead">{esc(lead)}</p>
  </div>
</section>
<section class="section-tight">
  <div class="wrap">
    {content}
  </div>
</section>
"""
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": "Kyoushuneko Miniatures Monthly Releases",
        "url": SITE + "/releases/",
        "publisher": ORG,
    }
    return shell("/releases/", "Monthly STL Releases | Kyoushuneko Miniatures", lead, body, jsonld=ld)


def render_rss(posts, releases):
    combined = sorted(
        [x for x in (posts + releases) if not x["noindex"]],
        key=lambda x: (x["published_at"], x["slug"]),
        reverse=True,
    )[:25]
    items_xml = []
    for item in combined:
        link = SITE + item["route"]
        desc = item["summary"] or item["title"]
        items_xml.append(
            "    <item>\n"
            f"      <title>{esc(item['title'])}</title>\n"
            f"      <link>{esc(link)}</link>\n"
            f"      <guid isPermaLink=\"true\">{esc(link)}</guid>\n"
            f"      <pubDate>{esc(rfc2822_date(item['published_at']))}</pubDate>\n"
            f"      <category>{esc(item['category'])}</category>\n"
            f"      <description>{esc(desc)}</description>\n"
            "    </item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        "    <title>Kyoushuneko Miniatures Blog &amp; Releases</title>\n"
        f"    <link>{SITE}/blog/</link>\n"
        f'    <atom:link href="{SITE}/blog/rss.xml" rel="self" type="application/rss+xml"/>\n'
        "    <description>Weird War, WW2 and Fantasy STL miniature releases, hobby guides and studio news.</description>\n"
        "    <language>en</language>\n"
        + ("\n".join(items_xml) + "\n" if items_xml else "")
        + "  </channel>\n"
        "</rss>\n"
    )


def _write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def _clean_generated_dirs(root):
    for name in ("blog", "releases"):
        target = Path(root) / name
        if target.exists():
            shutil.rmtree(target)


def build_blog(root=ROOT):
    root = Path(root)
    raw = load_blog_data(root)
    posts, releases = normalize_posts(raw)

    _clean_generated_dirs(root)

    # /blog/ paginated index
    total_pages = max(1, math.ceil(len(posts) / POSTS_PER_PAGE))
    for page_num in range(1, total_pages + 1):
        chunk = posts[(page_num - 1) * POSTS_PER_PAGE : page_num * POSTS_PER_PAGE]
        rel = "blog/index.html" if page_num == 1 else f"blog/page/{page_num}/index.html"
        _write(root, rel, render_blog_index(chunk, page_num, total_pages))

    # /blog/category/<slug>/ static archives
    for cat in CATEGORIES:
        cat_posts = [p for p in posts if p["category"] == cat]
        cat_pages = max(1, math.ceil(len(cat_posts) / POSTS_PER_PAGE))
        cslug = category_slug(cat)
        for page_num in range(1, cat_pages + 1):
            chunk = cat_posts[(page_num - 1) * POSTS_PER_PAGE : page_num * POSTS_PER_PAGE]
            rel = (
                f"blog/category/{cslug}/index.html"
                if page_num == 1
                else f"blog/category/{cslug}/page/{page_num}/index.html"
            )
            _write(root, rel, render_blog_index(chunk, page_num, cat_pages, active_cat=cat))

    # /blog/<slug>/
    for idx, post in enumerate(posts):
        _write(root, f"blog/{post['slug']}/index.html", render_single_page(post, posts, idx))

    # /releases/ and /releases/<year>-<month>/
    _write(root, "releases/index.html", render_releases_index(releases))
    for idx, rel_item in enumerate(releases):
        _write(root, f"releases/{rel_item['slug']}/index.html", render_single_page(rel_item, releases, idx))

    # RSS feed
    _write(root, "blog/rss.xml", render_rss(posts, releases))

    return {"posts": len(posts), "releases": len(releases), "blog_pages": total_pages}


def main():
    stats = build_blog(ROOT)
    print(
        f"Blog & releases: {stats['posts']} posts ({stats['blog_pages']} index page(s)), "
        f"{stats['releases']} monthly releases + RSS feed"
    )


if __name__ == "__main__":
    main()
