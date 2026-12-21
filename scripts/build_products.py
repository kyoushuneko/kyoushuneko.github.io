"""Render product detail pages from the same approved catalogue as the gallery."""
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
from html import escape
import json
import re
import sys
from urllib.parse import quote_plus

from product_catalog import (
    RESTRICTED_TAG as RESTRICTED_COPY,
    local_images,
    media_manifest,
    product_id,
    public_name,
    sanitize_tags,
)
from site_header import HEADER_CSS, header_html

STORE_NAME = "Kyoushuneko Miniatures"
DEFAULT_IMAGE = "/icons/icon-512.png"
LEADING_BRAND_PREFIX = re.compile(
    r"^\s*(?:(?:games\s+workshop|age\s+of\s+sigmar)\s*\|\s*)+",
    re.I,
)
RAW_URL_RE = re.compile(
    r"(?:https?://|www\.|patreon\.com/|lnk\.bio/|kyoushuneko\.com|myminifactory\.com/)\S*",
    re.I,
)
CAMEL_KEEP = {"MyMiniFactory", "MeshMixer", "YouTube", "PlayStation", "PowerPoint"}
DIVIDER_BAR_RE = re.compile(r"[—–\-_=]{4,}")
BULLET_LINE_RE = re.compile(r"^(?:[-*•▪●]|–)\s+(.+)$")
SECTION_SPLIT_RE = re.compile(
    r"\s+(?=(?:(?:INCLUDED|TABLETOP\s+USE|CONTENTS|PRINTING\s+NOTES|UNIT\s+LORE)\b|"
    r"(?:What['’]s\s+[Ii]ncluded|Scale\s*&\s*[Ss]pecs|Scale|SCALE)\s*:))"
)
SCALE_RE = re.compile(r"\b(15mm|28mm|32mm|54mm|75mm|1/56)\b", re.I)
MULTI_SCALE_RE = re.compile(
    r"\bavailable\s+in\s+((?:(?:15|28|32|54|75)mm(?:\s*,\s*|\s*,?\s*and\s+))+(?:15|28|32|54|75)mm)\b",
    re.I,
)
SCALE_DOWN_BOILERPLATE_RE = re.compile(
    r"Scale\s+down\s+\d+%\s*[-–—:]?\s*(?:True\s+)?\d+\s*mm[^.\n]*?(?:\)|\.|$)",
    re.I,
)
DIMENSIONS_RE = re.compile(r"Assembled\s+Dimensions\s*:[^\n.]*", re.I)
GENERIC_TAGS = {
    "stl", "stls", "3dprint", "3dprinting", "3d-printing", "3dprintable", "miniature",
    "miniatures", "mini", "minis", "wargaming", "wargame", "wargames", "tabletop",
    "resin", "patreon", "myminifactory", "mmf", "kyoushuneko", "kyoushunekominiatures",
    "ww2", "wwii", "fantasy", "scifi", "sci-fi", "28mm", "32mm", "9thage", "the9thage",
    "k47", "konflikt47", "boltaction", "grimdark", "models", "model", "kitbash", "files",
    "free", "historical", "weirdwar", "alternatehistory", "printable", "rpg",
}
TAG_CHIP_STOPWORDS = {
    "stl", "stls", "3dprint", "3dprinting", "3dprintable", "miniature", "miniatures",
    "mini", "minis", "models", "model", "files", "file", "printable", "patreon",
    "myminifactory", "mmf", "kyoushuneko", "kyoushunekominiatures", "free", "resin",
    "wargaming", "wargame", "wargames", "tabletop", "tabltop", "war", "world",
    "group", "high", "of", "the", "and", "for",
}
SHORT_KEEP_TAGS = {"hq", "uk", "us"}

UNIT_TYPE_ORDER = [
    "Heroes & Command",
    "Infantry",
    "Heavy Weapons & Artillery",
    "Cavalry & Mounts",
    "Vehicles & Walkers",
    "Monsters & Creatures",
    "Bits, Heads & Upgrades",
]

# Explicit priority rules run before generic keyword matching to prevent misfires.
UNIT_TYPE_OVERRIDES = [
    (
        "Heroes & Command",
        re.compile(
            r"\b(?:dragon\s+blade\s+master|command\s+group\s*[-–—]\s*dragon\s+blade|"
            r"team\s+lead|araby\s+great\s+sultan)\b",
            re.I,
        ),
    ),
    (
        "Infantry",
        re.compile(r"\b(?:dragon\s+blade\s+warriors?|beast\s+tamers?|sniper)\b", re.I),
    ),
    (
        "Vehicles & Walkers",
        re.compile(r"\bautomaton\b|\barmored\s+vehicle\b(?!.*\b(?:nco|crew)\b)", re.I),
    ),
    (
        "Heavy Weapons & Artillery",
        re.compile(r"\banti[\s-]?(?:tank|mech|aircraft)\b", re.I),
    ),
]

UNIT_TYPE_RULES = [
    (
        "Bits, Heads & Upgrades",
        re.compile(
            r"(?:^\s*heads?\b|\b(?:heads?|helmets?|cat\s+ears|bunny\s+ears|modular\s+kit|"
            r"weapon\s+pack|upgrade\s+pack|bits|bases?)\b)",
            re.I,
        ),
    ),
    (
        "Vehicles & Walkers",
        re.compile(
            r"\b(?:walker|tank|tankette|mech|mecha|apc|carrier|truck|half[\s-]?truck|"
            r"half[\s-]?track|jeep|van|ufo|saucer|gyrocopter|biplane|spaceship|assault\s+pod|"
            r"automaton|monotrack|chariot|panzer\s*1|vickers\s*6|carro|spaa|boat|ship)\b",
            re.I,
        ),
    ),
    (
        "Heavy Weapons & Artillery",
        re.compile(
            r"\b(?:howitzer|artillery|cannon|mortar|hmg|mmg|lmg|machine\s+gun|anti[\s-]?tank|"
            r"anti[\s-]?aircraft|piat|bazooka|rpg|panzerschreck|panzerfaust|flamethrower|"
            r"flamer|tesla\s+rifle|sound\s+cannon|gatling|nuke\s+launcher|"
            r"shredder\s+team|forward\s+observer|cannoneer|field\s+gun|grenade\s+launcher)\b",
            re.I,
        ),
    ),
    (
        "Cavalry & Mounts",
        re.compile(
            r"\b(?:cavalry|mounted|riders?|horse\s+mount|bear\s+mount|rhino\s+mount|"
            r"hussars?|lancers?|pack\s+mule)\b",
            re.I,
        ),
    ),
    (
        "Monsters & Creatures",
        re.compile(
            r"\b(?:dragon|golem|troll|ogre|djinn|jinn|treemen|tree\s+giant|tree\s+revenant|"
            r"hell\s+bats?|vampire\s+bats?|undead\s+wolves|werebat|assault\s+bear|"
            r"mutant\s+synths?|centipede|monster|beast)\b",
            re.I,
        ),
    ),
    (
        "Heroes & Command",
        re.compile(
            r"\b(?:hero|general|admiral|marshal|captain|commander|officer|nco|command\s+group|"
            r"squad\s+leader|leader|queen|king|sultan|daimyo|lady\s+\w+|mistress\s+\w+|"
            r"count\s+\w+|professor|scientist|wizard|mage|magus|druid|witch|necromancer|"
            r"seer|commissar|commisar|brew\s+master|engineer|master\s+assassin|heiress|"
            r"personal\s+maid\s+escort|ambassador|translator|champion|warboss|warlord|"
            r"blamey|kelly|hayha|yamamoto|leroy|shoshin|medic|banner|standard\s+bearer)\b",
            re.I,
        ),
    ),
]

