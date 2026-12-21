import requests
import csv
from html.parser import HTMLParser
import sys
import time
import json
import os
import re
from pathlib import Path

from cache_product_images import cache_images, gallery_urls

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR   = os.path.dirname(SCRIPT_DIR)   # CSV goes in the repo root, next to index.html


def load_api_key():
    # GitHub Actions: stored as the repo secret MMF_API_KEY.
    # On your PC: set MMF_API_KEY, or put the key alone in scripts/mmf_api_key.txt
    # (that file is in .gitignore, so it never gets uploaded).
    key = os.environ.get("MMF_API_KEY", "").strip()
    if not key:
        path = os.path.join(SCRIPT_DIR, "mmf_api_key.txt")
        if os.path.exists(path):
            key = open(path, encoding="utf-8").read().strip()
    if not key:
        sys.exit("ERROR: no MMF API key. Set MMF_API_KEY or create scripts/mmf_api_key.txt")
    return key


# ── CONFIG ──────────────────────────────────────────────────────────────────
API_KEY      = None
USERNAME     = "kyoushuneko"
PER_PAGE     = 20
OUTPUT_FILE  = os.path.join(REPO_DIR, "kyoushuneko_products.csv")
# ────────────────────────────────────────────────────────────────────────────

BASE_URL = "https://www.myminifactory.com/api/v2"
HEADERS  = {"Accept": "application/json"}
ERRORS   = []
UNMAPPED = []   # collections whose slug is not in SLUG_TO_CATEGORY   # any failed API page; if non-empty the run fails and nothing is published


def api_get(path, params):
    """GET with 3 retries. Returns the response JSON, or None after recording an error."""
    params = dict(params, key=API_KEY)
    for attempt in range(3):
        try:
            r = requests.get(f"{BASE_URL}{path}", headers=HEADERS, params=params, timeout=60, allow_redirects=False)
            if r.status_code == 200:
                return r.json()
            msg = f"{path} page {params.get('page')}: HTTP {r.status_code}"
        except requests.RequestException as e:
            msg = f"{path} page {params.get('page')}: {type(e).__name__}"
        time.sleep(3 * (attempt + 1))
    print(f"  ERROR {msg}")
    ERRORS.append(msg)
    return None

# ── YOUR CATEGORY MAP (slug → category) ─────────────────────────────────────
# Defined by you — slug is the last part of the MMF collection URL
SLUG_TO_CATEGORY = {
    # Sci-Fi
    "scifi":                              "Sci-Fi",
    "sikh-desert-raiders-grimdark":       "Sci-Fi",
    "shi-gun-tai-death-korps-grimdark":   "Sci-Fi",
    "cyberpunk-green-skins-grimdark":     "Sci-Fi",
    "cyberpunk-squat-dwarves-grimdark":   "Sci-Fi",
    # WW2
    "ww2-finland":                        "WW2",
    "ww2-india":                          "WW2",
    "ww2-papuan-new-guinea":              "WW2",
    "ww2-chinese-nra-nationalists":       "WW2",
    "ww2-australia":                      "WW2",
    "ww2-british-commonwealth":           "WW2",
    "ww2-soviet":                         "WW2",
    "ww2-usa":                            "WW2",
    "ww2-great-britain":                  "WW2",
    "ww2-imperial-japan":                 "WW2",
    "ww2-german-army":                    "WW2",
    # Fantasy
    "vikings-historical":                 "Fantasy",
    "ordo-luminis":                       "Fantasy",
    "chinese-cathay-9th-age-wp":          "Fantasy",
    "sky-dwarves":                        "Fantasy",
    "spanish-maid-at-arms":               "Fantasy",
    "araby-9th-age-wp":                   "Fantasy",
    "amazon-9th-age-wp":                  "Fantasy",
    "vampire-army-9th-age-wp":            "Fantasy",
    "high-elves-army-9th-age-wp":         "Fantasy",
    "krishnev-army-9th-age-wp":           "Fantasy",
    "japanese-dwarf-army":                "Fantasy",
    "dungeons-and-dragons":               "Fantasy",
    "gaelic-wood-elf-army-9th-age-wp":    "Fantasy",
    "roman-orc-legion":                   "Fantasy",
    "green-skins-army":                   "Fantasy",
    "dwarf-army-9th-age-wp":              "Fantasy",
    "krizhnev-army":                      "Fantasy",
    "japanese-samurai-army-9th-age-wp":   "Fantasy",
    # Historical
    "mongol-horde":                       "Historical",
    # Modern Warfare
    "russian-modern-warfare":             "Modern Warfare",
    # Anime Fan Art
    "anime-fanart":                       "Anime Fan Art",
    # Bundles
    "sci-fi-bundle-set-collection":       "Bundles",
    "fantasy-bundle-set-collection":      "Bundles",
}

