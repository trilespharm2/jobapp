"""
Job board scrapers.

Uses public APIs / RSS where possible, curl_cffi + proxy for HTML scraping.
Each scraper returns a list of dicts:
  {job_id, source, title, company, location, url, description, salary, date_posted}
"""
import hashlib
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus, urlencode

import requests

try:
    from curl_cffi import requests as cf_requests
    CURL_CFFI = True
except ImportError:
    CURL_CFFI = False

from config import PROXY_URL, SEARCH_QUERIES, LOCATIONS

logger = logging.getLogger("jobapp.scrapers")

# ============================================================
# HELPERS
# ============================================================

def _make_job_id(source: str, url: str) -> str:
    """Create a unique job ID from source + URL."""
    return hashlib.md5(f"{source}:{url}".encode()).hexdigest()


def _cf_session(target: str = "chrome131"):
    """Create a curl_cffi session with optional proxy."""
    if not CURL_CFFI:
        return None
    session = cf_requests.Session(impersonate=target)
    if PROXY_URL:
        session.proxies = {"http": PROXY_URL, "https": PROXY_URL}
    return session


def _clean_html(text: str) -> str:
    """Strip HTML tags from text."""
    if not text:
        return ""
    clean = re.sub(r'<[^>]+>', ' ', text)
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean


# ============================================================
# INDEED — HTML SEARCH (RSS feeds are deprecated/blocked)
# ============================================================

def scrape_indeed(max_per_query: int = 25) -> list:
    """Scrape Indeed search results via curl_cffi with proxy."""
    jobs = []
    session = _cf_session()

    if not session:
        logger.warning("Indeed scraper requires curl_cffi + proxy")
        return jobs

    for query in SEARCH_QUERIES:
        for location in LOCATIONS:
            try:
                params = {
                    "q": query,
                    "l": location,
                    "sort": "date",
                    "fromage": 7,
                }
                url = f"https://www.indeed.com/jobs?{urlencode(params)}"

                resp = session.get(url, timeout=25, headers={
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "en-US,en;q=0.9",
                })

                if resp.status_code != 200:
                    logger.warning(f"Indeed {resp.status_code} for {query} in {location}")
                    continue

                html = resp.text

                # Indeed embeds job data in a script tag as JSON
                json_match = re.search(r'window\.mosaic\.providerData\["mosaic-provider-jobcards"\]\s*=\s*({.*?});', html, re.DOTALL)
                if json_match:
                    try:
                        data = json.loads(json_match.group(1))
                        results = data.get("metaData", {}).get("mosaicProviderJobCardsModel", {}).get("results", [])
                        for item in results[:max_per_query]:
                            title = item.get("title", "")
                            company = item.get("company", "")
                            job_loc = item.get("formattedLocation", location)
                            job_key = item.get("jobkey", "")
                            snippet = _clean_html(item.get("snippet", ""))

                            if not job_key:
                                continue

                            link = f"https://www.indeed.com/viewjob?jk={job_key}"

                            jobs.append({
                                "job_id": _make_job_id("indeed", link),
                                "source": "indeed",
                                "title": title,
                                "company": company,
                                "location": job_loc,
                                "url": link,
                                "description": snippet,
                                "salary": item.get("formattedSalarySnippet", ""),
                                "date_posted": item.get("formattedRelativeTime", ""),
                            })
                    except json.JSONDecodeError as e:
                        logger.warning(f"Indeed JSON parse error: {e}")
                else:
                    # Fallback: extract from HTML directly
                    card_pattern = re.compile(
                        r'<a[^>]*id="job_([^"]+)"[^>]*>.*?'
                        r'<span[^>]*>([^<]+)</span>',
                        re.DOTALL
                    )
                    title_pattern = re.compile(
                        r'class="[^"]*jobTitle[^"]*"[^>]*>.*?<span[^>]*>([^<]+)</span>',
                        re.DOTALL
                    )
                    company_pattern = re.compile(
                        r'data-testid="company-name"[^>]*>([^<]+)<',
                        re.DOTALL
                    )

                    job_keys = re.findall(r'data-jk="([^"]+)"', html)
                    titles = title_pattern.findall(html)
                    companies = company_pattern.findall(html)

                    for i, jk in enumerate(job_keys[:max_per_query]):
                        title = titles[i].strip() if i < len(titles) else ""
                        company = companies[i].strip() if i < len(companies) else ""
                        link = f"https://www.indeed.com/viewjob?jk={jk}"

                        jobs.append({
                            "job_id": _make_job_id("indeed", link),
                            "source": "indeed",
                            "title": title,
                            "company": company,
                            "location": location,
                            "url": link,
                            "description": "",
                            "salary": "",
                            "date_posted": "",
                        })

                time.sleep(3)  # Rate limit between requests

            except Exception as e:
                logger.error(f"Indeed scraper error for {query} in {location}: {e}")

    logger.info(f"Indeed: found {len(jobs)} listings")
    return jobs

    logger.info(f"Indeed: found {len(jobs)} listings")
    return jobs


