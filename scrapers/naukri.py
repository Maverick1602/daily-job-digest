"""
Naukri scraper — searches 4 keyword sets in parallel using Playwright headless Chromium.
Returns deduplicated list of job dicts posted in the last 24 hours.
"""

import asyncio
import random
import re
from urllib.parse import urlencode
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout

# ---------------------------------------------------------------------------
# Config — edit search queries here
# ---------------------------------------------------------------------------
SEARCH_QUERIES = [
    "Senior Full Stack Developer Bangalore",
    "Full Stack AI Developer Bangalore",
    "Software Engineering Manager Bangalore",
    "AI Engineer Bangalore",
]

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]


def build_naukri_url(query: str) -> str:
    keyword_slug = re.sub(r"\s+", "-", query.lower().strip())
    # Remove trailing -bangalore if present; jobAge=1 filters to last 24h
    base = f"https://www.naukri.com/{keyword_slug}-jobs-1"
    params = {"jobAge": "1", "experience": "5"}
    return f"{base}?{urlencode(params)}"


async def _scrape_single_query(browser, query: str) -> list[dict]:
    url = build_naukri_url(query)
    print(f"  [Naukri] Searching: '{query}' → {url}")

    context = await browser.new_context(
        user_agent=random.choice(USER_AGENTS),
        viewport={"width": 1920, "height": 1080},
        extra_http_headers={
            "Accept-Language": "en-US,en;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Referer": "https://www.google.com/",
        },
    )
    page = await context.new_page()
    jobs: list[dict] = []

    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        await asyncio.sleep(random.uniform(1.5, 3.0))

        # Detect hard block
        page_text = await page.inner_text("body")
        if any(x in page_text.lower() for x in ["access denied", "robot", "captcha"]):
            print(f"  [Naukri] Bot-blocked on '{query}', skipping")
            return []

        # Try multiple card selectors Naukri has used over time
        card_selectors = [
            "article.jobTuple",
            "div.cust-job-tuple",
            "div.jobTuple",
            "div[class*='jobTuple']",
            "article[class*='jobTuple']",
        ]
        cards = []
        for sel in card_selectors:
            try:
                await page.wait_for_selector(sel, timeout=8_000)
                cards = await page.locator(sel).all()
                if cards:
                    break
            except PlaywrightTimeout:
                continue

        if not cards:
            print(f"  [Naukri] No job cards found for '{query}'")
            return []

        print(f"  [Naukri] {len(cards)} cards found for '{query}'")

        for card in cards[:25]:
            try:
                job = await _parse_card(card)
                if job:
                    jobs.append(job)
            except Exception as exc:
                print(f"  [Naukri] Card parse error: {exc}")

    except Exception as exc:
        print(f"  [Naukri] Error on query '{query}': {exc}")
    finally:
        await context.close()

    return jobs


async def _parse_card(card) -> dict | None:
    async def _text(selectors: list[str]) -> str:
        for sel in selectors:
            el = card.locator(sel).first
            if await el.count() > 0:
                try:
                    return (await el.inner_text()).strip()
                except Exception:
                    pass
        return ""

    async def _attr(selectors: list[str], attr: str) -> str:
        for sel in selectors:
            el = card.locator(sel).first
            if await el.count() > 0:
                val = await el.get_attribute(attr)
                if val:
                    return val.strip()
        return ""

    title = await _text([
        "a.title", ".jobTitle a", "h2.title a", "a[class*='title']",
        ".title", "[class*='jobTitle']",
    ])
    url = await _attr([
        "a.title", ".jobTitle a", "h2.title a", "a[class*='title']",
        ".title a", "[class*='jobTitle'] a",
    ], "href")

    if not title or not url:
        return None

    if url.startswith("/"):
        url = f"https://www.naukri.com{url}"

    company = await _text([
        "a.subTitle", ".companyInfo a", "a[class*='company']",
        ".company-name", "[class*='companyName']",
    ])
    location = await _text([
        ".locWdth", "li.location span", "span[class*='location']",
        ".location", "li[class*='location']",
    ])
    experience = await _text([
        "li.experience span", "span[class*='experience']",
        ".expwdth", "li[class*='experience']",
    ])
    salary = await _text([
        "li.salary span", "span[class*='salary']",
        ".salary", "li[class*='salary']",
    ])
    date_posted = await _text([
        ".footerSec .date", "span[class*='date']",
        ".date", ".posted-date", "[class*='postedDate']",
    ])

    skill_els = await card.locator(
        ".tags-gt li, ul.tags li, span[class*='skill'], .tag-li"
    ).all()
    skills = []
    for s in skill_els[:12]:
        try:
            skills.append((await s.inner_text()).strip())
        except Exception:
            pass

    return {
        "source": "naukri",
        "title": title,
        "company": company or "Unknown",
        "location": location or "Bangalore",
        "experience": experience,
        "salary": salary or "Not disclosed",
        "skills": [s for s in skills if s],
        "url": url,
        "date_posted": date_posted,
        "description": "",
    }


async def scrape_naukri() -> list[dict]:
    print("[Naukri] Scraper started")
    all_jobs: list[dict] = []

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
            )

            tasks = [_scrape_single_query(browser, q) for q in SEARCH_QUERIES]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            await browser.close()

        for i, result in enumerate(results):
            if isinstance(result, Exception):
                print(f"  [Naukri] Query '{SEARCH_QUERIES[i]}' raised: {result}")
            else:
                all_jobs.extend(result)

    except Exception as exc:
        print(f"[Naukri] Fatal scraper error: {exc}")
        raise

    # Deduplicate by URL
    seen: set[str] = set()
    unique: list[dict] = []
    for job in all_jobs:
        u = job.get("url", "")
        if u and u not in seen:
            seen.add(u)
            unique.append(job)

    print(f"[Naukri] Done — {len(unique)} unique jobs")
    return unique


# ---------------------------------------------------------------------------
# Standalone test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import json

    jobs = asyncio.run(scrape_naukri())
    print(json.dumps(jobs[:3], indent=2))
