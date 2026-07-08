#!/usr/bin/env python3
"""
scrape_wayback_la.py — Scrape LA County DA press releases from the Wayback Machine.

Steps:
  1. Query CDX API for all archived da.lacounty.gov/media/news/* URLs
  2. For each unique press release URL, fetch the best archived snapshot
  3. Extract text and save to text/los_angeles_ca/
  4. Update links/los_angeles_ca/links.txt

Usage:
  python3 scrape_wayback_la.py
  python3 scrape_wayback_la.py --delay 2.0   # slower, more polite
  python3 scrape_wayback_la.py --limit 500   # cap number of releases
"""

import argparse
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

# ─── Config ───────────────────────────────────────────────────────────────────

CDX_BASE = (
    "https://web.archive.org/cdx/search/cdx"
    "?url=da.lacounty.gov/media/news/*"
    "&output=json"
    "&fl=timestamp,original"
    "&collapse=urlkey"       # one snapshot per unique URL
    "&filter=statuscode:200" # only successful captures
)

# Fetch in yearly chunks to avoid timeouts on large result sets
CDX_YEARS = list(range(2000, 2027))

WAYBACK_BASE = "https://web.archive.org/web"
CDX_TIMEOUT = 90  # seconds per year chunk

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
}

# URLs to skip — these are index/nav pages, not individual releases
SKIP_PATTERNS = [
    r"da\.lacounty\.gov/media/news$",
    r"da\.lacounty\.gov/media/news\?",
    r"da\.lacounty\.gov/media/news/$",
]

COUNTY_KEY = "los_angeles_ca"
LINKS_FILE = Path("links") / COUNTY_KEY / "links.txt"
TEXT_DIR = Path("text") / COUNTY_KEY

# ─── Helpers ──────────────────────────────────────────────────────────────────

def slug(url: str) -> str:
    path = urlparse(url).path.strip("/").replace("/", "_")
    path = re.sub(r"[^a-zA-Z0-9_\-]", "_", path)
    return path[:120] or "index"


def is_index_page(url: str) -> bool:
    return any(re.search(p, url) for p in SKIP_PATTERNS)


def extract_text(html: str) -> str:
    s = BeautifulSoup(html, "html.parser")
    # Remove Wayback Machine toolbar
    for tag in s.select("#wm-ipp-base, #wm-ipp, .wb-header"):
        tag.decompose()
    for tag in s(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return s.get_text(separator="\n", strip=True)


def fetch_cdx(session: requests.Session) -> list[tuple[str, str]]:
    """Fetch CDX index in yearly chunks to avoid timeouts."""
    all_rows: list[tuple[str, str]] = []
    seen_urls: set[str] = set()

    for year in CDX_YEARS:
        url = CDX_BASE + f"&from={year}0101&to={year}1231"
        print(f"  CDX {year}...", end=" ", flush=True)
        try:
            resp = session.get(url, timeout=CDX_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
            if not data:
                print("0 results")
                continue
            rows = data[1:] if data[0] == ["timestamp", "original"] else data
            new = [(r[0], r[1]) for r in rows if r[1] not in seen_urls]
            for ts, orig in new:
                seen_urls.add(orig)
            all_rows.extend(new)
            print(f"{len(new)} results")
        except Exception as e:
            print(f"ERROR: {e}")
        time.sleep(1.0)  # be polite between CDX requests

    print(f"Total: {len(all_rows)} unique URLs across all years")
    return all_rows


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--delay", type=float, default=3.0,
                        help="Seconds between requests (default: 3.0)")
    parser.add_argument("--limit", type=int, default=0,
                        help="Max releases to fetch (0 = no limit)")
    args = parser.parse_args()

    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    LINKS_FILE.parent.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update(HEADERS)

    # Step 1 — get CDX index
    rows = fetch_cdx(session)
    print(f"CDX returned {len(rows)} snapshots")

    # Step 2 — filter to individual press release pages
    releases = [(ts, url) for ts, url in rows if not is_index_page(url)]
    print(f"After filtering index pages: {len(releases)} individual releases")

    if args.limit:
        releases = releases[:args.limit]
        print(f"Capped at {args.limit}")

    # Step 3 — load already-downloaded slugs
    existing = {f.stem for f in TEXT_DIR.glob("*.txt")}
    print(f"Already downloaded: {len(existing)} files")

    to_fetch = [(ts, url) for ts, url in releases if slug(url) not in existing]
    print(f"To fetch: {len(to_fetch)}\n")

    # Step 4 — fetch each snapshot
    saved_urls = []
    saved = failed = 0

    for i, (timestamp, original_url) in enumerate(to_fetch, 1):
        wayback_url = f"{WAYBACK_BASE}/{timestamp}/{original_url}"
        out_path = TEXT_DIR / (slug(original_url) + ".txt")

        try:
            time.sleep(args.delay)
            resp = session.get(wayback_url, timeout=30)
            resp.raise_for_status()
            text = extract_text(resp.text)
            if len(text.strip()) < 100:
                print(f"  [{i}/{len(to_fetch)}] SKIP (too short) {original_url}")
                continue
            out_path.write_text(text.strip() + "\n")
            saved_urls.append(original_url)
            saved += 1
            print(f"  [{i}/{len(to_fetch)}] saved  {original_url}")
        except Exception as e:
            failed += 1
            print(f"  [{i}/{len(to_fetch)}] ERROR {original_url}: {e}")

        if i % 50 == 0:
            print(f"\n  --- {saved} saved, {failed} failed so far ---\n")

    # Step 5 — update links.txt (append new URLs, deduplicate)
    existing_links: set[str] = set()
    if LINKS_FILE.exists():
        existing_links = set(LINKS_FILE.read_text().splitlines())

    new_links = existing_links | set(saved_urls)
    LINKS_FILE.write_text("\n".join(sorted(new_links)) + "\n")

    print(f"\nDone. Saved {saved} new files, {failed} failed.")
    print(f"links.txt now has {len(new_links)} entries.")


if __name__ == "__main__":
    main()
