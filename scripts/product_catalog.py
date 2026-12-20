"""Shared eligibility and stable route rules for public catalogue links."""
import html
import json
import re
import unicodedata
import struct
from urllib.parse import urlsplit

SEO_EXCLUDE = {"Anime Fanart", "Anime Fan Art"}
DISPLAY_NAME = {
    "Cyberpunk Squat Dwarves (Grimdark)": "Cyberpunk Dwarves (Grimdark)",
    "Shi Gun-Tai Death Korps (Grimdark)": "Shi Gun-Tai (Grimdark)",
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
    r"games\s+workshop|age\s+of\s+sigmar|40k|40,000|authorized\s+sellers?)\b",
    re.I,
)
CACHE_FILENAME = re.compile(r"[0-9a-f]{20}\.webp")
MAX_PRODUCT_IMAGES = 6
OBJECT_PATH = re.compile(r"/object/[^/]+-([0-9]+)/?$")
RELEASE_NAME = re.compile(r"release", re.I)
SCIFI_NAME = re.compile(r"sci[\s_-]?fi", re.I)
FANTASY_NAME = re.compile(r"fantasy", re.I)


def normalize_release_bundle(name, collection, category=""):
    """Keep monthly release bundles in Bundles even if MMF also listed them under another collection."""
    name_str = str(name or "")
    if RELEASE_NAME.search(name_str):
        if SCIFI_NAME.search(name_str):
            return "SCI-FI Bundle Set Collection", "Bundles"
        if FANTASY_NAME.search(name_str):
            return "Fantasy Bundle Set Collection", "Bundles"
    return collection or "", category or ""


def sanitize_tags(value):
    """Strip restricted terms from tag lists in generated output without altering source CSV."""
    if not value:
        return ""
    parts = [t.strip() for t in str(value).split(",")]
    clean = [t for t in parts if t and not RESTRICTED_TAG.search(t)]
    return ", ".join(clean)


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
