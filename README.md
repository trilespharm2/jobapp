# JobApp — CRA/CTM Job Search Automation

Automated job search bot for Clinical Research Associate and Clinical Trial Manager roles. Scans 5 job boards, uses AI to score relevance, tailors resumes per job, and sends Telegram alerts with apply links.

## Architecture

```
Job Boards (Indeed, LinkedIn, ZipRecruiter, Google Jobs, Monster)
    ↓ scrape via RSS/curl_cffi + proxy
Job Listings
    ↓ deduplicate + store in SQLite
AI Analysis (Google Gemini)
    ↓ score relevance, identify key matches
Resume Tailoring (Gemini + ReportLab PDF)
    ↓ generate tailored resume + cover letter
Telegram Alerts
    → job details, score, apply link, resume PDF
```

## Telegram Commands

- `/start` — Welcome + command list
- `/scan` — Trigger immediate scan
- `/stats` — Job search statistics
- `/recent` — Recent matched jobs
- `/pause` — Pause auto-scanning
- `/resume` — Resume auto-scanning
- `/status` — Bot status
- `/applied <n>` — Mark job #n as applied

## Setup (Hetzner VPS)

```bash
# Clone
cd /opt
git clone git@github.com:trilespharm2/jobapp.git
cd jobapp

# Install deps
pip install --break-system-packages -r requirements.txt

# Configure
cp .env.example .env
nano .env  # fill in your keys

# Install service
cp jobapp.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable jobapp
systemctl start jobapp

# Check logs
journalctl -u jobapp -f
```

## Required API Keys

| Key | Free Tier | Get it at |
|-----|-----------|-----------|
| Telegram Bot Token | Free | @BotFather on Telegram |
| Gemini API Key | 15 RPM free | aistudio.google.com/apikey |
| Webshare.io Proxy | $3.30/mo | webshare.io (optional) |
| SerpAPI | 100/mo free | serpapi.com (optional) |
