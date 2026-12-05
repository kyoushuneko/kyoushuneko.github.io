"""
The one site header, shared by every page on kyoushuneko.com.

Change the menu here and every page picks it up on the next build:
  - build_pages.py  -> home, merchants, join, FAQ, sellers, commissions, 404
                       (and it re-syncs the header inside gallery/index.html)
  - build_seo.py    -> /factions/ and every faction page

Styling lives in /assets/header.css, which every page loads.
"""
import html
import re

NAV = [("/", "Home"), ("/gallery/", "Gallery"), ("/factions/", "Factions"), ("/merchants/", "Merchants"),
       ("/where-to-buy/", "Authorized sellers"), ("/faq/", "FAQ")]
JOIN = "/join/"

HEADER_CSS = '<link rel="stylesheet" href="/assets/header.css?v=5">'

START, END = "<!-- site-header -->", "<!-- /site-header -->"


def _current(href, path):
    """Mark a menu item active on its own page and on pages inside its section."""
    if href == path or (href != "/" and path.startswith(href)):
        return ' aria-current="page"'
    return ""


def header_html(path="/"):
    links = "".join(f'<a href="{href}"{_current(href, path)}>{html.escape(label)}</a>'
                    for href, label in NAV)
    join = f'<a class="nav-join" href="{JOIN}"{_current(JOIN, path)}>Join</a>'
    return f"""{START}
<header class="site-header">
  <div class="sh-wrap">
    <a class="brand" href="/"><img src="/Transparent-Black-Bg-Logo-Horizontal.png" alt="Kyoushuneko Miniatures home" width="160" height="40"></a>
    <button class="menu-btn" aria-expanded="false" aria-controls="nav" onclick="var n=document.getElementById('nav');var o=n.classList.toggle('open');this.setAttribute('aria-expanded',o)">Menu</button>
    <nav class="nav" id="nav" aria-label="Main">{links}{join}</nav>
  </div>
</header>
{END}"""


def sync_header(page: str, path: str) -> str:
    """Replace the marked header block in an existing page (used for the gallery)."""
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if not pattern.search(page):
        raise ValueError("site-header markers not found")
    return pattern.sub(lambda _: header_html(path), page, count=1)
