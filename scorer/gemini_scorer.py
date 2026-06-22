"""
Gemini Flash scorer — rates each job against Parth's profile and generates cover notes.
"""

import asyncio
import json
import os
import re

import google.generativeai as genai

# ---------------------------------------------------------------------------
# Profile context — baked in, used in every prompt
# ---------------------------------------------------------------------------
CANDIDATE_PROFILE = """
Name: Parth Rawal
Experience: 6.5 years — Senior Full Stack Developer
Current employer: Quest Global, Bangalore
Notice period: 1 month (last working day: August 2, 2026)
Expected CTC: 30–40 LPA

Target roles: Senior Full Stack Developer, Software Engineering Manager,
              AI Engineer, Full Stack AI Developer

Location: Bangalore (strong preference for hybrid/remote; open to on-site)

Core skills:
  Frontend  — Angular (v8–v19, expert), React, Next.js, TypeScript
  Backend   — Python, FastAPI, Java, Spring Boot
  Data/Msg  — Kafka, Redis, TimescaleDB, MongoDB
  Infra     — Docker, Kubernetes, Jenkins, GitHub Actions, Nginx
  Cloud     — AWS (S3, EC2), Azure (AKS, Data Lake)
  AI/ML     — Google Gemini API, OpenAI API, LLM tool-calling, agentic workflows
  Testing   — Playwright

Strong suits:
  - Agentic AI workflows and LLM integration into production systems
  - Microservices architecture and full-stack delivery end-to-end
  - Real-time IoT analytics pipelines
  - Angular migrations (v8 → v19 across large codebases)
  - CI/CD pipelines, DevOps, containerisation

NOT interested in:
  - Pure QA / test roles, support roles
  - .NET or PHP stacks
  - Roles below 6 LPA or outside India
""".strip()

_SCORE_PROMPT_TEMPLATE = """
You are a technical recruiter assistant. Evaluate this job against the candidate profile below.

## CANDIDATE PROFILE
{profile}

## JOB TO EVALUATE
Title: {title}
Company: {company}
Location: {location}
Experience required: {experience}
Salary / CTC: {salary}
Skills required: {skills}
Description: {description}

## INSTRUCTIONS
Return ONLY valid JSON (no markdown, no extra text) with this exact shape:
{{
  "fit_score": <integer 0-100>,
  "fit_reason": "<1-2 sentences on why this is or isn't a good fit>",
  "red_flags": "<any mismatches, deal-breakers, or unknowns — empty string if none>",
  "recommended_action": "<one of: Apply immediately | Apply with note | Skip>"
}}

Scoring rubric:
- 90-100: Near-perfect match on stack, seniority, location, and CTC range
- 80-89 : Strong match, minor gaps
- 70-79 : Good match, a few notable gaps
- 50-69 : Partial match, significant skill or CTC gap
- Below 50: Poor fit or in the NOT-interested category — score 0 for .NET, PHP, pure QA, support roles

Be strict. Do not inflate scores for prestige company names.
"""

_COVER_NOTE_PROMPT_TEMPLATE = """
Write a cover note for Parth Rawal applying to the role below.

## CANDIDATE PROFILE
{profile}

## JOB
Title: {title}
Company: {company}
Description: {description}

## REQUIREMENTS
- Exactly 3 short paragraphs, max 200 words total
- Para 1: Why Parth is excited about this specific role / company (be specific, not generic)
- Para 2: 2-3 most relevant experiences from his profile that directly match the job
- Para 3: Call to action — express readiness to discuss, mention availability from August 2026
- Tone: Confident and direct. No flattery. No "I am writing to express my interest."
- Do NOT start with "Dear Hiring Manager" or any salutation
- Return plain text only, no markdown, no bullet points
"""


def _configure_gemini() -> genai.GenerativeModel:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise EnvironmentError("GEMINI_API_KEY environment variable not set")
    genai.configure(api_key=api_key)
    return genai.GenerativeModel(
        "gemini-1.5-flash",
        generation_config=genai.GenerationConfig(temperature=0.3),
    )


