#!/usr/bin/env python3
"""
scrape_maricopa_archive.py — Scrape Maricopa County DA press releases
from the CivicAlerts archive page.

Source: https://maricopacountyattorney.org/civicalerts.aspx?ARC=L&What=1&CC=0

Usage:
  python3 scrape_maricopa_archive.py
"""

import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

# ─── Config ───────────────────────────────────────────────────────────────────

BASE_URL = "https://maricopacountyattorney.org"
ARCHIVE_URL = "https://maricopacountyattorney.org/civicalerts.aspx?ARC=L&What=1&CC=0"
DELAY = 1.5

COUNTY_KEY = "maricopa_az"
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
    qs = urlparse(url).query.replace("&", "_").replace("=", "-")
    combined = (path + ("_" + qs if qs else ""))
    combined = re.sub(r"[^a-zA-Z0-9_\-]", "_", combined)
    return combined[:120] or "index"


def extract_text(html: str) -> str:
    s = BeautifulSoup(html, "html.parser")
    for tag in s(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return s.get_text(separator="\n", strip=True)


# ─── Scrape archive listing ────────────────────────────────────────────────────

def get_release_links(session: requests.Session) -> list[str]:
    """Fetch the archive page and extract all individual release URLs."""
    print(f"Fetching archive listing: {ARCHIVE_URL}")
    resp = session.get(ARCHIVE_URL, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        # Individual release pages use CivicAlerts.asp?AID=...
        if re.search(r"CivicAlerts\.asp\?AID=", href, re.IGNORECASE):
            full_url = urljoin(BASE_URL, href)
            links.append(full_url)

    # Deduplicate while preserving order
    seen = set()
    unique = []
    for url in links:
        if url not in seen:
            seen.add(url)
            unique.append(url)

    print(f"Found {len(unique)} unique release links")
    return unique


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    LINKS_FILE.parent.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update(HEADERS)

    # Get all release URLs from archive listing
    links = get_release_links(session)
    if not links:
        print("No links found — the page structure may have changed.")
        return

    # Load existing slugs to skip already-downloaded files
    existing = {f.stem for f in TEXT_DIR.glob("*.txt")}
    to_fetch = [u for u in links if slug(u) not in existing]
    print(f"Already downloaded: {len(existing)}  |  To fetch: {len(to_fetch)}\n")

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

    # Update links.txt
    existing_links: set[str] = set()
    if LINKS_FILE.exists():
        existing_links = set(LINKS_FILE.read_text().splitlines())
    new_links = existing_links | set(links)
    LINKS_FILE.write_text("\n".join(sorted(new_links)) + "\n")

    print(f"\nDone. Saved {saved} new files, {failed} failed.")
    print(f"links.txt now has {len(new_links)} entries.")


if __name__ == "__main__":
    main()