# ============================================================
# LINKEDIN — PUBLIC JOB SEARCH (no login required)
# ============================================================

def scrape_linkedin(max_per_query: int = 25) -> list:
    """Scrape LinkedIn public job search pages via curl_cffi."""
    jobs = []
    session = _cf_session()

    if not session:
        logger.error("LinkedIn scraper requires curl_cffi")
        return jobs

    location_map = {
        "Remote": "&f_WT=2",  # Remote filter
        "Washington DC": "&location=Washington%20DC",
        "Maryland": "&location=Maryland",
        "Virginia": "&location=Virginia",
        "Frederick MD": "&location=Frederick%2C%20Maryland",
    }

    for query in SEARCH_QUERIES[:5]:  # Limit queries to avoid rate limits
        for loc_name, loc_param in location_map.items():
            try:
                encoded_q = quote_plus(query)
                url = f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords={encoded_q}{loc_param}&start=0&sortBy=DD"

                resp = session.get(url, timeout=25, headers={
                    "Accept": "text/html",
                    "Accept-Language": "en-US,en;q=0.9",
                })

                if resp.status_code == 429:
                    logger.warning(f"LinkedIn rate limited, sleeping 60s...")
                    time.sleep(60)
                    continue

                if resp.status_code != 200:
                    logger.warning(f"LinkedIn {resp.status_code} for {query}")
                    continue

                # Parse the HTML job cards
                html = resp.text

                # Extract job cards using regex (avoiding BeautifulSoup dependency)
                # LinkedIn returns <li> elements with job data
                card_pattern = re.compile(
                    r'<a[^>]*href="(https://www\.linkedin\.com/jobs/view/[^"?]+)[^"]*"[^>]*>.*?'
                    r'<span[^>]*class="sr-only"[^>]*>([^<]+)</span>.*?'
                    r'<h4[^>]*class="base-search-card__subtitle[^"]*"[^>]*>\s*'
                    r'(?:<a[^>]*>)?([^<]+)(?:</a>)?\s*</h4>.*?'
                    r'<span[^>]*class="job-search-card__location[^"]*"[^>]*>([^<]+)</span>',
                    re.DOTALL
                )

                for match in card_pattern.finditer(html):
                    link = match.group(1).strip()
                    title = match.group(2).strip()
                    company = match.group(3).strip()
                    job_loc = match.group(4).strip()

                    jobs.append({
                        "job_id": _make_job_id("linkedin", link),
                        "source": "linkedin",
                        "title": title,
                        "company": company,
                        "location": job_loc,
                        "url": link,
                        "description": "",  # Fetched later by analyzer
                        "salary": "",
                        "date_posted": "",
                    })

                time.sleep(3)

            except Exception as e:
                logger.error(f"LinkedIn scraper error for {query}: {e}")

    logger.info(f"LinkedIn: found {len(jobs)} listings")
    return jobs


# ============================================================
# ZIPRECRUITER — SEARCH PAGE
# ============================================================

