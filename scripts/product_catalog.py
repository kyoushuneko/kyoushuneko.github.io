"""Shared eligibility and stable route rules for public catalogue links."""
import html
import json
import re
import unicodedata
from urllib.parse import urlsplit

SEO_EXCLUDE = {"Anime Fanart", "Anime Fan Art", "Dungeons and Dragons"}
DISPLAY_NAME = {
    "Cyberpunk Squat Dwarves (Grimdark)": "Cyberpunk Dwarves (Grimdark)",
    "Shi Gun-Tai Death Korps (Grimdark)": "Shi Gun-Tai (Grimdark)",
}
EXCLUDED_LABELS = {name.casefold() for name in SEO_EXCLUDE}
RESTRICTED_NAME = re.compile(
    r"\b(?:warhammer|l5r|clan\s+wars|festung\s+europa|pike\s+and\s+shotte)\b", re.I
)
CACHE_FILENAME = re.compile(r"[0-9a-f]{20}\.webp")
MAX_PRODUCT_IMAGES = 6
OBJECT_PATH = re.compile(r"/object/[^/]+-([0-9]+)/?$")


def public_name(value):
    name = " ".join(html.unescape(str(value or "")).split())
    for source, display in DISPLAY_NAME.items():
        name = re.sub(re.escape(source), lambda match: display, name, flags=re.I)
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
    name = public_name(product.get("name"))
    labels = [
        public_name(product.get("collection")),
        public_name(product.get("category")),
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
