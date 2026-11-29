"""Keep the regional photo navigation in regenerated pages."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHOTO_PARTS = {
    "/discover/": "parts/guide-photo-city-34497.html",
    "/discover/tea-and-farm-products/": "parts/guide-photo-commons-32876301.html",
    "/": "parts/photo-finder.html"
}


def with_guide_photo(href, html):
    part = PHOTO_PARTS.get(href)
    if not part:
        return html
    home = href == "/"
    marker = 'class="local-finder"' if home else 'class="guide-photo"'
    if marker in html:
        return html
    start = html.index("<main")
    closing_tag = "</section>" if home else "</h1>"
    end = html.index(closing_tag, start) + len(closing_tag)
    fragment = (ROOT / part).read_text(encoding="utf-8").strip()
    return html[:end] + "\n" + fragment + "\n" + html[end:]