CATEGORY_COMPAT = {
    "WW2": "28mm WW2 & Weird War tabletop wargames (Bolt Action and Konflikt '47 compatible)",
    "Fantasy": "32mm fantasy rank-and-file mass-battle and skirmish tabletop wargames",
    "Sci-Fi": "Grimdark sci-fi tabletop wargames",
    "Historical": "Historical tabletop wargames",
    "Modern Warfare": "Modern skirmish tabletop wargames",
    "Bundles": "Complete monthly STL release bundle for resin 3D printing",
    "Other": "Resin-printable tabletop wargaming miniatures",
}

DND_COMPAT = "32mm fantasy tabletop RPGs compatible with Dungeons and Dragons"
DND_DISCLAIMER = (
    "Dungeons & Dragons is a trademark of Wizards of the Coast. "
    "Kyoushuneko Miniatures is an independent studio, not affiliated with or endorsed by Wizards of the Coast."
)

CATEGORY_SCALE = {
    "WW2": "28mm",
    "Fantasy": "32mm",
}


def classify_unit_type(name, collection=""):
    """Classify a listing into a clean tabletop unit type from its title."""
    col = str(collection or "")
    title = str(name or "")
    if "Bundle Set Collection" in col:
        return "Monthly Release Bundles"
    for label, pattern in UNIT_TYPE_OVERRIDES:
        if pattern.search(title):
            return label
    for label, pattern in UNIT_TYPE_RULES:
        if pattern.search(title):
            return label
    if col.casefold() == "free stl":
        return "Free Sample Miniatures"
    return "Infantry"


def clean_collection_label(collection):
    """Strip internal MMF parenthetical markers for prose while keeping titles readable."""
    label = public_name(collection)
    label = re.sub(r"\s*\((?:9th\s+age\s*/\s*wp)\)\s*", "", label, flags=re.I)
    return " ".join(label.split())


def format_date(iso_str):
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    except ValueError:
        return ""
    return f"{dt.strftime('%b')} {dt.day}, {dt.year}"


def extract_scale(product, raw_desc="", category_override=""):
    """Return (scale_str, is_explicit). Category fallbacks return is_explicit=False."""
    cat = category_override or product.get("category") or ""
    cleaned_desc = DIMENSIONS_RE.sub("", SCALE_DOWN_BOILERPLATE_RE.sub("", raw_desc or ""))

    multi = MULTI_SCALE_RE.search(cleaned_desc)
    if multi:
        scales = list(dict.fromkeys(s.lower() for s in SCALE_RE.findall(multi.group(1))))
        if scales:
            return ", ".join(scales), True

    # WW2 listings with an upstream "Scale: 32mm" typo also state "28mm WW2" in the same text.
    if cat == "WW2":
        desc_scales = {s.lower() for s in SCALE_RE.findall(cleaned_desc)}
        if "28mm" in desc_scales and "32mm" in desc_scales:
            return "28mm", True

    for source in (cleaned_desc, product.get("tags") or "", product.get("name") or ""):
        m = SCALE_RE.search(source)
        if m:
            return m.group(1).lower(), True

    if cat in CATEGORY_SCALE:
        return CATEGORY_SCALE[cat], False
    if re.search(r"weird\s+war|ww2", product.get("name") or "", re.I):
        return "28mm", False
    return "", False


def clean_tags(tags_str, name="", collection=""):
    """Extract up to 4 clean descriptive tags, excluding boilerplate and restricted terms."""
    if not tags_str:
        return []
    seen = set()
    existing_words = set(re.findall(r"[a-z0-9]+", f"{name} {collection}".lower()))
    out = []
    for raw in str(tags_str).split(","):
        t = " ".join(raw.split()).strip("#\\ ")
        if not t or len(t) < 3 or len(t) > 28:
            continue
        if RESTRICTED_COPY.search(t):
            continue
        key = re.sub(r"[^a-z0-9]+", "", t.lower())
        if not key or key in GENERIC_TAGS or key in seen or key in existing_words:
            continue
        seen.add(key)
        out.append(t)
        if len(out) >= 4:
            break
    return out


def extract_display_tags(tags_str, limit=8):
    """Extract up to `limit` clean hobby/theme tags for JSON-LD keywords and visible tag chips."""
    if not tags_str:
        return []
    seen = set()
    out = []
    for raw in str(tags_str).split(","):
        t = " ".join(raw.split()).strip("#\\ ")
        if not t or len(t) > 32:
            continue
        if RESTRICTED_COPY.search(t):
            continue
        key = re.sub(r"[^a-z0-9]+", "", t.lower())
        if not key or key in TAG_CHIP_STOPWORDS or key in seen:
            continue
        if len(key) < 3 and key not in SHORT_KEEP_TAGS:
            continue
        seen.add(key)
        out.append(t)
        if len(out) >= limit:
            break
    return out


def _safe_override_str(override, field, pid):
    val = override.get(field)
    if not isinstance(val, str):
        return ""
    cleaned = " ".join(val.split()).strip()
    if not cleaned:
        return ""
    if RESTRICTED_COPY.search(cleaned):
        print(f"WARNING: skipped restricted override {field!r} for product {pid}", file=sys.stderr)
        return ""
    return cleaned


def _safe_override_body(override, pid):
    raw = override.get("body")
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, list):
        items = raw
    else:
        return []
    out = []
    for item in items:
        if not isinstance(item, str):
            continue
        cleaned = " ".join(item.split()).strip()
        if not cleaned:
            continue
        if RESTRICTED_COPY.search(cleaned):
            print(f"WARNING: skipped restricted override body paragraph for product {pid}", file=sys.stderr)
            return []
        out.append(cleaned)
    return out


