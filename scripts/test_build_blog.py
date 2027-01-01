"""Unit tests for scripts/build_blog.py (runs in an isolated temp directory)."""
import json
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET

import build_blog


def _sample_data():
    posts = []
    for i in range(1, 13):
        posts.append({
            "slug": f"sample-guide-{i:02d}",
            "type": "post",
            "status": "published",
            "title": f"Sample Weird War Guide {i}",
            "summary": f"Short intro for guide {i}.",
            "category": "Guides" if i % 2 else "Studio news",
            "published_at": f"2026-12-{i:02d}",
            "cover_image": "/assets/blog/sample.webp",
            "body_markdown": "## Overview\n\nA quick tabletop guide.\n\n- Point one\n- Point two\n\n![Mini](/assets/blog/detail.webp)",
            "has_affiliate_links": i == 12,
            "related_factions": ["ww2-german-army"],
            "related_products": ["/products/sample-unit/"],
        })
    # Draft & hidden posts must never be published
    posts.append({
        "slug": "secret-draft",
        "type": "post",
        "status": "draft",
        "title": "Secret Draft",
        "category": "Guides",
        "published_at": "2026-12-20",
        "body_markdown": "Do not publish.",
    })
    posts.append({
        "slug": "hidden-post",
        "type": "post",
        "status": "hidden",
        "title": "Hidden Post",
        "category": "Community",
        "published_at": "2026-12-21",
        "body_markdown": "Hidden.",
    })
    # Monthly releases across two years
    posts.extend([
        {
            "slug": "2026-12",
            "type": "release",
            "status": "published",
            "title": "December 2026 Release: Winter Weird War",
            "summary": "Full December 2026 STL lineup.",
            "published_at": "2026-12-01",
            "body_markdown": "## Included units\n\n- Squad A\n- Walker B",
            "related_factions": ["ww2-finland"],
        },
        {
            "slug": "2025-11",
            "type": "release",
            "status": "published",
            "title": "November 2025 Release: Samurai Regiments",
            "summary": "November 2025 Fantasy STL lineup.",
            "published_at": "2025-11-01",
            "body_markdown": "New 32mm regiments.",
        },
    ])
    return {"version": 1, "categories": build_blog.CATEGORIES, "posts": posts}


def run_tests():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "data").mkdir()
        (tmp / "data" / "blog_posts.json").write_text(
            json.dumps(_sample_data(), indent=2), encoding="utf-8"
        )

        stats = build_blog.build_blog(tmp)
        assert stats == {"posts": 12, "releases": 2, "blog_pages": 2}, stats

        # Pagination: 10 on page 1, 2 on page 2
        p1 = (tmp / "blog" / "index.html").read_text(encoding="utf-8")
        p2 = (tmp / "blog" / "page" / "2" / "index.html").read_text(encoding="utf-8")
        assert "/blog/page/2/" in p1
        assert "/assets/privacy.css" in p1
        assert "Sample Weird War Guide 12" in p1
        assert "Sample Weird War Guide 2" in p2
        assert "Secret Draft" not in p1 and "Hidden Post" not in p1
        assert not (tmp / "blog" / "secret-draft").exists()
        assert not (tmp / "blog" / "hidden-post").exists()

        # Single post checks: canonical, BlogPosting JSON-LD, affiliate disclosure, lazy images, Tribes URL
        post12 = (tmp / "blog" / "sample-guide-12" / "index.html").read_text(encoding="utf-8")
        assert '<link rel="canonical" href="https://www.kyoushuneko.com/blog/sample-guide-12/">' in post12
        assert '"@type": "BlogPosting"' in post12
        assert "affiliate-disclosure" in post12
        assert 'loading="lazy"' in post12
        assert "/factions/ww2-german-army/" in post12
        assert "/blog/sample-guide-11/" in post12
        assert "https://www.myminifactory.com/profile/kyoushuneko/tribe" in post12

        # Post without affiliate links must not show disclosure
        post11 = (tmp / "blog" / "sample-guide-11" / "index.html").read_text(encoding="utf-8")
        assert "affiliate-disclosure" not in post11

        # Releases grouped by year
        rel_idx = (tmp / "releases" / "index.html").read_text(encoding="utf-8")
        assert "<h2>2026</h2>" in rel_idx and "<h2>2025</h2>" in rel_idx
        assert "/releases/2026-12/" in rel_idx
        rel_page = (tmp / "releases" / "2026-12" / "index.html").read_text(encoding="utf-8")
        assert '<link rel="canonical" href="https://www.kyoushuneko.com/releases/2026-12/">' in rel_page

        # Valid RSS XML
        rss_text = (tmp / "blog" / "rss.xml").read_text(encoding="utf-8")
        root = ET.fromstring(rss_text)
        items = root.findall("./channel/item")
        assert len(items) == 14, len(items)

        # Sitemap routes
        routes = [r for r, _ in build_blog.get_blog_sitemap_routes(tmp)]
        assert "/blog/" in routes and "/releases/" in routes
        assert "/blog/sample-guide-12/" in routes and "/releases/2026-12/" in routes
        assert "/blog/secret-draft/" not in routes

        # Guardrail check rejects banned competitor IP names
        bad = {
            "version": 1,
            "posts": [{
                "slug": "bad-post",
                "type": "post",
                "status": "published",
                "title": "Test Warhammer Guide",
                "published_at": "2026-12-23",
                "body_markdown": "Body",
            }],
        }
        (tmp / "data" / "blog_posts.json").write_text(json.dumps(bad), encoding="utf-8")
        try:
            build_blog.build_blog(tmp)
            raise AssertionError("Expected banned-term guardrail to fail")
        except ValueError as err:
            assert "Warhammer" in str(err)

    print("All build_blog.py tests passed.")


if __name__ == "__main__":
    run_tests()