CSV_FIELDS = [
    "id", "name", "url", "category", "collection", "collection_id", "collections",
    "description", "price", "currency", "published_at",
    "tags", "image_url", "image_urls", "likes_count", "is_free", "status",
]


def fetch_all_objects():
    all_objects = []
    page = 1
    print(f"[1/3] Fetching products for user: {USERNAME}")
    print("-" * 50)
    while True:
        data = api_get(f"/users/{USERNAME}/objects", {"per_page": PER_PAGE, "page": page})
        if data is None:
            break
        items = data.get("items") or data.get("objects") or data.get("results") or []
        if not items:
            break
        all_objects.extend(items)
        print(f"  Page {page}: {len(items)} products (total: {len(all_objects)})")
        total = data.get("total_count") or data.get("total") or 0
        if (total and len(all_objects) >= total) or len(items) < PER_PAGE:
            break
        page += 1
        time.sleep(0.4)
    return all_objects


def fetch_all_collections():
    all_collections = []
    page = 1
    print("\n[2/3] Fetching collections...")
    print("-" * 50)
    while True:
        data = api_get(f"/users/{USERNAME}/collections", {"per_page": PER_PAGE, "page": page})
        if data is None:
            break
        items = data.get("items") or data.get("collections") or data.get("results") or []
        if not items:
            break
        all_collections.extend(items)
        print(f"  Page {page}: {len(items)} collections (total: {len(all_collections)})")
        total = data.get("total_count") or data.get("total") or 0
        if (total and len(all_collections) >= total) or len(items) < PER_PAGE:
            break
        page += 1
        time.sleep(0.4)
    return all_collections


def _primary_collection_rank(entry):
    """Prefer specific mapped faction collections over catch-all, excluded, or FREE STL buckets."""
    slug = (entry.get("slug") or "").lower()
    cat = entry.get("category") or ""
    if slug == "free-stl":
        return 4
    if not cat:
        return 3
    if slug == "anime-fanart":
        return 2
    if slug == "scifi" or cat == "Bundles":
        return 1
    return 0