def deglue_text(text):
    """Insert missing spaces where MMF tag-stripping joined adjacent lines or list items."""
    text = re.sub(r"(\d\s*mm)(Scale\b)", r"\1 · \2", text)
    text = re.sub(r"(Files)(Supported|Editable|Raw|Pre-?supported)", r"\1, \2", text)

    def _split_camel(match):
        word = match.group(0)
        if word in CAMEL_KEEP or re.match(r"^(?:Mc|Mac)[A-Z]", word):
            return word
        return re.sub(r"([a-z]{2,})([A-Z])", r"\1 \2", word)

    text = re.sub(r"\b[A-Za-z0-9-]*[a-z]{2,}[A-Z][A-Za-z0-9-]*\b", _split_camel, text)
    text = re.sub(r"([A-Z]{2,})([A-Z][a-z]{2,})", r"\1 \2", text)
    text = re.sub(r"([a-z])(\d+\s*×)", r"\1 \2", text)
    text = re.sub(r"\)([A-Z])", r") \1", text)
    return text


def clean_csv_description(raw_desc):
    """Clean an MMF CSV description into safe paragraphs and bullet lists. Returns [] if boilerplate/unsafe."""
    if not raw_desc:
        return []
    text = str(raw_desc).replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").strip()
    text = LEADING_BRAND_PREFIX.sub("", text)
    # Remove MMF studio promo footers, cross-links, divider bars, and raw URLs
    text = re.sub(r"More\s+from\s+the\s+studio\s*:.*$", "", text, flags=re.I | re.S)
    text = re.sub(
        r"Also\s+available\s+as\s+part\s+of\b[^\n]*?(?:https?://\S+|myminifactory\.com/\S+)",
        "",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"Full\s+release\s+with\b[^\n]*?(?:https?://\S+|myminifactory\.com/\S+|:\s*(?=$|\n))",
        "",
        text,
        flags=re.I,
    )
    text = re.sub(r"Disclaimer\s*:\s*>\s*", "", text, flags=re.I)
    text = RAW_URL_RE.sub("", text)
    text = re.sub(r"New\s+releases\s+every\s+month\s*[—–\-|:]?\s*(?=$|\n)", "", text, flags=re.I)
    text = DIVIDER_BAR_RE.sub("\n\n", text)

    flat = " ".join(text.split()).strip(" |-–—:")
    if not flat or len(flat) < 45:
        return []
    if RESTRICTED_COPY.search(flat):
        return []
    # Reject pure scale-down boilerplate repeated across dozens of listings
    without_scale_note = SCALE_DOWN_BOILERPLATE_RE.sub("", flat).strip(" |-–—:.,")
    if len(without_scale_note) < 40:
        return []
    if re.fullmatch(r"(?:single\s+and\s+multipart\s+option\s+available\.?)", flat, re.I):
        return []

    blocks = []
    current_list = []

    def _flush_list():
        nonlocal current_list
        if current_list:
            blocks.append(current_list)
            current_list = []

    def _clean_segment(seg, is_first):
        seg = deglue_text(" ".join(seg.split()).strip(" |-–—:"))
        if is_first:
            seg = re.sub(
                r"^[A-Z0-9' -]{4,70}\|\s*(?:JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\s+20\d{2}\s*\|[^|]+\|\s*[^|]*?(?:STL\s+Miniatures|Miniatures|STL)\s+",
                "",
                seg,
                flags=re.I,
            ).strip()
            seg = re.sub(
                r"^[^|]{3,90}\|[^|]{3,60}\|\s*(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+20\d{2}\s+(?:Fantasy|Sci-?Fi)\s+Release\s+",
                "",
                seg,
                flags=re.I,
            ).strip()
        return seg.strip(" |-–—")

    for raw_block in re.split(r"\n{2,}", text):
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw_block.split("\n")]
        lines = [ln for ln in lines if ln]
        if not lines:
            continue
        para_lines = []
        for ln in lines:
            bullet = BULLET_LINE_RE.match(ln)
            if bullet:
                if para_lines:
                    para_text = " ".join(para_lines)
                    para_lines = []
                    for chunk in SECTION_SPLIT_RE.split(para_text):
                        cleaned = _clean_segment(chunk, is_first=(len(blocks) == 0 and not current_list))
                        if _keep_description_block(cleaned):
                            blocks.append(cleaned)
                item = deglue_text(bullet.group(1).strip(" |-–—"))
                if item:
                    current_list.append(item)
            else:
                _flush_list()
                para_lines.append(ln)
        if para_lines:
            para_text = " ".join(para_lines)
            # Break structured MMF sections (INCLUDED, TABLETOP USE, What's included:) into clean paragraphs
            for chunk in SECTION_SPLIT_RE.split(para_text):
                cleaned = _clean_segment(chunk, is_first=(len(blocks) == 0))
                if _keep_description_block(cleaned):
                    blocks.append(cleaned)
    _flush_list()
    # Drop trailing heading-like labels (ending in ":") if nothing follows them
    while blocks and isinstance(blocks[-1], str) and _strip_bold_markers(blocks[-1]).endswith(":"):
        blocks.pop()
    return blocks[:22]


_BOLD_SPAN_RE = re.compile(r"\*\*(.+?)\*\*")
_MMF_HEADING_LINE_RE = re.compile(
    r"^(?:"
    r"INCLUDED|TABLETOP\s+USE|CONTENTS|PRINTING\s+NOTES|UNIT\s+LORE|COMPATIBILITY|"
    r"FILES?\s+INCLUDED|WHAT'?S\s+INCLUDED|SCALE\s*:.*|"
    r"[A-Z0-9][A-Z0-9'&/\- ]{2,70}(?:\|\s*[^|]+)+|"
    r"[A-Z0-9][A-Z0-9'&/\- ]{4,70}\s*\(\d+\s+MODELS?\)|"
    r".*\bCompatible\s*\|\s*.*\bSTL\b.*"
    r")$",
    re.I,
)


def _strip_bold_markers(text):
    return _BOLD_SPAN_RE.sub(r"\1", str(text or ""))


def _keep_description_block(cleaned):
    plain = _strip_bold_markers(cleaned).strip()
    if not plain:
        return False
    if len(plain) >= 20 or plain.endswith(":"):
        return True
    if "**" in cleaned and len(plain) >= 3:
        return True
    return bool(_MMF_HEADING_LINE_RE.match(plain))


