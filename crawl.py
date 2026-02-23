"""
FIT CVUT Courses Crawler
Crawls courses.fit.cvut.cz, handles SSO login, saves HTML pages and files.
"""

import os
import re
from collections import deque
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlparse, urldefrag

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, Page

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────
COURSES = ["NI-PDP", "NI-MPI", "NI-VSM", "NI-KOP", "NI-AM1", "NI-AM2", "NI-DDW", "NI-VCC", "NI-SWE", "NI-PDB"]   # ← edit this list
BASE_URL = "https://courses.fit.cvut.cz"
OUTPUT_DIR = Path("output")
DOWNLOAD_EXTENSIONS = {
    ".pdf", ".zip", ".tar", ".gz", ".xlsx", ".docx", ".pptx",
    ".tex", ".py", ".c", ".cpp", ".h", ".java", ".sh", ".txt",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".mp4", ".mp3",
}
AUTH_HOST = "auth.fit.cvut.cz"
# ─────────────────────────────────────────────────────────────────────────────


def normalize_url(url: str) -> str:
    """Strip fragment and normalize trailing slash for dedup."""
    url, _ = urldefrag(url)
    parsed = urlparse(url)
    path = parsed.path.rstrip("/") or "/"
    return parsed._replace(path=path, query=parsed.query).geturl()


def is_downloadable(url: str) -> bool:
    path = urlparse(url).path
    return Path(path).suffix.lower() in DOWNLOAD_EXTENSIONS


def is_within_course(url: str, course: str) -> bool:
    parsed = urlparse(url)
    return (
        parsed.netloc == urlparse(BASE_URL).netloc
        and parsed.path.startswith(f"/{course}/")
    )


def is_on_domain(url: str) -> bool:
    return urlparse(url).netloc == urlparse(BASE_URL).netloc


def on_auth_page(page: Page) -> bool:
    return AUTH_HOST in urlparse(page.url).netloc


def login(page: Page) -> None:
    username = os.environ["FIT_USERNAME"]
    password = os.environ["FIT_PASSWORD"]

    print(f"  Logging in as {username} ...")
    page.fill("input[name='j_username']", username)
    page.fill("input[name='j_password']", password)

    # Try multiple submit button selectors
    for selector in ["input[type='submit']", "button[type='submit']", "button.btn-primary", "button"]:
        if page.locator(selector).count() > 0:
            print(f"  Clicking submit via: {selector}")
            page.locator(selector).first.click()
            break
    else:
        raise RuntimeError("Could not find a submit button on login page")

    page.wait_for_load_state("networkidle")

    if on_auth_page(page):
        raise RuntimeError("Login failed — check FIT_USERNAME / FIT_PASSWORD in .env")
    print("  Login successful.")


def url_to_local_path(url: str, course: str) -> Path:
    """Map a URL to a local file path under output/COURSE/."""
    parsed = urlparse(url)
    # Strip leading /COURSE from path
    rel = parsed.path[len(f"/{course}"):]
    rel = rel.lstrip("/")

    if is_downloadable(url):
        return OUTPUT_DIR / course / rel  # preserve original path structure
    else:
        # Treat as HTML page; ensure it ends with index.html
        if not rel or rel.endswith("/"):
            rel = rel + "index.html"
        elif not Path(rel).suffix:
            rel = rel + "/index.html"
        return OUTPUT_DIR / course / rel


def strip_svgs(html: str) -> str:
    return re.sub(r'<svg[\s\S]*?</svg>', '', html, flags=re.IGNORECASE)


def save_page(page: Page, url: str, course: str) -> None:
    dest = url_to_local_path(url, course)
    if dest.exists():
        print(f"    [skip] {dest}")
        return

    try:
        page.goto(url, wait_until="networkidle", timeout=60_000)
    except Exception as e:
        if "Download is starting" in str(e):
            print(f"    [redirect→file] {url}")
            download_file(page, url, course)
            return
        raise

    # Mid-session OAuth re-redirect?
    if on_auth_page(page):
        print("    Session expired — re-logging in ...")
        login(page)
        page.goto(url, wait_until="networkidle", timeout=60_000)

    html = strip_svgs(page.content())
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(html, encoding="utf-8")
    print(f"    [html]  {dest}")


def download_file(page: Page, url: str, course: str) -> None:
    dest = url_to_local_path(url, course)
    if dest.exists():
        print(f"    [skip] {dest}")
        return

    response = page.request.get(url)
    if response.status != 200:
        print(f"    [warn] HTTP {response.status} for {url}")
        return

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(response.body())
    print(f"    [file]  {dest}")


