"""Cache public image assets returned by the official MMF catalogue API."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
import time
from urllib.parse import urlsplit

from PIL import Image, ImageOps, UnidentifiedImageError
import requests

from product_catalog import MAX_PRODUCT_IMAGES, product_id, product_path

ASSET_HOST = "assets.myminifactory.com"
MAX_WIDTH = 900
QUALITY = 78
MAX_IMAGE_BYTES = 80_000
MAX_CACHE_BYTES = 650_000_000
MAX_SOURCE_BYTES = 15_000_000
MAX_SOURCE_PIXELS = 25_000_000
MAX_DOWNLOADS = 500
CACHE_SECONDS = 8 * 60


def asset_url(value):
    if not isinstance(value, str) or not value:
        return ""
    url = urlsplit(value)
    if url.scheme == "https" and url.netloc == ASSET_HOST and url.path.startswith("/object-images/"):
        return url._replace(query="", fragment="").geturl()
    return ""


def gallery_urls(obj, variants=("standard", "original", "thumbnail")):
    images = obj.get("images") or []
    if isinstance(images, dict):
        images = images.get("items") or []
    if not isinstance(images, list):
        return []
    urls = []
    for image in sorted((i for i in images if isinstance(i, dict)),
                        key=lambda i: not i.get("is_primary")):
        for size in variants:
            variant = image.get(size) or {}
            url = asset_url(variant.get("url")) if isinstance(variant, dict) else ""
            if url:
                urls.append(url)
                break
    return list(dict.fromkeys(urls))


def webp_bytes(source):
    with Image.open(BytesIO(source)) as opened:
        if opened.width * opened.height > MAX_SOURCE_PIXELS:
            raise ValueError("Image is larger than the decode limit")
        rotated = ImageOps.exif_transpose(opened)
        image = rotated.convert("RGBA" if "A" in rotated.getbands() or "transparency" in rotated.info else "RGB")
    for size, quality in ((MAX_WIDTH, QUALITY), (760, QUALITY), (640, QUALITY), (520, 72), (420, 65)):
        image.thumbnail((size, size), Image.Resampling.LANCZOS)
        result = BytesIO()
        image.save(result, "WEBP", quality=quality, method=4)
        if result.tell() <= MAX_IMAGE_BYTES:
            return result.getvalue()
    raise ValueError("Could not encode within the per-image limit")


def download_image(session, url, deadline):
    source = bytearray()
    # Public CDN requests do not carry the API key or follow redirects.
    with session.get(url, stream=True, timeout=(5, 12), allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError(f"CDN HTTP {response.status_code}")
        for chunk in response.iter_content(64 * 1024):
            source.extend(chunk)
            if len(source) > MAX_SOURCE_BYTES or time.monotonic() >= deadline:
                raise ValueError("CDN download exceeded the size or time limit")
    return webp_bytes(source)


def cache_images(rows, root, session):
    """Reuse existing files and give each listing a cover before backfilling extras."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    candidates = {}
    for row in sorted(rows, key=lambda row: row["published_at"], reverse=True):
        if str(row.get("status") or "approved").lower() != "approved" or not product_path(row):
            continue
        urls = [asset_url(url) for url in json.loads(row["image_urls"])]
        urls = list(dict.fromkeys(url for url in urls if url))
        candidates[product_id(row)] = [
            (url, hashlib.sha256(url.encode()).hexdigest()[:20] + ".webp")
            for url in urls[:MAX_PRODUCT_IMAGES]
        ]

    existing = {p for p in root.glob("*/*.webp") if p.is_file()}
    total_bytes = sum(p.stat().st_size for p in existing)
    count = len(existing)
    deadline = time.monotonic() + CACHE_SECONDS
    attempts = failed = 0
    for position in range(MAX_PRODUCT_IMAGES):
        for object_id, images in candidates.items():
            if position >= len(images):
                continue
            url, filename = images[position]
            target = root / object_id / filename
            if target in existing or attempts >= MAX_DOWNLOADS or time.monotonic() >= deadline:
                continue
            if total_bytes >= MAX_CACHE_BYTES:
                break
            attempts += 1
            try:
                payload = download_image(session, url, deadline)
            except (requests.RequestException, OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
                failed += 1
                continue
            if total_bytes + len(payload) > MAX_CACHE_BYTES:
                continue
            target.parent.mkdir(exist_ok=True)
            temporary = target.with_suffix(".tmp")
            temporary.write_bytes(payload)
            temporary.replace(target)
            existing.add(target)
            total_bytes += len(payload)
            count += 1

    manifest = {
        object_id: [filename for _, filename in images if root / object_id / filename in existing]
        for object_id, images in sorted(candidates.items())
    }
    manifest = {object_id: files for object_id, files in manifest.items() if files}
    pending = sum(len(images) for images in candidates.values()) - sum(map(len, manifest.values()))
    manifest_path = root / "manifest.json"
    temporary = manifest_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, separators=(",", ":")) + "\n", encoding="utf-8")
    temporary.replace(manifest_path)
    print(f"Product image cache: {count:,} WebP files, {total_bytes / 1_000_000:.2f} MB "
          f"({attempts:,} downloads attempted, {failed:,} failed, {pending:,} pending)")
    return count, total_bytes