def _format_inline_html(text):
    """HTML-escape text and render **bold** spans as <strong>; auto-bold standalone MMF section headers."""
    s = str(text or "")
    if "**" in s:
        out = []
        pos = 0
        for m in _BOLD_SPAN_RE.finditer(s):
            out.append(escape(s[pos:m.start()]))
            inner = m.group(1).strip()
            if inner:
                out.append(f"<strong>{escape(inner)}</strong>")
            pos = m.end()
        out.append(escape(s[pos:]))
        return "".join(out)
    stripped = s.strip()
    if stripped and _MMF_HEADING_LINE_RE.match(stripped):
        return f"<strong>{escape(stripped)}</strong>"
    return escape(s)


def render_copy_html(blocks):
    parts = []
    for block in blocks:
        if isinstance(block, list):
            items = "".join(f"<li>{_format_inline_html(item)}</li>" for item in block)
            parts.append(f"<ul>{items}</ul>")
        else:
            parts.append(f"<p>{_format_inline_html(block)}</p>")
    return "".join(parts)


def name_segments(name):
    """Split an MMF title on pipes into clean non-empty segments."""
    parts = [" ".join(seg.split()).strip(" -–—") for seg in str(name or "").split("|")]
    return [seg for seg in parts if seg]


def short_product_name(name, include_second=False):
    """Return the pre-pipe product name, optionally joining segment 2 with a dash for disambiguation."""
    parts = name_segments(name)
    if not parts:
        return " ".join(str(name or "").split())
    if include_second and len(parts) >= 2:
        return f"{parts[0]} - {parts[1]}"
    return parts[0]


