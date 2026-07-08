#!/usr/bin/env python3
"""
scrape_sandiego_danewscenter.py — Scrape San Diego County DA press releases
from danewscenter.com.

Source: https://danewscenter.com/news/ (85 pages, back to 2017)

Usage:
  python3 scrape_sandiego_danewscenter.py
"""

import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

# ─── Config ───────────────────────────────────────────────────────────────────

BASE_URL = "https://danewscenter.com"
NEWS_URL = "https://danewscenter.com/news/"
MAX_PAGES = 100
DELAY = 1.5

COUNTY_KEY = "san_diego_ca"
LINKS_FILE = Path("links") / COUNTY_KEY / "links.txt"
TEXT_DIR = Path("text") / COUNTY_KEY

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Encoding": "gzip, deflate",
}

# ─── Helpers ──────────────────────────────────────────────────────────────────

def slug(url: str) -> str:
    path = urlparse(url).path.strip("/").replace("/", "_")
    path = re.sub(r"[^a-zA-Z0-9_\-]", "_", path)
    return path[:120] or "index"


def extract_text(html: str) -> str:
    s = BeautifulSoup(html, "html.parser")
    for tag in s(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return s.get_text(separator="\n", strip=True)


# ─── Scrape listing pages ──────────────────────────────────────────────────────

def get_all_links(session: requests.Session) -> list[str]:
    """Paginate through all listing pages and collect individual release URLs."""
    all_links: list[str] = []
    seen: set[str] = set()

    for page in range(1, MAX_PAGES + 1):
        url = NEWS_URL if page == 1 else f"{NEWS_URL}page/{page}/"
        try:
            time.sleep(DELAY)
            resp = session.get(url, timeout=30)
            if resp.status_code == 404:
                print(f"  Page {page}: 404 — stopping")
                break
            resp.raise_for_status()
        except Exception as e:
            print(f"  Page {page}: ERROR {e}")
            break

        soup = BeautifulSoup(resp.text, "html.parser")

        # Find individual article links — danewscenter uses /news/<slug>/ format
        new_on_page = 0
        for a in soup.find_all("a", href=True):
            href = a["href"]
            full = urljoin(BASE_URL, href)
            # Match /news/<slug>/ but not /news/ itself or pagination
            if re.match(r"https://danewscenter\.com/news/[^/]+/$", full):
                if full not in seen:
                    seen.add(full)
                    all_links.append(full)
                    new_on_page += 1

        print(f"  Page {page}: {new_on_page} new links (total {len(all_links)})")

        if new_on_page == 0:
            print("  No new links — stopping")
            break

    return all_links


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    LINKS_FILE.parent.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update(HEADERS)

    # Step 1 — collect all release URLs
    print("Collecting release links from all listing pages...")
    links = get_all_links(session)
    print(f"\nFound {len(links)} total release links")

    # Step 2 — skip already-downloaded
    existing = {f.stem for f in TEXT_DIR.glob("*.txt")}
    to_fetch = [u for u in links if slug(u) not in existing]
    print(f"Already downloaded: {len(existing)}  |  To fetch: {len(to_fetch)}\n")

    # Step 3 — fetch each release
    saved = failed = 0
    for i, url in enumerate(to_fetch, 1):
        out_path = TEXT_DIR / (slug(url) + ".txt")
        try:
            time.sleep(DELAY)
            resp = session.get(url, timeout=30)
            resp.raise_for_status()
            text = extract_text(resp.text)
            if len(text.strip()) < 50:
                print(f"  [{i}/{len(to_fetch)}] SKIP (too short)  {url}")
                continue
            out_path.write_text(text.strip() + "\n")
            saved += 1
            print(f"  [{i}/{len(to_fetch)}] saved  {url}")
        except Exception as e:
            failed += 1
            print(f"  [{i}/{len(to_fetch)}] ERROR {url}: {e}")

        if i % 50 == 0:
            print(f"\n  --- {saved} saved, {failed} failed so far ---\n")

    # Step 4 — update links.txt
    existing_links: set[str] = set()
    if LINKS_FILE.exists():
        existing_links = set(LINKS_FILE.read_text().splitlines())
    new_links = existing_links | set(links)
    LINKS_FILE.write_text("\n".join(sorted(new_links)) + "\n")

    print(f"\nDone. Saved {saved} new files, {failed} failed.")
    print(f"links.txt now has {len(new_links)} entries.")


if __name__ == "__main__":
    main()