def scrape_ziprecruiter(max_per_query: int = 25) -> list:
    """Scrape ZipRecruiter search results."""
    jobs = []
    session = _cf_session()

    if not session:
        logger.error("ZipRecruiter scraper requires curl_cffi")
        return jobs

    for query in SEARCH_QUERIES[:5]:
        for location in LOCATIONS[:3]:
            try:
                params = {
                    "search": query,
                    "location": location,
                    "days": 7,
                    "refine_by_salary": "",
                }
                url = f"https://www.ziprecruiter.com/jobs-search?{urlencode(params)}"

                resp = session.get(url, timeout=25, headers={
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "en-US,en;q=0.9",
                })

                if resp.status_code != 200:
                    logger.warning(f"ZipRecruiter {resp.status_code} for {query}")
                    continue

                html = resp.text

                # Extract job listings
                job_pattern = re.compile(
                    r'<a[^>]*class="[^"]*job_link[^"]*"[^>]*href="([^"]+)"[^>]*title="([^"]+)"',
                    re.DOTALL
                )
                company_pattern = re.compile(
                    r'<a[^>]*class="[^"]*t_org_link[^"]*"[^>]*>([^<]+)</a>',
                    re.DOTALL
                )

                links = job_pattern.findall(html)
                companies = company_pattern.findall(html)

                for i, (link, title) in enumerate(links[:max_per_query]):
                    company = companies[i].strip() if i < len(companies) else ""
                    full_url = link if link.startswith("http") else f"https://www.ziprecruiter.com{link}"

                    jobs.append({
                        "job_id": _make_job_id("ziprecruiter", full_url),
                        "source": "ziprecruiter",
                        "title": title.strip(),
                        "company": company,
                        "location": location,
                        "url": full_url,
                        "description": "",
                        "salary": "",
                        "date_posted": "",
                    })

                time.sleep(3)

            except Exception as e:
                logger.error(f"ZipRecruiter scraper error for {query}: {e}")

    logger.info(f"ZipRecruiter: found {len(jobs)} listings")
    return jobs


# ============================================================
# GOOGLE JOBS — META SEARCH (aggregates all boards)
# ============================================================

def scrape_google_jobs(max_per_query: int = 10) -> list:
    """
    Use Google's job search via SerpAPI (free tier: 100 searches/month).
    Falls back to direct Google scraping if no API key.
    """
    serpapi_key = __import__("os").environ.get("SERPAPI_KEY", "")
    jobs = []

    if not serpapi_key:
        logger.info("SERPAPI_KEY not set — skipping Google Jobs. (Free tier: 100/month at serpapi.com)")
        return jobs

    for query in SEARCH_QUERIES[:3]:  # Conserve API calls
        try:
            params = {
                "engine": "google_jobs",
                "q": f"{query} remote OR maryland OR washington dc",
                "api_key": serpapi_key,
                "chips": "date_posted:week",
            }
            resp = requests.get("https://serpapi.com/search.json", params=params, timeout=30)

            if resp.status_code != 200:
                logger.warning(f"SerpAPI {resp.status_code} for {query}")
                continue

            data = resp.json()
            for item in data.get("jobs_results", []):
                title = item.get("title", "")
                company = item.get("company_name", "")
                location = item.get("location", "")
                desc = item.get("description", "")
                link = item.get("share_link", "") or item.get("related_links", [{}])[0].get("link", "")

                if not link:
                    link = f"https://www.google.com/search?q={quote_plus(title + ' ' + company + ' jobs')}"

                jobs.append({
                    "job_id": _make_job_id("google", f"{title}:{company}"),
                    "source": "google_jobs",
                    "title": title,
                    "company": company,
                    "location": location,
                    "url": link,
                    "description": desc,
                    "salary": "",
                    "date_posted": item.get("detected_extensions", {}).get("posted_at", ""),
                })

            time.sleep(2)

        except Exception as e:
            logger.error(f"Google Jobs scraper error for {query}: {e}")

    logger.info(f"Google Jobs: found {len(jobs)} listings")
    return jobs


# ============================================================
# MONSTER — SEARCH API
# ============================================================

