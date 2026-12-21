"""Shared eligibility and stable route rules for public catalogue links."""
import hashlib
import html
import json
import re
import struct
import sys
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlsplit

SEO_EXCLUDE = {"Anime Fanart", "Anime Fan Art"}
GW_NEUTRAL_COLLECTIONS = {
    "Cyberpunk Squat Dwarves (Grimdark)": "Cyberpunk Dwarves (Grimdark)",
    "Shi Gun-Tai Death Korps (Grimdark)": "Shi Gun-Tai (Grimdark)",
}
DISPLAY_NAME = {
    **GW_NEUTRAL_COLLECTIONS,
    "Amazon (9th age/ WP)": "Amazon Fantasy",
    "Araby (9th age/ WP)": "Araby",
    "Chinese Cathay (9th age/ WP)": "Chinese Cathay",
    "Dwarf Army (9th Age / WP)": "Fantasy Dwarf",
    "Gaelic Wood Elf Army (9th Age / WP)": "Gaelic Wood Elf",
    "High Elves Army (9th age / WP)": "High Elf",
    "Japanese Samurai Army (9th Age / WP)": "Japanese Samurai",
    "Krishnev Army (9th Age / WP)": "Krishnev",
    "Vampire Army (9th age / WP)": "Vampire",
}
CATALOG_TYPOS = (
    (re.compile(r"\bInfatry\b"), "Infantry"),
    (re.compile(r"\binfatry\b"), "infantry"),
)
EXCLUDED_LABELS = {name.casefold() for name in SEO_EXCLUDE}
RESTRICTED_NAME = re.compile(
    r"\b(?:warhammer|l5r|clan\s+wars|festung\s+europa|pike\s+and\s+shotte|authorized\s+sellers?)\b", re.I
)
RESTRICTED_TAG = re.compile(
    r"\b(?:warhammer|l5r|clan\s+wars|festung\s+europa|pike\s+and\s+shotte|"
    r"games\s+workshop|age\s+of\s+sigmar|sigmar|aos|wh40k|whfb|40k|40,000|authorized\s+sellers?|"
    r"squats?|death\s+korps|grots?|gretchin|greenskingrot|krieg)\b",
    re.I,
)
CACHE_FILENAME = re.compile(r"[0-9a-f]{20}\.webp")
MAX_PRODUCT_IMAGES = 12
OBJECT_PATH = re.compile(r"/object/[^/]+-([0-9]+)/?$")
RELEASE_NAME = re.compile(r"release", re.I)
SCIFI_NAME = re.compile(r"sci[\s_-]?fi", re.I)
FANTASY_NAME = re.compile(r"fantasy", re.I)


def normalize_collection_name(value):
    """Map GW-adjacent MMF collection names to neutral public keys consistently across CSV rebuilds."""
    text = str(value or "").strip()
    return GW_NEUTRAL_COLLECTIONS.get(text, text)


def normalize_release_bundle(name, collection, category=""):
    """Keep monthly release bundles in Bundles even if MMF also listed them under another collection."""
    name_str = str(name or "")
    if RELEASE_NAME.search(name_str):
        if SCIFI_NAME.search(name_str):
            return "SCI-FI Bundle Set Collection", "Bundles"
        if FANTASY_NAME.search(name_str):
            return "Fantasy Bundle Set Collection", "Bundles"
    return normalize_collection_name(collection), category or ""


def parse_collections(value):
    """Parse a JSON-encoded list, list/tuple, or single string of collection names."""
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        raw_items = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = json.loads(text)
                raw_items = parsed if isinstance(parsed, list) else [text]
            except ValueError:
                raw_items = [text]
        else:
            raw_items = [text]
    else:
        return []
    seen = set()
    out = []
    for item in raw_items:
        norm = normalize_collection_name(item)
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def product_collections(product, display=False):
    """Return ordered, deduplicated collection names for a product (primary first)."""
    name = product.get("name")
    primary, cat = normalize_release_bundle(name, product.get("collection"), product.get("category"))
    # Monthly release bundles stay strictly in Bundles so they never pollute faction unit grids.
    if cat == "Bundles" and RELEASE_NAME.search(str(name or "")):
        raw = [primary] if primary else []
    else:
        raw = []
        if primary:
            raw.append(primary)
        for col in parse_collections(product.get("collections")):
            if col not in raw:
                raw.append(col)
    if not display:
        return raw
    seen = set()
    out = []
    for col in raw:
        mapped = DISPLAY_NAME.get(col, col)
        if mapped and mapped not in seen:
            seen.add(mapped)
            out.append(mapped)
    return out


def is_restricted_text(value):
    """Return True if value contains any restricted IP or brand term."""
    return bool(RESTRICTED_TAG.search(str(value or "")))


def sanitize_tags(value):
    """Strip restricted terms from tag lists in generated output without altering source CSV."""
    if not value:
        return ""
    if isinstance(value, (list, tuple)):
        raw_parts = [str(t) for t in value]
    else:
        raw_parts = str(value).split(",")
    parts = [" ".join(t.split()).strip("#\\ ") for t in raw_parts]
    clean = [t for t in parts if t and not RESTRICTED_TAG.search(t)]
    return ", ".join(clean)


def load_seo_overrides(root):
    """Load optional manual SEO overrides from data/seo_overrides.json."""
    store = root / "data" / "seo_overrides.json"
    empty = {"products": {}, "factions": {}}
    if not store.is_file():
        return empty
    try:
        raw = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"WARNING: could not parse {store}: {exc}", file=sys.stderr)
        return empty
    if not isinstance(raw, dict):
        return empty
    out = {}
    for section in ("products", "factions"):
        bucket = raw.get(section)
        if isinstance(bucket, dict):
            out[section] = {
                str(k).strip(): v
                for k, v in bucket.items()
                if not str(k).startswith("_") and isinstance(v, dict)
            }
        else:
            out[section] = {}
    return out


