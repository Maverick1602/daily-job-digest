"""
Email digest sender — builds a clean HTML email and sends via Outlook SMTP.
"""

import os
import smtplib
import traceback
from datetime import date
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

SMTP_HOST = "smtp-mail.outlook.com"
SMTP_PORT = 587


# ---------------------------------------------------------------------------
# HTML helpers
# ---------------------------------------------------------------------------

def _score_badge(score: int) -> str:
    if score >= 90:
        color = "#1a7f37"
    elif score >= 80:
        color = "#0969da"
    elif score >= 70:
        color = "#9a6700"
    else:
        color = "#6e7781"
    return (
        f'<span style="background:{color};color:#fff;border-radius:4px;'
        f'padding:2px 8px;font-weight:bold;font-size:13px;">{score}/100</span>'
    )


def _job_card(job: dict) -> str:
    title = job.get("title", "Unknown Role")
    company = job.get("company", "")
    location = job.get("location", "")
    salary = job.get("salary", "")
    url = job.get("url", "#")
    score = job.get("fit_score", 0)
    reason = job.get("fit_reason", "")
    red_flags = job.get("red_flags", "")
    cover_note = job.get("cover_note", "")
    source_badge = job.get("source", "").capitalize()

    meta_parts = [p for p in [company, location, salary] if p and p != "Not disclosed"]
    meta_line = " &nbsp;|&nbsp; ".join(meta_parts)

    red_flags_html = ""
    if red_flags:
        red_flags_html = (
            f'<p style="margin:6px 0 0 0;color:#cf222e;font-size:13px;">'
            f'⚠️ <strong>Red flags:</strong> {red_flags}</p>'
        )

    cover_html = ""
    if cover_note:
        paragraphs = "\n".join(
            f'<p style="margin:0 0 10px 0;">{p.strip()}</p>'
            for p in cover_note.strip().split("\n\n")
            if p.strip()
        )
        cover_html = f"""
<details style="margin-top:10px;">
  <summary style="cursor:pointer;font-weight:600;color:#0969da;font-size:13px;">
    📝 View Cover Note
  </summary>
  <div style="margin-top:10px;padding:12px;background:#f6f8fa;border-radius:6px;
              font-size:13px;line-height:1.6;color:#24292f;">
    {paragraphs}
  </div>
</details>"""

    source_color = "#0969da" if source_badge == "Linkedin" else "#b35000"

    return f"""
<div style="border:1px solid #d0d7de;border-radius:8px;padding:16px 20px;
            margin-bottom:16px;background:#ffffff;">
  <div style="display:flex;justify-content:space-between;align-items:flex-start;">
    <div style="flex:1;">
      <h3 style="margin:0 0 4px 0;font-size:16px;">
        <a href="{url}" style="color:#0969da;text-decoration:none;">{title}</a>
      </h3>
      <p style="margin:0;color:#57606a;font-size:13px;">{meta_line}</p>
    </div>
    <div style="text-align:right;white-space:nowrap;margin-left:12px;">
      {_score_badge(score)}
      <br>
      <span style="font-size:11px;color:#57606a;background:#eee;border-radius:3px;
                   padding:1px 6px;display:inline-block;margin-top:4px;">
        {source_color and ""}{source_badge}
      </span>
    </div>
  </div>
  <p style="margin:10px 0 0 0;font-size:13px;color:#24292f;line-height:1.5;">
    <strong>Fit:</strong> {reason}
  </p>
  {red_flags_html}
  {cover_html}
</div>"""


def _section(emoji: str, heading: str, jobs: list[dict]) -> str:
    if not jobs:
        return ""
    cards = "\n".join(_job_card(j) for j in jobs)
    return f"""
<div style="margin-bottom:32px;">
  <h2 style="font-size:18px;border-bottom:2px solid #d0d7de;padding-bottom:8px;
             margin-bottom:16px;color:#24292f;">
    {emoji} {heading} ({len(jobs)})
  </h2>
  {cards}
</div>"""