def extract_links(page: Page, course: str) -> list[str]:
    """Return absolute, normalized URLs found on the current page."""
    hrefs: list[str] = page.eval_on_selector_all(
        "a[href]",
        "els => els.map(el => el.href)"   # browser resolves relative → absolute
    )
    links = []
    for href in hrefs:
        url = normalize_url(href)
        if not url.startswith("http"):
            continue
        if is_within_course(url, course):
            links.append(url)
        elif is_downloadable(url) and is_on_domain(url):
            links.append(url)
    return links


def extract_links_from_local(html_file: Path, page_url: str, course: str) -> list[str]:
    """Extract links from an already-saved local HTML file (no browser needed)."""
    class HrefParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.hrefs: list[str] = []
        def handle_starttag(self, tag, attrs):
            if tag == "a":
                for name, val in attrs:
                    if name == "href" and val:
                        self.hrefs.append(val)

    parser = HrefParser()
    parser.feed(html_file.read_text(encoding="utf-8", errors="replace"))

    links = []
    for href in parser.hrefs:
        abs_url = urljoin(page_url, href)
        url = normalize_url(abs_url)
        if not url.startswith("http"):
            continue
        if is_within_course(url, course):
            links.append(url)
        elif is_downloadable(url) and is_on_domain(url):
            links.append(url)
    return links


def _detect_latest_run_from_links(links: list[str], course: str) -> Optional[str]:
    runs = set()
    pattern = re.compile(rf"/{re.escape(course)}/(@B\d+)")
    for href in links:
        m = pattern.search(href)
        if m:
            runs.add(m.group(1))
    if not runs:
        return None
    latest = max(runs, key=lambda r: int(r[2:]))
    print(f"  Latest run detected: {latest}")
    return latest


def find_latest_run(page: Page, course: str) -> Optional[str]:
    """Return the @BXXX token for the most recent semester run, or None."""
    hrefs: list[str] = page.eval_on_selector_all(
        "a[href]",
        "els => els.map(el => el.href)"
    )
    runs = set()
    pattern = re.compile(rf"/{re.escape(course)}/(@B\d+)")
    for href in hrefs:
        m = pattern.search(href)
        if m:
            runs.add(m.group(1))
    if not runs:
        return None
    latest = max(runs, key=lambda r: int(r[2:]))  # @B242 → 242
    print(f"  Latest run detected: {latest}")
    return latest


def crawl_course(page: Page, course: str) -> None:
    start = normalize_url(f"{BASE_URL}/{course}/")
    queue: deque[str] = deque([start])
    visited: set[str] = set()
    latest_run: Optional[str] = None  # set after loading the index

    print(f"\nCrawling course: {course}")

    while queue:
        url = queue.popleft()
        if url in visited:
            continue
        visited.add(url)

        print(f"  -> {url}")

        if is_downloadable(url):
            download_file(page, url, course)
        else:
            dest = url_to_local_path(url, course)
            if dest.exists():
                # Page already saved — extract links from local file, no network needed
                new_links = extract_links_from_local(dest, url, course)
                if latest_run is None and normalize_url(url) == start:
                    latest_run = _detect_latest_run_from_links(new_links, course)
            else:
                save_page(page, url, course)
                if latest_run is None and normalize_url(url) == start:
                    latest_run = find_latest_run(page, course)
                new_links = extract_links(page, course)
            for link in new_links:
                if link not in visited:
                    # Skip @BXXX links that aren't the latest run
                    if latest_run and re.search(r"/@B\d+", link):
                        if f"/{latest_run}" not in link:
                            continue
                    queue.append(link)

    print(f"  Done: {len(visited)} URLs processed for {course}.")


def main() -> None:
    if not os.environ.get("FIT_USERNAME") or not os.environ.get("FIT_PASSWORD"):
        raise SystemExit("Set FIT_USERNAME and FIT_PASSWORD in your .env file.")

    OUTPUT_DIR.mkdir(exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()

        # Trigger OAuth login once via the first course page
        first_course = COURSES[0]
        print(f"Opening {BASE_URL}/{first_course}/ to trigger SSO ...")
        page.goto(f"{BASE_URL}/{first_course}/", wait_until="networkidle", timeout=60_000)

        if on_auth_page(page):
            login(page)

        for course in COURSES:
            crawl_course(page, course)

        context.close()
        browser.close()

    print("\nAll done.")


if __name__ == "__main__":
    main()
