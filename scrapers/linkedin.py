"""
LinkedIn public jobs scraper — no login required.
Uses f_TPR=r86400 (last 24 hours) filter on public search pages.
"""

import asyncio
import random
from urllib.parse import urlencode
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout

# ---------------------------------------------------------------------------
# Config — edit search roles here
# ---------------------------------------------------------------------------
SEARCH_ROLES = [
    "Senior Full Stack Developer Angular",
    "Full Stack AI Developer Angular",
    "Lead Angular Developer",
    "Angular Tech Lead",
    "Forward Deployed Engineer",
    "Software Engineering Manager",
    "AI Engineer",
    "Full Stack Developer Angular",
]

LOCATION = "Bangalore, Karnataka, India"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]


def build_linkedin_url(keywords: str) -> str:
    params = {
        "keywords": keywords,
        "location": LOCATION,
        "f_TPR": "r86400",  # last 24 hours
        "f_E": "4",         # senior level
        "sortBy": "DD",     # date posted
    }
    return f"https://www.linkedin.com/jobs/search/?{urlencode(params)}"


async def _scrape_single_role(browser, role: str) -> list[dict]:
    url = build_linkedin_url(role)
    print(f"  [LinkedIn] Searching: '{role}'")

    context = await browser.new_context(
        user_agent=random.choice(USER_AGENTS),
        viewport={"width": 1920, "height": 1080},
        extra_http_headers={
            "Accept-Language": "en-US,en;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    page = await context.new_page()
    jobs: list[dict] = []

    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        await asyncio.sleep(random.uniform(2.0, 4.0))

        page_text = await page.inner_text("body")
        if "authwall" in page.url or "login" in page.url.lower():
            print(f"  [LinkedIn] Auth wall hit for '{role}', retrying with different wait...")
            await asyncio.sleep(5)
            await page.goto(url, wait_until="networkidle", timeout=30_000)
            await asyncio.sleep(3)

        # Detect rate limit / block
        if any(x in page_text.lower() for x in ["too many requests", "rate limit", "unusual activity"]):
            print(f"  [LinkedIn] Rate-limited on '{role}', waiting 5s and retrying...")
            await asyncio.sleep(5)
            try:
                await page.reload(wait_until="domcontentloaded", timeout=20_000)
                await asyncio.sleep(3)
            except Exception:
                print(f"  [LinkedIn] Retry failed for '{role}', skipping")
                return []

        # Scroll down to load more cards
        for _ in range(3):
            await page.evaluate("window.scrollBy(0, window.innerHeight)")
            await asyncio.sleep(0.8)

        # Try multiple card selectors LinkedIn has used
        card_selectors = [
            "li.jobs-search__results-list > li",
            "div.base-card",
            "ul.jobs-search__results-list li",
            ".job-search-card",
            "li[class*='result-card']",
            "div[class*='base-card']",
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
            print(f"  [LinkedIn] No cards found for '{role}'")
            return []

        print(f"  [LinkedIn] {len(cards)} cards for '{role}'")

        for card in cards[:20]:
            try:
                job = await _parse_card(card)
                if job:
                    jobs.append(job)
            except Exception as exc:
                print(f"  [LinkedIn] Card parse error: {exc}")

    except Exception as exc:
        print(f"  [LinkedIn] Error on role '{role}': {exc}")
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
        "h3.base-search-card__title",
        "h3[class*='title']",
        "a[class*='job-title']",
        ".job-search-card__title",
        "h3",
    ])
    url = await _attr([
        "a.base-card__full-link",
        "a[class*='job-title']",
        "a[class*='result-card__full-card-link']",
        "a[href*='/jobs/view/']",
        "h3 a",
    ], "href")

    if not title or not url:
        return None

    # Strip tracking params — keep only the base job URL
    if "?" in url:
        url = url.split("?")[0]

    company = await _text([
        "h4.base-search-card__subtitle",
        "h4[class*='subtitle']",
        "a[class*='company']",
        ".job-search-card__company-name",
        "h4",
    ])
    location = await _text([
        "span.job-search-card__location",
        "span[class*='location']",
        ".base-search-card__metadata span",
    ])
    date_posted = await _attr([
        "time[class*='listdate']",
        "time",
    ], "datetime") or await _text(["time"])

    # Description snippet — available on the card on some LinkedIn layouts
    description = await _text([
        "p.job-search-card__snippet",
        "p[class*='snippet']",
        "div[class*='description']",
    ])
    if len(description) > 500:
        description = description[:500] + "..."

    return {
        "source": "linkedin",
        "title": title,
        "company": company or "Unknown",
        "location": location or "Bangalore",
        "experience": "",
        "salary": "Not disclosed",
        "skills": [],
        "url": url,
        "date_posted": date_posted,
        "description": description,
    }


async def scrape_linkedin() -> list[dict]:
    print("[LinkedIn] Scraper started")
    all_jobs: list[dict] = []

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
            )

            # Run role searches sequentially to avoid hammering LinkedIn
            for role in SEARCH_ROLES:
                try:
                    jobs = await _scrape_single_role(browser, role)
                    all_jobs.extend(jobs)
                except Exception as exc:
                    print(f"  [LinkedIn] Role '{role}' failed: {exc}")
                await asyncio.sleep(random.uniform(2.0, 4.0))

            await browser.close()

    except Exception as exc:
        print(f"[LinkedIn] Fatal scraper error: {exc}")
        raise

    # Deduplicate by URL
    seen: set[str] = set()
    unique: list[dict] = []
    for job in all_jobs:
        u = job.get("url", "")
        if u and u not in seen:
            seen.add(u)
            unique.append(job)

    print(f"[LinkedIn] Done — {len(unique)} unique jobs")
    return unique


# ---------------------------------------------------------------------------
# Standalone test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import json

    jobs = asyncio.run(scrape_linkedin())
    print(json.dumps(jobs[:3], indent=2))