def webp_dimensions(path):
    """Read (width, height) from a WebP file header without external dependencies."""
    try:
        data = path.read_bytes()[:40]
    except OSError:
        return None
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk = data[12:16]
    if chunk == b"VP8 ":
        w, h = struct.unpack("<HH", data[26:30])
        return (w & 0x3FFF, h & 0x3FFF)
    if chunk == b"VP8L":
        bits = struct.unpack("<I", data[21:25])[0]
        return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
    if chunk == b"VP8X":
        w = 1 + int.from_bytes(data[24:27], "little")
        h = 1 + int.from_bytes(data[27:30], "little")
        return (w, h)
    return None


def public_name(value, preserve_slug=False):
    name = " ".join(html.unescape(str(value or "")).split())
    for source, display in DISPLAY_NAME.items():
        name = re.sub(re.escape(source), lambda match: display, name, flags=re.I)
    if not preserve_slug:
        for pattern, replacement in CATALOG_TYPOS:
            name = pattern.sub(replacement, name)
    return name


def product_id(product):
    """Trust the ID in the verified store link, including for older gallery rows."""
    url = urlsplit(product.get("url", ""))
    match = OBJECT_PATH.fullmatch(url.path)
    if url.scheme == "https" and url.netloc in ("www.myminifactory.com", "myminifactory.com") and match:
        return match[1]
    return ""


def product_path(product):
    object_id = product_id(product)
    name = public_name(product.get("name"), preserve_slug=True)
    norm_col, norm_cat = normalize_release_bundle(
        name, product.get("collection"), product.get("category")
    )
    labels = [
        public_name(norm_col),
        public_name(norm_cat),
    ]
    if not object_id or not name or any(label.casefold() in EXCLUDED_LABELS for label in labels):
        return ""
    if any(RESTRICTED_NAME.search(label) for label in [name, *labels]):
        return ""
    # The seller URL supplies the listing identity. The ID suffix prevents slug collisions.
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:95].rstrip("-")
    return f"/products/{slug or 'miniature'}-{object_id}/"



def media_manifest(root):
    path = root / "assets/products/manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def local_images(product, root, manifest):
    object_id = product_id(product)
    files = manifest.get(object_id, [])
    return [
        f"/assets/products/{object_id}/{filename}"
        for filename in files[:MAX_PRODUCT_IMAGES]
        if CACHE_FILENAME.fullmatch(filename) and
        (root / "assets/products" / object_id / filename).is_file()
    ]


def page_file_for_route(root, route):
    """Return the index.html path on disk for a canonical route like '/' or '/gallery/'."""
    stripped = str(route or "").strip("/")
    return root / "index.html" if not stripped else root / stripped / "index.html"


def page_html_hash(path):
    """Stable SHA-1 hash of a generated HTML file, normalizing CRLF to LF."""
    if not path.is_file():
        return ""
    return hashlib.sha1(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_page_dates(root):
    store = root / "data" / "page_dates.json"
    try:
        data = json.loads(store.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_page_dates(root, known):
    store = root / "data" / "page_dates.json"
    store.parent.mkdir(exist_ok=True)
    payload = json.dumps(known, indent=1, sort_keys=True) + "\n"
    if not store.is_file() or store.read_text(encoding="utf-8") != payload:
        store.write_text(payload, encoding="utf-8", newline="\n")


def resolve_page_lastmod(known, route, file_path, today, min_date="", prev_hash="", seed_today_if_new=False):
    """Update known[route] from the page HTML hash and return the effective YYYY-MM-DD lastmod."""
    digest = page_html_hash(file_path)
    if not digest:
        return min_date
    entry = known.get(route)
    if isinstance(entry, dict) and entry.get("hash"):
        if entry.get("hash") == digest:
            date = max(entry.get("date", ""), min_date)
        else:
            date = max(today, min_date)
    else:
        if seed_today_if_new or (prev_hash and prev_hash != digest):
            date = max(today, min_date)
        else:
            date = min_date or today
    known[route] = {"hash": digest, "date": date}
    return date


def sync_sitemap_lastmods(root, site_url, routes):
    """Refresh data/page_dates.json and sitemap.xml lastmods for pages written after build_seo.py."""
    known = load_page_dates(root)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    resolved = {}
    for route in routes:
        file_path = page_file_for_route(root, route)
        if not file_path.is_file():
            continue
        entry = known.get(route)
        min_date = entry.get("date", "") if isinstance(entry, dict) else ""
        resolved[route] = resolve_page_lastmod(known, route, file_path, today, min_date=min_date)
    save_page_dates(root, known)

    sitemap_path = root / "sitemap.xml"
    if not sitemap_path.is_file() or not resolved:
        return
    sitemap_text = sitemap_path.read_text(encoding="utf-8")
    updated = sitemap_text
    base = site_url.rstrip("/")
    for route, lastmod in resolved.items():
        if not lastmod:
            continue
        loc = html.escape(base + route, quote=True)
        pat = re.compile(
            rf"(<url><loc>{re.escape(loc)}</loc>)(?:<lastmod>[^<]*</lastmod>)?(</url>)"
        )
        updated = pat.sub(rf"\1<lastmod>{lastmod}</lastmod>\2", updated, count=1)
    if updated != sitemap_text:
        sitemap_path.write_text(updated, encoding="utf-8", newline="\n")