def trim_label(label, max_len):
    """Shorten an unusually long product label at a word boundary without breaking the sentence."""
    clean = " ".join(str(label or "").split()).strip(" ,;:-–—")
    if len(clean) <= max_len:
        return clean
    cut = clean[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-–—")
    return cut if len(cut) >= 15 else clean[:max_len].rstrip(" ,;:-–—")


def build_meta_description(
    short_name,
    clean_faction,
    category,
    unit_type,
    scale,
    is_dnd=False,
    is_bundle=False,
    is_free=False,
    id_suffix="",
    limit=155,
):
    """Build a complete-sentence, pipe-free meta description that fits within ~155 characters."""
    label = f"{short_name}{id_suffix}"
    scale_prefix = f"{scale} " if scale else ""
    role_lower = unit_type.lower()

    if is_dnd:
        templates = [
            "{label}: 32mm fantasy RPG STL miniature by Kyoushuneko, compatible with Dungeons and Dragons. Ready for resin printing.",
            "{label}: 32mm fantasy RPG STL miniature, compatible with Dungeons and Dragons.",
            "{label}: 32mm STL miniature compatible with Dungeons and Dragons.",
        ]
    elif is_bundle:
        templates = [
            "{label}: complete monthly STL release bundle by Kyoushuneko Miniatures. Ready for home resin 3D printing.",
            "{label}: monthly STL release bundle by Kyoushuneko Miniatures for resin 3D printing.",
            "{label}: monthly 3D-printable STL bundle by Kyoushuneko Miniatures.",
            "{label}: monthly STL bundle by Kyoushuneko.",
        ]
    elif is_free:
        templates = [
            "{label}: free {scale_prefix}resin-printable STL sample by Kyoushuneko Miniatures. Test print detail before building an army.",
            "{label}: free {scale_prefix}resin-printable STL sample by Kyoushuneko Miniatures.",
            "{label}: free resin-printable STL sample by Kyoushuneko.",
        ]
    elif category == "WW2":
        templates = [
            "{label}: {scale_prefix}{role_lower} STL in the {faction} range. Resin-printable, compatible with Bolt Action and Konflikt '47.",
            "{label}: {scale_prefix}{role_lower} STL for {faction}, compatible with Bolt Action and Konflikt '47.",
            "{label}: {scale_prefix}{faction} STL compatible with Bolt Action and Konflikt '47.",
            "{label}: {scale_prefix}WW2 STL compatible with Bolt Action and Konflikt '47.",
        ]
    elif category == "Fantasy":
        templates = [
            "{label}: {scale_prefix}{role_lower} STL in the {faction} fantasy range by Kyoushuneko Miniatures. Ready for resin printing.",
            "{label}: {scale_prefix}{role_lower} STL in the {faction} range by Kyoushuneko Miniatures.",
            "{label}: {scale_prefix}{faction} fantasy STL miniature by Kyoushuneko.",
            "{label}: {scale_prefix}fantasy STL miniature by Kyoushuneko.",
        ]
    elif category == "Sci-Fi":
        templates = [
            "{label}: {scale_prefix}{role_lower} STL in the {faction} grimdark sci-fi range by Kyoushuneko Miniatures.",
            "{label}: {scale_prefix}{role_lower} STL in the {faction} sci-fi range by Kyoushuneko.",
            "{label}: {faction} sci-fi STL miniature by Kyoushuneko.",
            "{label}: grimdark sci-fi STL miniature by Kyoushuneko.",
        ]
    elif category == "Historical":
        templates = [
            "{label}: {scale_prefix}{role_lower} STL in the {faction} historical range by Kyoushuneko Miniatures. Ready for resin printing.",
            "{label}: {scale_prefix}{faction} historical STL miniature by Kyoushuneko Miniatures.",
            "{label}: {faction} historical STL by Kyoushuneko.",
        ]
    elif category == "Modern Warfare":
        templates = [
            "{label}: {scale_prefix}{role_lower} STL in the {faction} range by Kyoushuneko Miniatures. Ready for resin skirmish gaming.",
            "{label}: {faction} skirmish STL miniature by Kyoushuneko Miniatures.",
            "{label}: modern skirmish STL by Kyoushuneko.",
        ]
    else:
        templates = [
            "{label}: {scale_prefix}{role_lower} STL miniature by Kyoushuneko Miniatures. Print-ready files for resin 3D printing.",
            "{label}: {scale_prefix}{role_lower} STL miniature by Kyoushuneko Miniatures.",
            "{label}: 3D-printable STL miniature by Kyoushuneko.",
        ]

    faction_str = clean_faction or category or "Kyoushuneko"
    for tmpl in templates:
        candidate = " ".join(
            tmpl.format(
                label=label,
                scale_prefix=scale_prefix,
                role_lower=role_lower,
                faction=faction_str,
            ).split()
        )
        if len(candidate) <= limit:
            return candidate

    # Last resort for exceptionally long titles: trim only the title portion so the sentence stays complete.
    shortest = templates[-1]
    overhead = len(
        shortest.format(
            label="",
            scale_prefix=scale_prefix,
            role_lower=role_lower,
            faction=faction_str,
        )
    )
    budget = max(20, limit - overhead - len(id_suffix))
    short_label = f"{trim_label(short_name, budget)}{id_suffix}"
    return " ".join(
        shortest.format(
            label=short_label,
            scale_prefix=scale_prefix,
            role_lower=role_lower,
            faction=faction_str,
        ).split()
    )


def build_product_copy(
    product,
    raw_desc,
    faction_name,
    category,
    unit_type,
    scale,
    duplicate=False,
    short_name="",
    id_suffix="",
):
    """Build unit-specific meta description, lead sentence, and body paragraphs from catalog fields."""
    name = public_name(product["name"])
    clean_name = short_name or short_product_name(name)
    clean_faction = clean_collection_label(faction_name)
    is_dnd = clean_faction.casefold() == "dungeons and dragons"
    is_bundle = category == "Bundles" or "Bundle Set Collection" in (faction_name or "")
    is_free = str(product.get("is_free")) == "True" or str(product.get("price") or "") in ("0", "0.00")
    csv_paragraphs = clean_csv_description(raw_desc)
    role_lower = unit_type.lower()
    scale_prefix = f"{scale} " if scale else ""
    effective_id_suffix = id_suffix or (f" ({product_id(product)})" if duplicate else "")

    # Lead summary sentence shown under the H1
    if is_bundle:
        lead = (
            f"Monthly STL release bundle from {STORE_NAME}, collecting the release's "
            f"3D-printable miniatures in one digital download."
        )
    elif is_dnd:
        lead = (
            f"{scale_prefix}3D-printable tabletop fantasy miniature by {STORE_NAME}, "
            f"compatible with Dungeons and Dragons and similar tabletop RPGs."
        )
    elif category == "WW2":
        lead = (
            f"{scale_prefix}3D-printable {role_lower} STL from the {clean_faction or 'WW2'} range, "
            f"designed for tabletop wargames compatible with Bolt Action and Konflikt '47."
        )
    elif category == "Fantasy":
        lead = (
            f"{scale_prefix}3D-printable {role_lower} STL from the {clean_faction or 'Fantasy'} range "
            f"for rank-and-file mass-battle and skirmish fantasy wargaming."
        )
    elif category == "Sci-Fi":
        lead = (
            f"{scale_prefix}3D-printable {role_lower} STL from the {clean_faction or 'Sci-Fi'} range "
            f"for grimdark sci-fi tabletop wargames."
        )
    elif category == "Historical":
        lead = (
            f"{scale_prefix}3D-printable {role_lower} STL from the {clean_faction or 'Historical'} range "
            f"for historical tabletop wargaming."
        )
    elif category == "Modern Warfare":
        lead = (
            f"{scale_prefix}3D-printable {role_lower} STL from the {clean_faction or 'Modern Warfare'} range "
            f"for modern skirmish tabletop games."
        )
    elif is_free:
        lead = (
            f"Free {scale_prefix}resin-printable STL sample from {STORE_NAME} to test print detail and quality."
        )
    else:
        lead = f"{scale_prefix}3D-printable {role_lower} STL miniature by {STORE_NAME}."

    meta_desc = build_meta_description(
        clean_name,
        clean_faction,
        category,
        unit_type,
        scale,
        is_dnd=is_dnd,
        is_bundle=is_bundle,
        is_free=is_free,
        id_suffix=effective_id_suffix,
    )

    if csv_paragraphs:
        body_paragraphs = csv_paragraphs
    else:
        # Factual fallback built strictly from catalog fields — never inventing file contents
        p1_parts = [f"{clean_name}{effective_id_suffix} is a"]
        if is_free:
            p1_parts.append("free")
        if scale:
            p1_parts.append(f"{scale} scale")
        if is_bundle:
            p1_parts.append("3D-printable monthly STL bundle")
        elif is_dnd:
            p1_parts.append("3D-printable fantasy tabletop RPG miniature STL")
        else:
            p1_parts.append(f"3D-printable {role_lower} STL")
        if is_dnd:
            p1_parts.append("compatible with Dungeons and Dragons and similar RPGs")
        elif clean_faction and clean_faction.casefold() != "free stl":
            p1_parts.append(f"in the {clean_faction} range")
        p1_parts.append(f"by {STORE_NAME}.")
        p1 = " ".join(p1_parts)

        compat = DND_COMPAT if is_dnd else CATEGORY_COMPAT.get(category, CATEGORY_COMPAT["Other"])
        extra_tags = clean_tags(product.get("tags"), name=name, collection=clean_faction)
        tag_phrase = (
            f" Tagged for {', '.join(extra_tags)} builds."
            if extra_tags
            else ""
        )
        p2 = (
            f"Supplied as digital STL files for resin 3D printing, built for {compat[0].lower() + compat[1:]}.{tag_phrase}"
        )
        p3 = (
            "Download the STL files on MyMiniFactory, or order physical resin prints through our directory of licensed Merchants."
        )
        body_paragraphs = [p1, p2, p3]

    return meta_desc, lead, body_paragraphs


def gallery_html(images, name):
    if not images:
        return ""
    main_alt = f"{name}, view 1"
    figures = [
        f'<figure class="product-images" data-product-images>'
        f'<img class="product-photo" src="{images[0]}" alt="{escape(main_alt)}" data-product-photo>'
    ]
    if len(images) > 1:
        figures.append('<ul class="product-thumbs" aria-label="Product views">')
        for index, src in enumerate(images, 1):
            alt = escape(f"{name}, view {index}")
            current = ' aria-current="true"' if index == 1 else ""
            figures.append(
                f'<li><a href="{src}"{current} aria-label="{alt}">'
                f'<img src="{src}" alt="" loading="lazy" decoding="async"></a></li>'
            )
        figures.append('</ul><figcaption class="muted" data-view-status aria-live="polite">'
                       f'View 1 of {len(images)}</figcaption>')
    return "".join(figures) + "</figure>"


def store_offer(product):
    currency = str(product.get("currency") or "").upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        return None
    try:
        price = Decimal(product["price"])
    except (InvalidOperation, KeyError):
        return None
    if not price.is_finite() or price < 0:
        return None
    return {
        "@type": "Offer",
        "url": product["url"],
        "price": format(price, "f"),
        "priceCurrency": currency,
        "availability": "https://schema.org/InStock",
    }


def pick_related(product, faction_items, limit=6):
    """Pick up to `limit` sibling units in the same faction, prioritizing shared sub-range tokens."""
    if not faction_items:
        return []
    self_path = product.get("product_path") or ""
    tokens = {
        tok
        for tok in re.findall(r"[a-z0-9]{4,}", public_name(product["name"]).lower())
        if tok not in {"team", "unit", "units", "ww2", "army", "weird", "miniatures", "group", "command"}
    }
    scored = []
    for idx, item in enumerate(faction_items):
        route = item.get("product_path") or ""
        if not route or route == self_path:
            continue
        item_tokens = set(re.findall(r"[a-z0-9]{4,}", public_name(item["name"]).lower()))
        overlap = len(tokens & item_tokens)
        scored.append((-overlap, idx, item))
    scored.sort(key=lambda row: (row[0], row[1]))
    return [row[2] for row in scored[:limit]]


def related_html(related_items, faction_name, faction_slug, faction_total, release_bundle=None):
    if not related_items and not release_bundle:
        return ""
    clean_faction = clean_collection_label(faction_name)
    is_dnd = clean_faction.casefold() == "dungeons and dragons"
    heading = (
        "More Dungeons and Dragons-compatible miniatures"
        if is_dnd
        else (f"More from {clean_faction}" if clean_faction else "More miniatures")
    )
    all_link = ""
    if faction_slug and faction_total:
        link_label = (
            f"View all {faction_total} Dungeons and Dragons-compatible miniatures"
            if is_dnd
            else f"View all {faction_total} miniatures in {clean_faction}"
        )
        all_link = (
            f'<a class="related-all" href="/factions/{escape(faction_slug)}/">'
            f'{escape(link_label)} &rarr;</a>'
        )
    cards = []
    for item in related_items:
        route = item["product_path"]
        item_name = public_name(item["name"])
        img = item.get("image_url") or DEFAULT_IMAGE
        free = str(item.get("is_free")) == "True" or str(item.get("price") or "") in ("0", "0.00", "")
        if free:
            price_el = '<span class="related-card-price free">FREE STL</span>'
        else:
            try:
                price_el = f'<span class="related-card-price">${float(item["price"]):.2f}</span>'
            except (TypeError, ValueError):
                price_el = ""
        cards.append(
            f'<a class="related-card" href="{escape(route)}">'
            f'<img src="{escape(img)}" alt="{escape(item_name)}" loading="lazy" decoding="async">'
            f'<div class="related-card-body">'
            f'<span class="related-card-name">{escape(item_name)}</span>'
            f'{price_el}</div></a>'
        )
    release_html = ""
    if release_bundle and release_bundle.get("product_path"):
        b_name = public_name(release_bundle["name"])
        b_route = release_bundle["product_path"]
        release_html = (
            f'<p class="product-release-note">Looking for a full army drop? '
            f'See the matching monthly bundle: <a href="{escape(b_route)}">{escape(b_name)}</a>.</p>'
        )
    grid_html = f'<div class="related-grid">{"".join(cards)}</div>' if cards else ""
    return (
        f'<section class="product-related" aria-labelledby="more-from-faction">'
        f'<div class="related-head"><h2 id="more-from-faction">{escape(heading)}</h2>{all_link}</div>'
        f'{grid_html}{release_html}</section>'
    )


def product_top_nav_html(path, faction_items, faction_display, clean_faction, category):
    col_slug = re.sub(r"[^a-z0-9]+", "-", (clean_faction or "").lower()).strip("-")
    cat_slug = re.sub(r"[^a-z0-9]+", "-", (category or "").lower()).strip("-")
    if col_slug:
        back_href = f"/gallery/#col={col_slug}"
    elif cat_slug and cat_slug != "other":
        back_href = f"/gallery/#cat={cat_slug}"
    else:
        back_href = "/gallery/"

    back_onclick = (
        "try{var r=new URL(document.referrer);"
        "if(r.origin===location.origin&&!r.pathname.startsWith('/products/')){"
        "event.preventDefault();history.back();}}catch(e){}"
    )
    back_btn = (
        f'<a class="product-nav-btn product-back" href="{escape(back_href)}" '
        f'onclick="{escape(back_onclick)}">&larr; Back</a>'
    )

    pager_html = ""
    seen = set()
    ordered = []
    for item in faction_items or []:
        item_path = item.get("product_path") or ""
        if item_path and item_path not in seen:
            seen.add(item_path)
            ordered.append(item)

    idx = next((i for i, item in enumerate(ordered) if item.get("product_path") == path), None)
    if idx is not None and len(ordered) > 1:
        total = len(ordered)
        label_scope = faction_display or "collection"
        next_item = ordered[(idx + 1) % total]
        next_name = public_name(next_item["name"])
        next_btn = (
            f'<a class="product-nav-btn product-next" href="{escape(next_item["product_path"])}" '
            f'rel="next" title="Next in {escape(label_scope)}: {escape(next_name)}">Next &rarr;</a>'
        )
        prev_btn = ""
        if total >= 3:
            prev_item = ordered[(idx - 1) % total]
            prev_name = public_name(prev_item["name"])
            prev_btn = (
                f'<a class="product-nav-btn product-prev" href="{escape(prev_item["product_path"])}" '
                f'rel="prev" title="Previous in {escape(label_scope)}: {escape(prev_name)}">&larr; Prev</a>'
            )
        pos_html = (
            f'<span class="product-pager-pos" '
            f'aria-label="Miniature {idx + 1} of {total} in {escape(label_scope)}">'
            f'{idx + 1} / {total}</span>'
        )
        pager_html = f'<div class="product-pager">{prev_btn}{pos_html}{next_btn}</div>'

    return f'<nav class="product-top-nav" aria-label="Miniature navigation">{back_btn}{pager_html}</nav>'


def render_product(
    product,
    path,
    site_url,
    images,
    duplicate,
    raw_desc="",
    faction_slug="",
    faction_items=None,
    faction_category="",
    release_bundle=None,
    short_name="",
    id_suffix="",
    extra_factions=None,
    navigation="",
    override=None,
):
    override = override if isinstance(override, dict) else {}
    pid = product_id(product)
    name = public_name(product["name"])
    collection = public_name(product.get("collection"))
    clean_faction = clean_collection_label(collection)
    is_dnd = clean_faction.casefold() == "dungeons and dragons"
    category = faction_category or product.get("category") or "Other"
    unit_type = _safe_override_str(override, "unit_type", pid) or classify_unit_type(name, collection)
    ov_scale = _safe_override_str(override, "scale", pid)
    if ov_scale:
        scale, scale_explicit = ov_scale, True
    else:
        scale, scale_explicit = extract_scale(product, raw_desc, category_override=category)
    pub_date = format_date(product.get("published_at"))

    effective_tags = (
        sanitize_tags(override["tags"])
        if "tags" in override and override["tags"]
        else sanitize_tags(product.get("tags", ""))
    )
    product_for_copy = {**product, "tags": effective_tags} if effective_tags != product.get("tags", "") else product

    qualifier = f" · {pid}" if duplicate else ""
    title = _safe_override_str(override, "title", pid) or f"{name}{qualifier} | {STORE_NAME} STL"
    description, lead, body_paragraphs = build_product_copy(
        product_for_copy,
        raw_desc,
        collection,
        category,
        unit_type,
        scale,
        duplicate=duplicate,
        short_name=short_name,
        id_suffix=id_suffix,
    )
    description = _safe_override_str(override, "description", pid) or description
    lead = _safe_override_str(override, "lead", pid) or lead
    ov_body = _safe_override_body(override, pid)
    if ov_body:
        body_paragraphs = ov_body
    display_tags = extract_display_tags(effective_tags, limit=8)
    canonical = site_url + path
    social = site_url + (images[0] if images else DEFAULT_IMAGE)

    faction_display = (
        "Dungeons and Dragons-compatible fantasy collection"
        if is_dnd
        else clean_faction
    )
    schema_category = f"{category} > {faction_display}" if faction_display and category else (faction_display or category)
    additional_props = [{"@type": "PropertyValue", "name": "Format", "value": "STL"}]
    if faction_display:
        additional_props.append({"@type": "PropertyValue", "name": "Faction", "value": faction_display})
    if scale:
        additional_props.append({"@type": "PropertyValue", "name": "Scale", "value": scale})
    if unit_type:
        additional_props.append({"@type": "PropertyValue", "name": "Unit Type", "value": unit_type})

    product_ld = {
        "@type": "Product",
        "name": name,
        "description": description,
        "url": canonical,
        "sku": product_id(product),
        "category": schema_category,
        "brand": {"@type": "Brand", "name": STORE_NAME},
        "additionalProperty": additional_props,
    }
    if display_tags:
        product_ld["keywords"] = ", ".join(display_tags)
    if images:
        product_ld["image"] = [site_url + image for image in images]
    offer = store_offer(product)
    if offer:
        product_ld["offers"] = offer

    crumb_items = [
        {"@type": "ListItem", "position": 1, "name": "Gallery", "item": f"{site_url}/gallery/"},
    ]
    if faction_slug and faction_display:
        crumb_items.append(
            {
                "@type": "ListItem",
                "position": 2,
                "name": faction_display,
                "item": f"{site_url}/factions/{faction_slug}/",
            }
        )
        crumb_items.append({"@type": "ListItem", "position": 3, "name": name, "item": canonical})
    else:
        crumb_items.append({"@type": "ListItem", "position": 2, "name": name, "item": canonical})

    jsonld_graph = {
        "@context": "https://schema.org",
        "@graph": [
            product_ld,
            {"@type": "BreadcrumbList", "itemListElement": crumb_items},
        ],
    }

    price_html = ""
    if offer:
        amount = Decimal(offer["price"])
        label = "Free STL download" if amount == 0 else f"{offer['priceCurrency']} {amount:.2f}"
        price_html = f'<p class="product-price">{escape(label)}</p>'

    jsonld = json.dumps(jsonld_graph, ensure_ascii=False).replace("<", "\\u003c")

    if faction_slug and faction_display:
        collection_html = (
            f'<a class="product-faction-link" href="/factions/{escape(faction_slug)}/">'
            f'{escape(faction_display)}</a>'
        )
        crumbs_html = (
            f'<a href="/gallery/">Gallery</a> / '
            f'<a href="/factions/{escape(faction_slug)}/">{escape(faction_display)}</a> / '
            f'<span aria-current="page">{escape(name)}</span>'
        )
    else:
        collection_html = f'<p class="muted">{escape(faction_display)}</p>' if faction_display else ""
        crumbs_html = f'<a href="/gallery/">Gallery</a> / <span aria-current="page">{escape(name)}</span>'

    disclaimer_html = (
        f'\n      <p class="muted"><small>{escape(DND_DISCLAIMER)}</small></p>'
        if is_dnd
        else ""
    )

    gallery = gallery_html(images, name)
    layout = ' class="product-layout"' if gallery else ""
    gallery_script = '<script src="/assets/product.js" defer></script>' if len(images) > 1 else ""
    heading = escape(name)

    about_heading = "About this bundle" if category == "Bundles" else "About this miniature"
    copy_html = render_copy_html(body_paragraphs)
    tags_html = ""
    if display_tags:
        tag_links = "".join(
            f'<a class="product-tag" href="/gallery/?q={quote_plus(tag)}" rel="nofollow">{escape(tag)}</a>'
            for tag in display_tags
        )
        tags_html = (
            f'\n      <nav class="product-tags" aria-label="Related tags">'
            f'<span class="product-tags-label">Tags</span>{tag_links}</nav>'
        )

    compat = DND_COMPAT if is_dnd else CATEGORY_COMPAT.get(category, CATEGORY_COMPAT["Other"])
    spec_rows = []
    if faction_slug and faction_display:
        spec_rows.append(
            ("Faction", f'<a href="/factions/{escape(faction_slug)}/">{escape(faction_display)}</a>')
        )
    elif faction_display:
        spec_rows.append(("Faction", escape(faction_display)))
    also_links = []
    for extra_col, extra_slug in (extra_factions or []):
        extra_clean = clean_collection_label(extra_col)
        if extra_slug == "free-stl":
            extra_label = "Free STL samples"
        elif extra_clean.casefold() == "dungeons and dragons":
            extra_label = "Dungeons and Dragons-compatible fantasy"
        else:
            extra_label = extra_clean
        also_links.append(f'<a href="/factions/{escape(extra_slug)}/">{escape(extra_label)}</a>')
    if also_links:
        spec_rows.append(("Also in", ", ".join(also_links)))
    if category:
        spec_rows.append(("Category", escape(category)))
    if unit_type:
        spec_rows.append(("Unit type", escape(unit_type)))
    if scale:
        scale_label = escape(scale) if scale_explicit else f"{escape(scale)} (range standard)"
        spec_rows.append(("Scale", scale_label))
    spec_rows.append(("File format", "STL digital download (resin 3D printing)"))
    spec_rows.append(("Tabletop use", escape(compat)))
    if pub_date:
        spec_rows.append(("Released", escape(pub_date)))
    spec_rows.append(
        ("Physical prints", '<a href="/where-to-buy/">Order from licensed Merchants</a>')
    )
    specs_html = "".join(
        f'<div class="spec-row"><dt>{escape(k)}</dt><dd>{v}</dd></div>' for k, v in spec_rows
    )

    related_items = pick_related(product, faction_items or [], limit=6)
    bundle_for_product = (
        release_bundle
        if release_bundle and release_bundle.get("product_path") != path
        else None
    )
    related_section = related_html(
        related_items,
        collection,
        faction_slug,
        len(faction_items or []),
        release_bundle=bundle_for_product,
    )

    gallery_col = product.get("gallery_collection") or clean_faction
    top_nav_html = product_top_nav_html(path, faction_items, faction_display, gallery_col, category)

    return f"""<!doctype html>
<!-- Generated by scripts/build_products.py -->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(description)}">
<link rel="canonical" href="{escape(canonical)}">
<meta property="og:type" content="product">
<meta property="og:site_name" content="{STORE_NAME}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(description)}">
<meta property="og:url" content="{escape(canonical)}">
<meta property="og:image" content="{escape(social)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{escape(title)}">
<meta name="twitter:description" content="{escape(description)}">
<meta name="twitter:image" content="{escape(social)}">
<link rel="icon" href="/favicon.ico">
<link rel="stylesheet" href="/assets/site.css?v=27">
{HEADER_CSS}
<link rel="stylesheet" href="/assets/product.css?v=6">
<link rel="stylesheet" href="/assets/privacy.css?v=4">
<script src="/assets/privacy.js?v=2" defer></script>
{gallery_script}
<script type="application/ld+json">{jsonld}</script>
</head>
<body>
{header_html(path)}
<main class="wrap product-page">
  {top_nav_html}
  <nav class="product-crumbs" aria-label="Breadcrumb">{crumbs_html}</nav>
  <div{layout}>
    <header class="product-details">
      {collection_html}
      <h1>{heading}</h1>
      <p class="product-lead">{escape(lead)}</p>
      {price_html}
      <div class="btns">
        <a class="btn btn-red" href="{escape(product["url"])}" rel="noopener">Get STL</a>
        <a class="btn" href="/where-to-buy/">Get Physical Print</a>
      </div>{disclaimer_html}
    </header>
    {gallery}
  </div>
  <section class="product-about" aria-labelledby="about-heading">
    <div class="product-copy">
      <h2 id="about-heading">{escape(about_heading)}</h2>
      {copy_html}{tags_html}
    </div>
    <aside class="product-specs" aria-label="Miniature specifications">
      <h3>Key details</h3>
      <dl>{specs_html}</dl>
    </aside>
  </section>
  {related_section}
</main>
<footer class="site-footer product-footer">
  <nav class="legal-links" aria-label="Legal">
    <a href="/privacy-policy/">Privacy Policy</a>
    <a href="/cookie-policy/">Cookie Policy</a>
    <a href="/legal-notice/">Legal Notice</a>
    <a href="/cookie-policy/#cookie-settings" data-cookie-settings>Cookie Settings</a>
  </nav>
</footer>
</body>
</html>
"""


def build_product_pages(
    products,
    root,
    site_url,
    descriptions_by_url=None,
    faction_meta=None,
    product_factions=None,
    navigation=None,
    seo_overrides=None,
):
    manifest = media_manifest(root)
    descriptions_by_url = descriptions_by_url or {}
    faction_meta = faction_meta or {}
    product_factions = product_factions or {}
    seo_overrides = seo_overrides or {}
    valid = [(p, p["product_path"]) for p in products]
    names = Counter(public_name(p["name"]).casefold() for p, route in valid if route)

    # Disambiguate pre-pipe names that collide within the same collection (e.g. "Chinese Cathay | War Chariot").
    base_keys = Counter(
        (short_product_name(public_name(p["name"])).casefold(), clean_collection_label(p.get("collection")).casefold())
        for p, route in valid
        if route
    )
    resolved_short = {}
    for p, route in valid:
        if not route or route in resolved_short:
            continue
        pname = public_name(p["name"])
        col_key = clean_collection_label(p.get("collection")).casefold()
        base = short_product_name(pname, include_second=False)
        if base_keys[(base.casefold(), col_key)] > 1:
            base = short_product_name(pname, include_second=True)
        resolved_short[route] = base

    # Check if any (resolved_short, collection) still collides; if so, append product ID in meta description.
    final_keys = Counter(
        (resolved_short[route].casefold(), clean_collection_label(p.get("collection")).casefold())
        for p, route in valid
        if route and route in resolved_short
    )

    routes = {}
    for product, route in valid:
        if not route or route in routes:
            continue
        file = root / route.strip("/") / "index.html"
        file.parent.mkdir(parents=True, exist_ok=True)
        name = public_name(product["name"]).casefold()
        col = product.get("collection") or ""
        col_key = clean_collection_label(col).casefold()
        fmeta = faction_meta.get(col, {})
        short_nm = resolved_short[route]
        need_id = names[name] > 1 or final_keys[(short_nm.casefold(), col_key)] > 1
        id_suffix = f" ({product_id(product)})" if need_id else ""
        extra_factions = [
            (extra_col, faction_meta[extra_col]["slug"])
            for extra_col in product_factions.get(product.get("url", ""), [])
            if extra_col != col and extra_col in faction_meta
        ]
        page = render_product(
            product,
            route,
            site_url,
            local_images(product, root, manifest),
            names[name] > 1,
            raw_desc=descriptions_by_url.get(product.get("url", ""), ""),
            faction_slug=fmeta.get("slug", ""),
            faction_items=fmeta.get("items"),
            faction_category=fmeta.get("category", ""),
            release_bundle=fmeta.get("latest_bundle"),
            short_name=short_nm,
            id_suffix=id_suffix,
            extra_factions=extra_factions,
            navigation=navigation(product) if navigation else "",
            override=seo_overrides.get(product_id(product)),
        )
        if not file.is_file() or file.read_text(encoding="utf-8") != page:
            file.write_text(page, encoding="utf-8", newline="\n")
        raw_date = str(product.get("published_at") or "").strip()[:10]
        lastmod = raw_date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date) else ""
        routes[route] = lastmod

    # Remove only obsolete files generated by this builder. Keep unrelated paths intact.
    for index in (root / "products").glob("*/index.html"):
        route = "/" + index.parent.relative_to(root).as_posix() + "/"
        if route not in routes and '<!-- Generated by scripts/build_products.py -->' in index.read_text(encoding="utf-8"):
            index.unlink()
    return [(site_url + route, routes[route]) for route in sorted(routes)]