def build_product_collection_map(collections):
    by_object = {}
    print(f"\n[3/3] Mapping products to {len(collections)} collections...")
    print("-" * 50)
    for col in collections:
        col_id   = col.get("id", "")
        col_name = col.get("name", "Unknown")
        col_url  = col.get("url", "")
        # Extract slug from URL e.g. /collection/ww2-finland → ww2-finland
        slug = col_url.rstrip("/").split("/")[-1] if col_url else ""
        category = SLUG_TO_CATEGORY.get(slug, "")

        page = 1
        seen_ids = set()
        fetched_in_col = 0
        while True:
            data = api_get(f"/collections/{col_id}/objects", {"per_page": PER_PAGE, "page": page})
            if data is None:
                break
            items = data.get("items") or data.get("objects") or data.get("results") or []
            if not items:
                break
            fetched_in_col += len(items)
            for obj in items:
                obj_id = obj.get("id")
                if obj_id and obj_id not in seen_ids:
                    seen_ids.add(obj_id)
                    by_object.setdefault(obj_id, []).append({
                        "collection":    col_name,
                        "collection_id": col_id,
                        "category":      category,
                        "slug":          slug,
                    })
            total = data.get("total_count") or data.get("total") or 0
            if (total and fetched_in_col >= total) or len(items) < PER_PAGE:
                break
            page += 1
            time.sleep(0.3)
        if not category:
            UNMAPPED.append(f"{col_name} (slug: {slug})")
        cat_label = f"[{category}]" if category else "[unmapped]"
        print(f"  ✓ {cat_label} '{col_name}' — {len(seen_ids)} products  (slug: {slug})")

    mapping = {}
    multi_count = 0
    for obj_id, entries in by_object.items():
        primary = min(entries, key=_primary_collection_rank)
        col_names = [primary["collection"]]
        for entry in entries:
            name = entry["collection"]
            if name and name not in col_names:
                col_names.append(name)
        if len(col_names) > 1:
            multi_count += 1
        mapping[obj_id] = {
            "collection":    primary["collection"],
            "collection_id": primary["collection_id"],
            "category":      primary["category"],
            "slug":          primary["slug"],
            "collections":   col_names,
        }
    print(f"  Total mapped products: {len(mapping)} ({multi_count} in multiple collections)")
    return mapping


_BLOCK_TAGS = {
    "p", "div", "h1", "h2", "h3", "h4", "h5", "h6",
    "ul", "ol", "blockquote", "section", "article", "tr", "table", "dt", "dd",
}
_HTML_TAG_RE = re.compile(r"</?(?:p|br|li|ul|ol|div|h[1-6]|strong|em|b|i|a|hr)\b", re.I)


_BOLD_TAGS = {"strong", "b", "h1", "h2", "h3", "h4", "h5", "h6"}


