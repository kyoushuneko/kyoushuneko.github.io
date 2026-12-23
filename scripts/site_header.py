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

NAV = [("/", "Home"), ("/gallery/", "Gallery"), ("/factions/", "Factions"), ("/blog/", "Blog"),
       ("/merchants/", "Merchants"), ("/where-to-buy/", "Physical prints"), ("/faq/", "FAQ")]
JOIN = "/join/"

HEADER_CSS = '<link rel="stylesheet" href="/assets/header.css?v=9">'

START, END = "<!-- site-header -->", "<!-- /site-header -->"

THEME_SCRIPT = (
    "<script>(function(){function a(m){var d=m==='dark';"
    "document.documentElement.setAttribute('data-theme',d?'dark':'light');"
    "var b=document.getElementById('kyouThemeBtn');"
    "if(b){b.textContent=d?'\\u2600':'\\u263E';b.title=d?'Switch to Day mode':'Switch to Night mode';b.setAttribute('aria-label',b.title);}"
    "try{localStorage.setItem('kyou_theme',d?'dark':'light');}catch(e){}}"
    "window.__kyouToggleTheme=function(){a(document.documentElement.getAttribute('data-theme')==='dark'?'light':'dark');};"
    "var s='light';try{s=localStorage.getItem('kyou_theme')||'light';}catch(e){}a(s);})();</script>"
)


def _current(href, path):
    """Mark a menu item active on its own page and on pages inside its section."""
    if href == path or (href != "/" and path.startswith(href)):
        return ' aria-current="page"'
    return ""


def header_html(path="/"):
    links = "".join(f'<a href="{href}"{_current(href, path)}>{html.escape(label)}</a>'
                    for href, label in NAV)
    join = f'<a class="nav-join" href="{JOIN}"{_current(JOIN, path)}>Join</a>'
    theme_btn = '<button type="button" id="kyouThemeBtn" class="theme-toggle-btn" onclick="window.__kyouToggleTheme()" title="Switch to Night mode" aria-label="Switch to Night mode">&#9790;</button>'
    return f"""{START}
<header class="site-header">
  <div class="sh-wrap">
    <a class="brand" href="/"><img src="/Transparent-Black-Bg-Logo-Horizontal.png" alt="Kyoushuneko Miniatures home" width="160" height="40"></a>
    <button class="menu-btn" aria-expanded="false" aria-controls="nav" onclick="var n=document.getElementById('nav');var o=n.classList.toggle('open');this.setAttribute('aria-expanded',o)">Menu</button>
    <nav class="nav" id="nav" aria-label="Main">{links}{join}{theme_btn}</nav>
  </div>
</header>
{THEME_SCRIPT}
{END}"""


def sync_header(page: str, path: str) -> str:
    """Replace the marked header block in an existing page (used for the gallery)."""
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if not pattern.search(page):
        raise ValueError("site-header markers not found")
    return pattern.sub(lambda _: header_html(path), page, count=1)