def scrape_monster(max_per_query: int = 25) -> list:
    """Scrape Monster job listings."""
    jobs = []
    session = _cf_session()

    if not session:
        # Fall back to requests with proxy
        session = requests.Session()
        session.headers.update({"User-Agent": "Mozilla/5.0"})
        if PROXY_URL:
            session.proxies = {"http": PROXY_URL, "https": PROXY_URL}

    for query in SEARCH_QUERIES[:5]:
        try:
            encoded_q = quote_plus(query)
            url = f"https://www.monster.com/jobs/search?q={encoded_q}&where=remote&page=1&so=m.h.s"

            resp = session.get(url, timeout=25)

            if resp.status_code != 200:
                logger.warning(f"Monster {resp.status_code} for {query}")
                continue

            html = resp.text

            # Monster uses JSON-LD for job postings
            json_ld_pattern = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.DOTALL)
            for match in json_ld_pattern.finditer(html):
                try:
                    data = json.loads(match.group(1))
                    if isinstance(data, list):
                        data = data[0]
                    if data.get("@type") != "JobPosting":
                        continue

                    title = data.get("title", "")
                    company = data.get("hiringOrganization", {}).get("name", "")
                    loc = data.get("jobLocation", {})
                    if isinstance(loc, list):
                        loc = loc[0] if loc else {}
                    location = loc.get("address", {}).get("addressLocality", "Remote")
                    link = data.get("url", "")
                    desc = _clean_html(data.get("description", ""))

                    if not link:
                        continue

                    jobs.append({
                        "job_id": _make_job_id("monster", link),
                        "source": "monster",
                        "title": title,
                        "company": company,
                        "location": location,
                        "url": link,
                        "description": desc,
                        "salary": "",
                        "date_posted": data.get("datePosted", ""),
                    })
                except json.JSONDecodeError:
                    continue

            time.sleep(3)

        except Exception as e:
            logger.error(f"Monster scraper error for {query}: {e}")

    logger.info(f"Monster: found {len(jobs)} listings")
    return jobs


# ============================================================
# FETCH FULL JOB DESCRIPTION
# ============================================================

def fetch_job_description(url: str, source: str = "") -> str:
    """Fetch the full job description from a listing URL."""
    session = _cf_session()
    if not session:
        session = requests.Session()
        session.headers.update({"User-Agent": "Mozilla/5.0"})
        if PROXY_URL:
            session.proxies = {"http": PROXY_URL, "https": PROXY_URL}

    try:
        resp = session.get(url, timeout=25)
        if resp.status_code != 200:
            return ""

        html = resp.text

        # Try JSON-LD first (most structured)
        json_ld = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL)
        for block in json_ld:
            try:
                data = json.loads(block)
                if isinstance(data, list):
                    data = data[0]
                desc = data.get("description", "")
                if desc and len(desc) > 100:
                    return _clean_html(desc)
            except (json.JSONDecodeError, AttributeError):
                continue

        # Fall back to common description containers
        desc_patterns = [
            r'class="[^"]*job[_-]?description[^"]*"[^>]*>(.*?)</(?:div|section)',
            r'class="[^"]*description[^"]*"[^>]*>(.*?)</(?:div|section)',
            r'id="[^"]*job[_-]?description[^"]*"[^>]*>(.*?)</(?:div|section)',
            r'<article[^>]*>(.*?)</article>',
        ]
        for pattern in desc_patterns:
            match = re.search(pattern, html, re.DOTALL | re.IGNORECASE)
            if match:
                desc = _clean_html(match.group(1))
                if len(desc) > 100:
                    return desc[:5000]  # Cap at 5000 chars

        return ""

    except Exception as e:
        logger.error(f"Error fetching description from {url}: {e}")
        return ""


# ============================================================
# RUN ALL SCRAPERS
# ============================================================

def run_all_scrapers() -> list:
    """Run all scrapers and return deduplicated job listings."""
    all_jobs = []
    seen_ids = set()

    for scraper_fn in [scrape_indeed, scrape_linkedin, scrape_ziprecruiter, scrape_google_jobs, scrape_monster]:
        try:
            results = scraper_fn()
            for job in results:
                if job["job_id"] not in seen_ids:
                    seen_ids.add(job["job_id"])
                    all_jobs.append(job)
        except Exception as e:
            logger.error(f"Scraper {scraper_fn.__name__} crashed: {e}")

    logger.info(f"Total unique listings found: {len(all_jobs)}")
    return all_jobs