def _extract_json(text: str) -> dict:
    # Gemini sometimes wraps JSON in ```json ... ``` — strip it
    text = text.strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    return json.loads(text)


async def score_job(model: genai.GenerativeModel, job: dict) -> dict:
    """Score a single job. Returns job dict enriched with scoring fields."""
    prompt = _SCORE_PROMPT_TEMPLATE.format(
        profile=CANDIDATE_PROFILE,
        title=job.get("title", ""),
        company=job.get("company", ""),
        location=job.get("location", ""),
        experience=job.get("experience", "Not specified"),
        salary=job.get("salary", "Not disclosed"),
        skills=", ".join(job.get("skills", [])) or "Not listed",
        description=(job.get("description", "") or "")[:800],
    )

    try:
        response = await asyncio.to_thread(model.generate_content, prompt)
        data = _extract_json(response.text)

        job["fit_score"] = int(data.get("fit_score", 0))
        job["fit_reason"] = data.get("fit_reason", "")
        job["red_flags"] = data.get("red_flags", "")
        job["recommended_action"] = data.get("recommended_action", "Skip")
        job["cover_note"] = ""

    except Exception as exc:
        print(f"  [Scorer] Failed to score '{job.get('title')}' at {job.get('company')}: {exc}")
        job["fit_score"] = 0
        job["fit_reason"] = "Scoring failed"
        job["red_flags"] = str(exc)
        job["recommended_action"] = "Skip"
        job["cover_note"] = ""

    return job


async def generate_cover_note(model: genai.GenerativeModel, job: dict) -> str:
    prompt = _COVER_NOTE_PROMPT_TEMPLATE.format(
        profile=CANDIDATE_PROFILE,
        title=job.get("title", ""),
        company=job.get("company", ""),
        description=(job.get("description", "") or "")[:600],
    )
    try:
        response = await asyncio.to_thread(model.generate_content, prompt)
        return response.text.strip()
    except Exception as exc:
        print(f"  [Scorer] Cover note failed for '{job.get('title')}': {exc}")
        return ""


async def score_all_jobs(
    jobs: list[dict],
    min_score: int = 70,
    cover_note_threshold: int = 80,
    delay_between_calls: float = 0.5,
) -> list[dict]:
    """
    Score every job, generate cover notes for high scorers,
    then return only jobs at or above min_score.
    """
    model = _configure_gemini()
    scored: list[dict] = []

    print(f"[Scorer] Scoring {len(jobs)} jobs...")

    for i, job in enumerate(jobs):
        print(f"  [Scorer] {i+1}/{len(jobs)} — {job.get('title')} @ {job.get('company')}")
        job = await score_job(model, job)
        scored.append(job)
        await asyncio.sleep(delay_between_calls)

    # Generate cover notes for strong matches
    strong = [j for j in scored if j.get("fit_score", 0) >= cover_note_threshold]
    print(f"[Scorer] Generating cover notes for {len(strong)} strong matches...")

    for job in strong:
        job["cover_note"] = await generate_cover_note(model, job)
        await asyncio.sleep(delay_between_calls)

    # Filter and sort
    qualified = [j for j in scored if j.get("fit_score", 0) >= min_score]
    qualified.sort(key=lambda j: j.get("fit_score", 0), reverse=True)

    print(f"[Scorer] {len(qualified)} jobs passed the {min_score}+ threshold")
    return qualified


# ---------------------------------------------------------------------------
# Standalone test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()

    sample_jobs = [
        {
            "source": "test",
            "title": "Senior Full Stack Developer",
            "company": "Acme Corp",
            "location": "Bangalore",
            "experience": "5-8 years",
            "salary": "25-35 LPA",
            "skills": ["Angular", "FastAPI", "Python", "Kafka", "Docker"],
            "url": "https://example.com/job/1",
            "date_posted": "Today",
            "description": "We need a senior engineer with Angular and Python backend experience to build AI-powered analytics dashboards.",
        }
    ]

    result = asyncio.run(score_all_jobs(sample_jobs))
    import json
    print(json.dumps(result, indent=2))
