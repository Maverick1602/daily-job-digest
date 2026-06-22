"""
Daily Job Digest — orchestrator
Runs Naukri + LinkedIn scrapers concurrently, scores with Gemini, mails digest.
"""

import asyncio
import sys
import traceback
from datetime import datetime

from dotenv import load_dotenv

load_dotenv()  # Load .env when running locally

# ---------------------------------------------------------------------------
# Top-level config — tweak these without touching the modules
# ---------------------------------------------------------------------------
EMAIL_RECIPIENT = "parth.rawal1622@outlook.com"
MIN_SCORE_THRESHOLD = 70       # Jobs below this are filtered out
COVER_NOTE_THRESHOLD = 80      # Cover notes generated for jobs at or above this
GEMINI_CALL_DELAY = 0.5        # Seconds between Gemini API calls (rate-limit buffer)


# ---------------------------------------------------------------------------
# Imports after load_dotenv so env vars are available to modules
# ---------------------------------------------------------------------------
from scrapers.naukri import scrape_naukri
from scrapers.linkedin import scrape_linkedin
from scorer.gemini_scorer import score_all_jobs
from mailer.digest import send_digest, send_failure_email


async def main() -> None:
    start_ts = datetime.now()
    print(f"\n{'='*60}")
    print(f"Daily Job Digest — {start_ts.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}\n")

    # ------------------------------------------------------------------
    # 1. Run scrapers concurrently
    # ------------------------------------------------------------------
    print("[Main] Starting scrapers concurrently...\n")

    naukri_jobs: list[dict] = []
    linkedin_jobs: list[dict] = []
    naukri_error: Exception | None = None
    linkedin_error: Exception | None = None

    try:
        naukri_result, linkedin_result = await asyncio.gather(
            scrape_naukri(),
            scrape_linkedin(),
            return_exceptions=True,
        )

        if isinstance(naukri_result, Exception):
            naukri_error = naukri_result
            print(f"[Main] Naukri scraper FAILED: {naukri_error}")
        else:
            naukri_jobs = naukri_result

        if isinstance(linkedin_result, Exception):
            linkedin_error = linkedin_result
            print(f"[Main] LinkedIn scraper FAILED: {linkedin_error}")
        else:
            linkedin_jobs = linkedin_result

    except Exception as exc:
        print(f"[Main] Unexpected error in scrapers: {exc}")
        naukri_error = exc
        linkedin_error = exc

    print(f"\n[Main] Naukri jobs:   {len(naukri_jobs)}")
    print(f"[Main] LinkedIn jobs: {len(linkedin_jobs)}")

    # Both scrapers failed → bail out
    if naukri_error and linkedin_error:
        summary = (
            f"Naukri: {naukri_error}\nLinkedIn: {linkedin_error}"
        )
        print(f"\n[Main] Both scrapers failed — sending failure email and exiting\n{summary}")
        send_failure_email(EMAIL_RECIPIENT, summary)
        sys.exit(1)

    # ------------------------------------------------------------------
    # 2. Combine + deduplicate
    # ------------------------------------------------------------------
    all_jobs = naukri_jobs + linkedin_jobs
    seen_urls: set[str] = set()
    unique_jobs: list[dict] = []
    for job in all_jobs:
        url = job.get("url", "")
        if url and url not in seen_urls:
            seen_urls.add(url)
            unique_jobs.append(job)

    print(f"\n[Main] Total after dedup: {len(unique_jobs)} jobs")

    if not unique_jobs:
        print("[Main] No jobs found from any source — sending empty digest")
        send_digest([], EMAIL_RECIPIENT)
        print("[Main] Empty digest sent. Exiting cleanly.")
        sys.exit(0)

    # ------------------------------------------------------------------
    # 3. Score with Gemini
    # ------------------------------------------------------------------
    print(f"\n[Main] Scoring {len(unique_jobs)} jobs with Gemini Flash...")

    try:
        qualified_jobs = await score_all_jobs(
            unique_jobs,
            min_score=MIN_SCORE_THRESHOLD,
            cover_note_threshold=COVER_NOTE_THRESHOLD,
            delay_between_calls=GEMINI_CALL_DELAY,
        )
    except Exception as exc:
        print(f"[Main] Gemini scorer fatal error: {exc}")
        traceback.print_exc()
        send_failure_email(EMAIL_RECIPIENT, f"Gemini scorer failed:\n{traceback.format_exc()}")
        sys.exit(1)

    strong = [j for j in qualified_jobs if j.get("fit_score", 0) >= COVER_NOTE_THRESHOLD]
    good = [j for j in qualified_jobs if MIN_SCORE_THRESHOLD <= j.get("fit_score", 0) < COVER_NOTE_THRESHOLD]

    print(f"\n[Main] Qualified jobs (≥{MIN_SCORE_THRESHOLD}): {len(qualified_jobs)}")
    print(f"[Main]   Strong matches (≥{COVER_NOTE_THRESHOLD}): {len(strong)}")
    print(f"[Main]   Good matches ({MIN_SCORE_THRESHOLD}-{COVER_NOTE_THRESHOLD-1}): {len(good)}")

    # ------------------------------------------------------------------
    # 4. Send digest email
    # ------------------------------------------------------------------
    print("\n[Main] Sending digest email...")

    try:
        send_digest(qualified_jobs, EMAIL_RECIPIENT)
    except Exception as exc:
        print(f"[Main] Email send FAILED: {exc}")
        traceback.print_exc()
        sys.exit(1)

    # ------------------------------------------------------------------
    # 5. Done
    # ------------------------------------------------------------------
    elapsed = (datetime.now() - start_ts).total_seconds()
    print(f"\n{'='*60}")
    print(f"[Main] Pipeline complete — {len(qualified_jobs)} jobs sent in {elapsed:.1f}s")
    print(f"[Main] Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}\n")
    sys.exit(0)


if __name__ == "__main__":
    asyncio.run(main())
