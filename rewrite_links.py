"""
Post-process saved HTML files:
  - Rewrite absolute courses.fit.cvut.cz URLs to relative local paths
  - Strip <svg>...</svg> blocks

Run once after crawling:
    python3 rewrite_links.py
Then serve:
    python3 -m http.server 8080 --directory output
    open http://localhost:8080
"""

import os
import re
from pathlib import Path
from urllib.parse import urlparse

OUTPUT_DIR = Path("output")
BASE_HOST = "courses.fit.cvut.cz"

SVG_RE = re.compile(r'<svg[\s\S]*?</svg>', re.IGNORECASE)
LINK_RE = re.compile(r'(href|src)="(https?://' + re.escape(BASE_HOST) + r'[^"]*)"')


def build_url_map() -> dict[str, Path]:
    """Map URL path → local file for every saved page and download."""
    url_map: dict[str, Path] = {}
    for local_file in OUTPUT_DIR.rglob("*"):
        if not local_file.is_file():
            continue
        rel = local_file.relative_to(OUTPUT_DIR)
        parts = list(rel.parts)
        if parts[-1] == "index.html":
            url_path = "/" + "/".join(parts[:-1]) + "/"
            url_map[url_path] = local_file
            url_map[url_path.rstrip("/")] = local_file
        else:
            url_path = "/" + "/".join(parts)
            url_map[url_path] = local_file
    return url_map


def process_file(html_file: Path, url_map: dict[str, Path]) -> bool:
    content = html_file.read_text(encoding="utf-8", errors="replace")

    # Strip SVGs
    new_content = SVG_RE.sub('', content)

    # Rewrite absolute links to relative local paths
    def replacer(m: re.Match) -> str:
        attr, url = m.group(1), m.group(2)
        parsed = urlparse(url)
        path = parsed.path.rstrip("/") or "/"
        target = url_map.get(path + "/") or url_map.get(path)
        if not target:
            return m.group(0)
        return f'{attr}="{os.path.relpath(target, html_file.parent)}"'

    new_content = LINK_RE.sub(replacer, new_content)

    if new_content != content:
        html_file.write_text(new_content, encoding="utf-8")
        return True
    return False


def main() -> None:
    url_map = build_url_map()
    print(f"Indexed {len(url_map)} local files across {OUTPUT_DIR}/")

    changed = 0
    for html_file in sorted(OUTPUT_DIR.rglob("*.html")):
        if process_file(html_file, url_map):
            print(f"  processed: {html_file}")
            changed += 1

    print(f"\nDone. Processed {changed} files.")
    print(f"\nTo browse:\n  python3 -m http.server 8080 --directory output")
    print(f"  open http://localhost:8080")


if __name__ == "__main__":
    main()
