"""
AI Job Analyzer — Uses Google Gemini to score relevance and tailor resumes.
"""
import json
import logging
import os
import requests

from config import GEMINI_API_KEY, GEMINI_MODEL, MIN_RELEVANCE_SCORE

logger = logging.getLogger("jobapp.analyzer")

PROFILE_PATH = os.path.join(os.path.dirname(__file__), "profile.json")

def _load_profile() -> dict:
    with open(PROFILE_PATH) as f:
        return json.load(f)


def _call_gemini(prompt: str, max_tokens: int = 4096) -> str:
    """Call Gemini API and return the text response."""
    if not GEMINI_API_KEY:
        logger.error("GEMINI_API_KEY not set")
        return ""

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            "temperature": 0.3,
        }
    }

    try:
        resp = requests.post(url, json=payload, timeout=60)
        if resp.status_code != 200:
            logger.error(f"Gemini API {resp.status_code}: {resp.text[:300]}")
            return ""

        data = resp.json()
        candidates = data.get("candidates", [])
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            if parts:
                return parts[0].get("text", "")
        return ""

    except Exception as e:
        logger.error(f"Gemini API error: {e}")
        return ""


def score_job(job: dict) -> dict:
    """
    Score a job's relevance and return analysis.
    Returns: {score: int, summary: str, key_matches: list, concerns: list}
    """
    profile = _load_profile()
    description = job.get("description", "")

    # If no description, try a basic title/company match
    if len(description) < 50:
        return _score_by_title(job)

    prompt = f"""You are a career advisor analyzing a job listing for a candidate.

CANDIDATE PROFILE:
- Current role: Senior Clinical Research Associate (CRA) / Quality Specialist
- Experience: 7+ years in clinical research, GCP/ICH compliance, oncology trials
- Certification: ACRP-CP
- Education: BS Biology from Towson University
- Key skills: Site monitoring (SIV/IMV/COV), SDV/SDR, TMF management, CAPA, EDC systems (Medidata, Oracle, REDCap), GMP quality systems, regulatory compliance (21 CFR)
- Therapeutic areas: Oncology (TNBC, B-ALL, CAR-T), Sickle Cell Disease, Pediatric Congenital Heart, Gene Therapy
- Location preference: Remote, Maryland, DC area

JOB LISTING:
Title: {job.get('title', 'N/A')}
Company: {job.get('company', 'N/A')}
Location: {job.get('location', 'N/A')}
Description: {description[:3000]}

Analyze this job and respond with ONLY valid JSON (no markdown, no backticks):
{{
    "score": <0-100 relevance score>,
    "summary": "<1-2 sentence summary of why this is or isn't a good match>",
    "key_matches": ["<skill/experience match 1>", "<match 2>", ...],
    "concerns": ["<concern 1>", ...],
    "seniority_match": "<junior/mid/senior/executive>",
    "resume_focus": ["<top 3 resume bullets to emphasize for this role>"]
}}
"""

    response = _call_gemini(prompt, max_tokens=1024)

    try:
        # Clean up response - strip markdown fences if present
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

        result = json.loads(cleaned)
        result["score"] = max(0, min(100, int(result.get("score", 0))))
        return result

    except (json.JSONDecodeError, ValueError) as e:
        logger.warning(f"Failed to parse Gemini response for {job.get('title')}: {e}")
        logger.debug(f"Raw response: {response[:500]}")
        return _score_by_title(job)


def _score_by_title(job: dict) -> dict:
    """Basic scoring when no description is available — uses title/company only."""
    title = job.get("title", "").lower()
    score = 0

    high_match = ["clinical research associate", "cra", "clinical trial manager",
                  "clinical monitor", "site monitor"]
    medium_match = ["clinical research", "clinical operations", "quality assurance",
                    "tmf specialist", "clinical data"]
    low_match = ["research associate", "clinical", "gcp", "regulatory"]

    for term in high_match:
        if term in title:
            score = max(score, 80)
    for term in medium_match:
        if term in title:
            score = max(score, 60)
    for term in low_match:
        if term in title:
            score = max(score, 40)

    return {
        "score": score,
        "summary": f"Title-based match only (no description available): {job.get('title')}",
        "key_matches": [f"Title contains relevant keywords"],
        "concerns": ["No job description available for detailed analysis"],
        "seniority_match": "unknown",
        "resume_focus": [],
    }


def tailor_resume(job: dict, analysis: dict) -> str:
    """
    Generate a tailored resume summary and bullet points for a specific job.
    Returns formatted text ready for resume building.
    """
    profile = _load_profile()
    description = job.get("description", "")

    prompt = f"""You are a professional resume writer. Tailor the candidate's resume for this specific job.

CANDIDATE PROFILE:
{json.dumps(profile, indent=2)}

JOB:
Title: {job.get('title', 'N/A')}
Company: {job.get('company', 'N/A')}
Description: {description[:3000]}

AI ANALYSIS:
Key matches: {json.dumps(analysis.get('key_matches', []))}
Resume focus areas: {json.dumps(analysis.get('resume_focus', []))}

Write a tailored resume. Respond with ONLY valid JSON (no markdown, no backticks):
{{
    "tailored_summary": "<3-4 sentence professional summary tailored to THIS job>",
    "experience": [
        {{
            "title": "{profile['experience'][0]['title']}",
            "company": "{profile['experience'][0]['company']}",
            "dates": "{profile['experience'][0]['dates']}",
            "bullets": ["<6 tailored bullets emphasizing relevant experience for THIS job>"]
        }},
        {{
            "title": "{profile['experience'][1]['title']}",
            "company": "{profile['experience'][1]['company']}",
            "dates": "{profile['experience'][1]['dates']}",
            "bullets": ["<4 tailored bullets emphasizing relevant experience for THIS job>"]
        }}
    ],
    "skills_highlight": ["<8-10 most relevant skills for THIS job, ordered by importance>"],
    "cover_letter_opening": "<2-3 sentence cover letter opening paragraph tailored to this company and role>"
}}
"""

    response = _call_gemini(prompt, max_tokens=2048)

    try:
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

        result = json.loads(cleaned)
        return result

    except (json.JSONDecodeError, ValueError) as e:
        logger.warning(f"Failed to parse tailored resume: {e}")
        return None


def analyze_and_tailor(job: dict) -> tuple:
    """
    Full pipeline: score job, and if relevant, tailor resume.
    Returns: (analysis_dict, tailored_resume_dict_or_None)
    """
    analysis = score_job(job)
    tailored = None

    if analysis["score"] >= MIN_RELEVANCE_SCORE:
        tailored = tailor_resume(job, analysis)
        logger.info(f"✓ {job['title']} @ {job['company']} — Score: {analysis['score']}, resume tailored")
    else:
        logger.info(f"✗ {job['title']} @ {job['company']} — Score: {analysis['score']}, skipped")

    return analysis, tailored
