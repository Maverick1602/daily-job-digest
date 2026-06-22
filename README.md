# Daily Job Digest

Scrapes Naukri and LinkedIn for relevant jobs every morning, scores them against your profile using Gemini Flash, drafts cover notes for top matches, and emails an HTML digest to your inbox at 8 AM IST via GitHub Actions.

---

## Setup

### 1. Clone the repo

```bash
git clone https://github.com/<your-username>/daily-job-digest.git
cd daily-job-digest
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
playwright install chromium
```

### 3. Configure credentials

```bash
cp .env.example .env
```

Edit `.env` and fill in the three values:

| Variable | Where to get it |
|---|---|
| `GEMINI_API_KEY` | [Google AI Studio](https://aistudio.google.com/app/apikey) → Create API key |
| `OUTLOOK_EMAIL` | Your Outlook address (e.g. `parth.rawal1622@outlook.com`) |
| `OUTLOOK_APP_PASSWORD` | [Microsoft account → Security → App passwords](https://account.microsoft.com/security) — create a new app password for "Mail" |

> **Outlook App Password note:** Go to account.microsoft.com → Security → Advanced security options → App passwords. You need 2-step verification enabled first.

### 4. Add GitHub Secrets

Go to your repo → **Settings → Secrets and variables → Actions → New repository secret** and add:

- `GEMINI_API_KEY`
- `OUTLOOK_EMAIL`
- `OUTLOOK_APP_PASSWORD`

---

## Running locally

```bash
python main.py
```

Logs print to stdout so you can see exactly what each stage is doing. Expect it to take 2–5 minutes depending on how many jobs are found.

---

## Triggering manually from GitHub Actions

1. Go to your repo on GitHub
2. Click **Actions** tab
3. Click **Daily Job Digest** in the left sidebar
4. Click **Run workflow** → **Run workflow**

---

## Adjusting search keywords

**Naukri** — edit `SEARCH_QUERIES` at the top of `scrapers/naukri.py`:

```python
SEARCH_QUERIES = [
    "Senior Full Stack Developer Bangalore",
    "Full Stack AI Developer Bangalore",
    ...
]
```

**LinkedIn** — edit `SEARCH_ROLES` at the top of `scrapers/linkedin.py`:

```python
SEARCH_ROLES = [
    "Senior Full Stack Developer Angular",
    "AI Engineer",
    ...
]
```

**Score threshold** — edit constants at the top of `main.py`:

```python
MIN_SCORE_THRESHOLD = 70    # Lower to see more jobs
COVER_NOTE_THRESHOLD = 80   # Raise to generate fewer cover notes
```

---

## Project structure

```
daily-job-digest/
├── scrapers/
│   ├── naukri.py          # Playwright scraper for naukri.com
│   └── linkedin.py        # Playwright scraper for LinkedIn public search
├── scorer/
│   └── gemini_scorer.py   # Gemini Flash scoring + cover note generation
├── mailer/
│   └── digest.py          # HTML email builder + Outlook SMTP sender
├── main.py                # Orchestrator — runs everything end-to-end
├── requirements.txt
├── .env.example
└── .github/workflows/
    └── daily_digest.yml   # GitHub Actions workflow (cron + manual trigger)
```

---

## How scraping works

Both scrapers use **Playwright headless Chromium** (no Selenium). They add realistic user-agent strings, viewport sizes, and random delays to avoid bot detection. If a search is blocked, it logs the skip and continues with the rest. LinkedIn searches run sequentially with a short delay; Naukri searches run in parallel.

Neither scraper requires login credentials.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| No jobs in email | Run locally and check logs — likely bot detection or selector change on the target site |
| `GEMINI_API_KEY` error | Make sure the secret is set in GitHub and the key has Gemini 1.5 Flash access |
| SMTP auth failure | Regenerate the Outlook App Password; ensure 2FA is active on the account |
| Workflow not triggering at 8 AM | GitHub cron can run up to 15 min late; also verify the UTC offset (IST = UTC+5:30, so 8 AM IST = 2:30 AM UTC) |