def build_html(jobs: list[dict], run_date: str) -> str:
    strong = [j for j in jobs if j.get("fit_score", 0) >= 80]
    good = [j for j in jobs if 70 <= j.get("fit_score", 0) < 80]

    summary = (
        f"Found <strong>{len(jobs)}</strong> matches — "
        f"<strong>{len(strong)}</strong> strong (≥80) &nbsp;·&nbsp; "
        f"<strong>{len(good)}</strong> good (70–79)"
    )

    no_jobs_banner = ""
    if not jobs:
        no_jobs_banner = (
            '<p style="text-align:center;color:#57606a;font-style:italic;padding:40px 0;">'
            "No matching jobs found today. The scrapers ran successfully.</p>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Daily Job Digest</title></head>
<body style="margin:0;padding:0;background:#f6f8fa;font-family:-apple-system,BlinkMacSystemFont,
             'Segoe UI',Helvetica,Arial,sans-serif;color:#24292f;">
<div style="max-width:700px;margin:24px auto;background:#ffffff;border:1px solid #d0d7de;
            border-radius:12px;overflow:hidden;">

  <!-- Header -->
  <div style="background:#0969da;padding:24px 28px;">
    <h1 style="margin:0;color:#ffffff;font-size:22px;">Daily Job Digest</h1>
    <p style="margin:4px 0 0 0;color:#cae8ff;font-size:14px;">{run_date}</p>
  </div>

  <!-- Summary -->
  <div style="padding:16px 28px;background:#f0f6ff;border-bottom:1px solid #d0d7de;
              font-size:14px;color:#24292f;">
    {summary}
  </div>

  <!-- Body -->
  <div style="padding:24px 28px;">
    {no_jobs_banner}
    {_section("🔥", "Strong Matches (80+)", strong)}
    {_section("✅", "Good Matches (70–79)", good)}
  </div>

  <!-- Footer -->
  <div style="padding:16px 28px;background:#f6f8fa;border-top:1px solid #d0d7de;
              font-size:12px;color:#57606a;text-align:center;">
    Scraped from Naukri + LinkedIn &nbsp;|&nbsp; Auto-generated by Gemini Flash
  </div>
</div>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Send functions
# ---------------------------------------------------------------------------

def send_digest(jobs: list[dict], recipient: str) -> None:
    sender = os.environ["OUTLOOK_EMAIL"]
    password = os.environ["OUTLOOK_APP_PASSWORD"]

    run_date = date.today().strftime("%B %d, %Y")
    subject = f"🎯 Daily Job Digest — {run_date} | {len(jobs)} matches found"
    html_body = build_html(jobs, run_date)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.attach(MIMEText(html_body, "html"))

    print(f"[Mailer] Connecting to {SMTP_HOST}:{SMTP_PORT}...")
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.ehlo()
        server.starttls()
        server.login(sender, password)
        server.sendmail(sender, recipient, msg.as_string())

    print(f"[Mailer] Digest sent to {recipient} — {len(jobs)} jobs")


def send_failure_email(recipient: str, error_summary: str) -> None:
    """Send a plain-text failure notification."""
    try:
        sender = os.environ.get("OUTLOOK_EMAIL", "")
        password = os.environ.get("OUTLOOK_APP_PASSWORD", "")
        if not sender or not password:
            print("[Mailer] Cannot send failure email — credentials missing")
            return

        run_date = date.today().strftime("%B %d, %Y")
        subject = f"❌ Job Digest FAILED — {run_date}"
        body = (
            f"The daily job digest pipeline failed on {run_date}.\n\n"
            f"Error summary:\n{error_summary}\n\n"
            "Check the GitHub Actions logs for the full traceback.\n"
            "https://github.com/settings/profile"
        )

        msg = MIMEMultipart()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = recipient
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(sender, password)
            server.sendmail(sender, recipient, msg.as_string())

        print(f"[Mailer] Failure notification sent to {recipient}")
    except Exception as exc:
        print(f"[Mailer] Could not send failure email: {exc}")


# ---------------------------------------------------------------------------
# Standalone test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()

    sample = [
        {
            "source": "naukri",
            "title": "Senior Full Stack Developer",
            "company": "Acme AI",
            "location": "Bangalore (Hybrid)",
            "salary": "30-38 LPA",
            "url": "https://example.com/job/1",
            "fit_score": 88,
            "fit_reason": "Strong Angular + FastAPI match. Kafka requirement aligns perfectly.",
            "red_flags": "",
            "recommended_action": "Apply immediately",
            "cover_note": (
                "Acme AI's focus on production-grade AI pipelines is exactly the space I've been "
                "building in for the last two years.\n\n"
                "At Quest Global I led Angular v8→v19 migrations across a 200k-LOC codebase and "
                "shipped FastAPI microservices with Kafka-backed real-time streaming for IoT analytics. "
                "I've also integrated Gemini and OpenAI APIs into agentic workflows deployed on Azure AKS.\n\n"
                "I'd welcome a conversation about how this background maps to your Senior Full Stack role. "
                "I'm available from August 2026 with a one-month notice period."
            ),
        },
        {
            "source": "linkedin",
            "title": "Angular Tech Lead",
            "company": "Fintech Startup",
            "location": "Bangalore (Remote)",
            "salary": "Not disclosed",
            "url": "https://example.com/job/2",
            "fit_score": 74,
            "fit_reason": "Good Angular fit; Python backend experience not required here.",
            "red_flags": "CTC range unknown — may be below target",
            "recommended_action": "Apply with note",
            "cover_note": "",
        },
    ]

    send_digest(sample, os.environ.get("OUTLOOK_EMAIL", "test@example.com"))
