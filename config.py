"""
Configuration for JobApp — CRA/CTM Job Search Automation
"""
import os

# --- Telegram ---
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "")
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "")

# --- Gemini AI ---
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")

# --- Proxy (Webshare.io residential) ---
PROXY_URL = os.environ.get("PROXY_URL", "")

# --- Timing ---
SCAN_INTERVAL_MINUTES = int(os.environ.get("SCAN_INTERVAL_MINUTES", "30"))

# --- Database ---
DB_PATH = os.environ.get("DB_PATH", "/tmp/jobapp.db")

# --- Resume output ---
RESUME_DIR = os.environ.get("RESUME_DIR", "/tmp/resumes")

# --- Search Configuration ---
SEARCH_QUERIES = [
    "Clinical Research Associate",
    "Senior Clinical Research Associate",
    "Clinical Trial Manager",
    "Clinical Research Monitor",
    "Site Monitor CRA",
    "CRA oncology",
    "CRA remote",
    "Clinical Quality Assurance Specialist",
    "TMF Specialist",
    "Clinical Data Manager",
]

LOCATIONS = [
    "Remote",
    "Washington DC",
    "Maryland",
    "Virginia",
    "Frederick MD",
]

# Keywords that MUST appear (at least one) for a job to be relevant
MUST_HAVE_KEYWORDS = [
    "clinical research", "CRA", "clinical trial", "site monitoring",
    "monitoring visit", "GCP", "ICH", "regulatory", "oncology",
    "clinical operations", "TMF", "trial master file", "quality assurance",
    "clinical data", "site management", "investigator",
]

# Keywords that disqualify a job
EXCLUDE_KEYWORDS = [
    "principal investigator", "physician", "MD required", "medical director",
    "nurse practitioner", "RN required", "statistician", "biostatistician",
    "lab technician", "phlebotomist",
]

# Minimum relevance score (0-100) to send alert
MIN_RELEVANCE_SCORE = 70