class _DescriptionHTMLParser(HTMLParser):
    """Convert MMF description_html to clean text preserving paragraphs, bullet lists, and **bold** emphasis."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip_depth = 0
        self.li_depth = 0
        self.bold_depth = 0

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in ("script", "style"):
            self.skip_depth += 1
        elif self.skip_depth:
            return
        elif t == "br":
            if self.bold_depth:
                self.parts.append("**\n**")
            else:
                self.parts.append("\n")
        elif t == "hr":
            self.parts.append("\n\n")
        elif t == "li":
            self.li_depth += 1
            self.parts.append("\n- ")
        else:
            if t in _BLOCK_TAGS:
                if not (self.li_depth and self.parts and self.parts[-1].endswith("- ")):
                    self.parts.append("\n\n")
            if t in _BOLD_TAGS:
                if self.bold_depth == 0:
                    self.parts.append("**")
                self.bold_depth += 1

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("script", "style") and self.skip_depth:
            self.skip_depth -= 1
        elif self.skip_depth:
            return
        elif t == "li":
            self.li_depth = max(0, self.li_depth - 1)
            self.parts.append("\n")
        elif t in ("td", "th"):
            self.parts.append(" ")
        else:
            if t in _BOLD_TAGS and self.bold_depth:
                self.bold_depth -= 1
                if self.bold_depth == 0:
                    self.parts.append("**")
            if t in _BLOCK_TAGS:
                self.parts.append("\n" if self.li_depth else "\n\n")

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(data)


def _clean_bold_line(line):
    # Trim inner whitespace inside **...** spans while preserving outer spaces (e.g. "- **NCO** text").
    def _trim_span(m):
        raw = m.group(1)
        lead = " " if raw[:1].isspace() else ""
        trail = " " if raw[-1:].isspace() else ""
        core = raw.strip()
        return f"{lead}**{core}**{trail}" if core else " "
    line = re.sub(r"\*\*([^\n]+?)\*\*", _trim_span, line)
    return re.sub(r"[ \t]+", " ", line).strip()


def extract_description(obj):
    """Prefer MMF description_html so list items, bold emphasis, and paragraphs stay intact."""
    raw_html = (obj.get("description_html") or "").strip()
    raw_plain = (obj.get("description") or "").strip()
    raw = raw_html or raw_plain
    if not raw:
        return ""
    if raw_html or _HTML_TAG_RE.search(raw):
        parser = _DescriptionHTMLParser()
        parser.feed(raw)
        parser.close()
        text = "".join(parser.parts)
    else:
        text = raw
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    lines = []
    for line in text.split("\n"):
        cleaned = _clean_bold_line(line)
        if cleaned in ("-", "**", "**-**"):
            continue
        lines.append(cleaned)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def extract_fields(obj, collection_map):
    obj_id   = obj.get("id", "")
    col_info = collection_map.get(obj_id, {})

    tags_raw = obj.get("tags") or []
    if tags_raw and isinstance(tags_raw[0], dict):
        tags = ", ".join(t.get("name", "") for t in tags_raw)
    else:
        tags = ", ".join(str(t) for t in tags_raw)

    images = gallery_urls(obj)
    covers = gallery_urls(obj, variants=("standard", "thumbnail", "original"))

    price_info = obj.get("price") or {}
    if isinstance(price_info, dict):
        price    = price_info.get("value", 0)
        currency = price_info.get("currency", "USD")
    else:
        price    = price_info
        currency = "USD"

    is_free = (str(price) in ("0", "0.00", "None") or price is None or price == 0)

    return {
        "id":            obj_id,
        "name":          obj.get("name", ""),
        "url":           obj.get("url", ""),
        "category":      col_info.get("category", ""),
        "collection":    col_info.get("collection", ""),
        "collection_id": col_info.get("collection_id", ""),
        "collections":   json.dumps(col_info.get("collections", []), separators=(",", ":"), ensure_ascii=False),
        "description":   extract_description(obj),
        "price":         price,
        "currency":      currency,
        "published_at":  obj.get("published_at") or obj.get("created_at", ""),
        "tags":          tags,
        "image_url":     covers[0] if covers else "",
        "image_urls":    json.dumps(images, separators=(",", ":")),
        "likes_count":   obj.get("likes", obj.get("likes_count", 0)),
        "is_free":       is_free,
        "status":        obj.get("status_name", obj.get("status", "approved")),
    }


def save_to_csv(objects, collection_map, filename):
    rows = [extract_fields(o, collection_map) for o in objects]
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n✅ Saved {len(rows)} products to: {filename}")

    # Summary by category
    cat_counts = {}
    for r in rows:
        cat = r["category"] or "Uncategorized"
        cat_counts[cat] = cat_counts.get(cat, 0) + 1
    print("\n   Category breakdown:")
    for cat, count in sorted(cat_counts.items(), key=lambda x: -x[1]):
        print(f"   • {cat}: {count} products")
    return rows


def main():
    global API_KEY
    API_KEY = load_api_key()
    objects = fetch_all_objects()
    if not objects:
        sys.exit("ERROR: no products fetched. Check the API key / MMF API status.")
    print(f"\n  Total products: {len(objects)}")

    collections = fetch_all_collections()
    collection_map = {}
    if collections:
        collection_map = build_product_collection_map(collections)
    else:
        print("  No collections found.")

    if ERRORS:
        sys.exit(f"ERROR: {len(ERRORS)} API request(s) failed, so the data may be incomplete. "
                 "Nothing was saved; the next run will try again.")

    rows = save_to_csv(objects, collection_map, OUTPUT_FILE)
    with requests.Session() as image_session:
        cache_images(rows, Path(REPO_DIR) / "assets/products", image_session)

    if UNMAPPED:
        print("\n⚠ Collections with no category in SLUG_TO_CATEGORY (add them to the map):")
        for c in UNMAPPED:
            print(f"   • {c}")


if __name__ == "__main__":
    main()
