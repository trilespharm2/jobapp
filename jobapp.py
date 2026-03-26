#!/usr/bin/env python3
"""
JobApp — Automated Clinical Research Job Search Bot

Scans job boards, AI-scores relevance, tailors resumes, sends Telegram alerts.
Designed for deployment on Hetzner VPS.

Telegram commands:
  /start    - Welcome message
  /scan     - Trigger immediate scan
  /stats    - Show job search statistics
  /recent   - Show recent matched jobs
  /pause    - Pause scanning
  /resume   - Resume scanning
  /status   - Show bot status
"""
import asyncio
import logging
import os
import signal
import sys
import time
from datetime import datetime

import requests

import db
from config import (
    TG_BOT_TOKEN, TG_CHAT_ID, SCAN_INTERVAL_MINUTES,
    MIN_RELEVANCE_SCORE, RESUME_DIR,
)
from scrapers import run_all_scrapers, fetch_job_description
from analyzer import analyze_and_tailor
from resume_builder import build_resume_pdf, build_cover_letter_text

# ============================================================
# LOGGING
# ============================================================

logger = logging.getLogger("jobapp")
logger.setLevel(logging.DEBUG)
_h = logging.StreamHandler(sys.stdout)
_h.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s - %(name)s - %(message)s"))
logger.addHandler(_h)

# Reduce noise from other loggers
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("requests").setLevel(logging.WARNING)

# ============================================================
# TELEGRAM HELPERS
# ============================================================

def tg_send(text: str, parse_mode: str = "HTML", disable_preview: bool = True):
    """Send a Telegram message."""
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        logger.warning("Telegram not configured — skipping notification")
        return

    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    # Telegram has a 4096 char limit
    for chunk in _chunk_text(text, 4000):
        try:
            resp = requests.post(url, json={
                "chat_id": TG_CHAT_ID,
                "text": chunk,
                "parse_mode": parse_mode,
                "disable_web_page_preview": disable_preview,
            }, timeout=15)
            if resp.status_code != 200:
                logger.error(f"Telegram send failed: {resp.text[:200]}")
        except Exception as e:
            logger.error(f"Telegram error: {e}")


def tg_send_document(filepath: str, caption: str = ""):
    """Send a file via Telegram."""
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        return

    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendDocument"
    try:
        with open(filepath, "rb") as f:
            resp = requests.post(url, data={
                "chat_id": TG_CHAT_ID,
                "caption": caption[:1024],
                "parse_mode": "HTML",
            }, files={"document": f}, timeout=60)
            if resp.status_code != 200:
                logger.error(f"Telegram doc send failed: {resp.text[:200]}")
    except Exception as e:
        logger.error(f"Telegram doc error: {e}")


def _chunk_text(text: str, max_len: int = 4000) -> list:
    """Split text into chunks for Telegram's message limit."""
    if len(text) <= max_len:
        return [text]
    chunks = []
    while text:
        if len(text) <= max_len:
            chunks.append(text)
            break
        # Find a good break point
        idx = text.rfind("\n", 0, max_len)
        if idx == -1:
            idx = max_len
        chunks.append(text[:idx])
        text = text[idx:].lstrip("\n")
    return chunks


# ============================================================
# TELEGRAM COMMAND HANDLER (polling-based)
# ============================================================

class TelegramPoller:
    """Simple Telegram bot using getUpdates polling."""

    def __init__(self):
        self.offset = 0
        self.paused = False
        self.last_scan = None
        self.scanning = False

    def poll_updates(self):
        """Check for new Telegram commands."""
        if not TG_BOT_TOKEN:
            return

        url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/getUpdates"
        try:
            resp = requests.get(url, params={
                "offset": self.offset,
                "timeout": 5,
            }, timeout=15)

            if resp.status_code != 200:
                return

            data = resp.json()
            for update in data.get("result", []):
                self.offset = update["update_id"] + 1
                msg = update.get("message", {})
                text = msg.get("text", "").strip()
                chat_id = str(msg.get("chat", {}).get("id", ""))

                # Only respond to authorized chat
                if chat_id != str(TG_CHAT_ID):
                    continue

                self._handle_command(text)

        except Exception as e:
            logger.debug(f"Telegram poll error: {e}")

    def _handle_command(self, text: str):
        if text == "/start":
            tg_send(
                "🔬 <b>JobApp — CRA Job Search Bot</b>\n\n"
                "Commands:\n"
                "/scan — Trigger immediate scan\n"
                "/stats — Job search statistics\n"
                "/recent — Recent matched jobs\n"
                "/pause — Pause auto-scanning\n"
                "/resume — Resume auto-scanning\n"
                "/status — Bot status"
            )

        elif text == "/scan":
            if self.scanning:
                tg_send("⏳ Scan already in progress...")
            else:
                tg_send("🔍 Starting manual scan...")
                self.scanning = True

        elif text == "/stats":
            stats = db.get_job_stats()
            tg_send(
                f"📊 <b>Job Search Stats</b>\n\n"
                f"Total listings found: {stats['total']}\n"
                f"Found today: {stats['today']}\n"
                f"Alerts sent: {stats['notified']}\n"
                f"Marked applied: {stats['applied']}\n"
                f"New unprocessed: {stats['new']}"
            )

        elif text == "/recent":
            jobs = db.get_recent_jobs(10)
            if not jobs:
                tg_send("No jobs found yet. Run /scan to start searching.")
                return

            msg = "📋 <b>Recent Matches</b>\n\n"
            for j in jobs:
                score = j.get("relevance_score", 0)
                emoji = "🟢" if score >= 80 else "🟡" if score >= 70 else "⚪"
                msg += (
                    f"{emoji} <b>{j['title']}</b>\n"
                    f"   {j['company']} | {j['source']}\n"
                    f"   Score: {score} | {j['status']}\n"
                    f"   <a href=\"{j['url']}\">Apply →</a>\n\n"
                )
            tg_send(msg)

        elif text == "/pause":
            self.paused = True
            tg_send("⏸ Auto-scanning paused. Use /resume to restart.")

        elif text == "/resume":
            self.paused = False
            tg_send("▶️ Auto-scanning resumed.")

        elif text == "/status":
            status = "⏸ Paused" if self.paused else "🟢 Active"
            last = self.last_scan.strftime("%I:%M %p") if self.last_scan else "Never"
            tg_send(
                f"🤖 <b>Bot Status</b>\n\n"
                f"Status: {status}\n"
                f"Last scan: {last}\n"
                f"Scan interval: {SCAN_INTERVAL_MINUTES} min\n"
                f"Min relevance score: {MIN_RELEVANCE_SCORE}"
            )

        elif text.startswith("/applied "):
            # Mark a job as applied: /applied <job_number>
            try:
                jobs = db.get_recent_jobs(50)
                idx = int(text.split()[1]) - 1
                if 0 <= idx < len(jobs):
                    db.mark_applied(jobs[idx]["job_id"])
                    tg_send(f"✅ Marked as applied: {jobs[idx]['title']} @ {jobs[idx]['company']}")
                else:
                    tg_send("Invalid job number. Use /recent to see the list.")
            except (ValueError, IndexError):
                tg_send("Usage: /applied <number> (from /recent list)")


# ============================================================
# SCAN PIPELINE
# ============================================================

def run_scan(poller: TelegramPoller):
    """Full scan pipeline: scrape → filter → analyze → tailor → notify."""
    logger.info("=" * 60)
    logger.info("STARTING JOB SCAN")
    logger.info("=" * 60)

    poller.last_scan = datetime.now()
    new_jobs_found = 0
    alerts_sent = 0

    # Step 1: Scrape all boards
    logger.info("Step 1: Scraping job boards...")
    all_jobs = run_all_scrapers()

    # Step 2: Insert new jobs into DB (skip duplicates)
    new_jobs = []
    for job in all_jobs:
        if db.insert_job(job):
            new_jobs.append(job)
            new_jobs_found += 1

    logger.info(f"Step 2: {new_jobs_found} new jobs found (out of {len(all_jobs)} total)")

    if not new_jobs:
        logger.info("No new jobs to process.")
        return 0

    # Step 3: Fetch full descriptions for jobs that don't have one
    logger.info("Step 3: Fetching job descriptions...")
    for job in new_jobs:
        if len(job.get("description", "")) < 100:
            desc = fetch_job_description(job["url"], job["source"])
            if desc:
                job["description"] = desc
                db.update_job(job["job_id"], description=desc)
            time.sleep(2)  # Rate limit

    # Step 4: AI analysis and resume tailoring
    logger.info("Step 4: AI analysis and resume tailoring...")
    for job in new_jobs:
        try:
            analysis, tailored = analyze_and_tailor(job)

            # Save analysis to DB
            db.update_job(
                job["job_id"],
                relevance_score=analysis["score"],
                ai_analysis=str(analysis),
            )

            # Step 5: If relevant, build resume and notify
            if analysis["score"] >= MIN_RELEVANCE_SCORE:
                resume_path = ""
                if tailored:
                    resume_path = build_resume_pdf(job, tailored)
                    if resume_path:
                        db.update_job(job["job_id"], resume_path=resume_path)

                # Send Telegram alert
                _send_job_alert(job, analysis, tailored, resume_path)
                db.mark_notified(job["job_id"])
                alerts_sent += 1

            time.sleep(1)  # Rate limit Gemini

        except Exception as e:
            logger.error(f"Error processing {job.get('title')}: {e}")
            continue

    logger.info(f"Scan complete: {new_jobs_found} new jobs, {alerts_sent} alerts sent")
    return alerts_sent


def _send_job_alert(job: dict, analysis: dict, tailored: dict, resume_path: str):
    """Send a rich Telegram alert for a matched job."""
    score = analysis.get("score", 0)

    if score >= 90:
        emoji = "🔥"
        label = "EXCELLENT MATCH"
    elif score >= 80:
        emoji = "🟢"
        label = "STRONG MATCH"
    else:
        emoji = "🟡"
        label = "GOOD MATCH"

    matches = analysis.get("key_matches", [])
    matches_text = "\n".join(f"  ✓ {m}" for m in matches[:5])

    concerns = analysis.get("concerns", [])
    concerns_text = "\n".join(f"  ⚠ {c}" for c in concerns[:3]) if concerns else "  None"

    cover_opening = ""
    if tailored and tailored.get("cover_letter_opening"):
        cover_opening = f"\n\n📝 <b>Cover Letter Opening:</b>\n<i>{tailored['cover_letter_opening']}</i>"

    msg = (
        f"{emoji} <b>{label} — {score}%</b>\n\n"
        f"<b>{job['title']}</b>\n"
        f"🏢 {job['company']}\n"
        f"📍 {job['location']}\n"
        f"🔗 {job['source'].title()}\n\n"
        f"<b>Key Matches:</b>\n{matches_text}\n\n"
        f"<b>Concerns:</b>\n{concerns_text}\n\n"
        f"💡 {analysis.get('summary', '')}"
        f"{cover_opening}\n\n"
        f"<a href=\"{job['url']}\">👉 Apply Now</a>"
    )

    tg_send(msg)

    # Send tailored resume PDF
    if resume_path and os.path.exists(resume_path):
        tg_send_document(
            resume_path,
            caption=f"📄 Tailored resume for {job['title']} @ {job['company']}"
        )


# ============================================================
# MAIN LOOP
# ============================================================

def main():
    logger.info("=" * 60)
    logger.info("JobApp — CRA/CTM Job Search Bot starting...")
    logger.info(f"Scan interval: {SCAN_INTERVAL_MINUTES} minutes")
    logger.info(f"Min relevance score: {MIN_RELEVANCE_SCORE}")
    logger.info(f"Resume output: {RESUME_DIR}")
    logger.info("=" * 60)

    # Initialize database
    db.init_db()
    os.makedirs(RESUME_DIR, exist_ok=True)

    # Test proxy connection
    from config import PROXY_URL
    if PROXY_URL:
        logger.info(f"Testing proxy: {PROXY_URL[:25]}...")
        try:
            from scrapers import _cf_session
            session = _cf_session()
            if session:
                r = session.get("https://httpbin.org/ip", timeout=15)
                logger.info(f"Proxy outbound IP: {r.text.strip()}")
            else:
                import requests as _req
                r = _req.get("https://httpbin.org/ip", proxies={"http": PROXY_URL, "https": PROXY_URL}, timeout=15)
                logger.info(f"Proxy outbound IP: {r.text.strip()}")
        except Exception as e:
            logger.error(f"Proxy test FAILED: {e}")
            tg_send(f"⚠️ Proxy test failed: {str(e)[:200]}")
    else:
        logger.warning("PROXY_URL not set — scrapers will use direct connection")

    # Initialize Telegram poller
    poller = TelegramPoller()

    # Send startup message
    tg_send(
        "🚀 <b>JobApp Bot Started</b>\n\n"
        f"Scanning every {SCAN_INTERVAL_MINUTES} minutes\n"
        f"Min match score: {MIN_RELEVANCE_SCORE}%\n"
        "Use /start for commands"
    )

    # Run initial scan
    try:
        run_scan(poller)
    except Exception as e:
        logger.error(f"Initial scan error: {e}")
        tg_send(f"⚠️ Initial scan error: {str(e)[:200]}")

    # Main loop
    last_scan_time = time.time()

    while True:
        try:
            # Poll Telegram for commands
            poller.poll_updates()

            # Check if manual scan was triggered
            if poller.scanning:
                try:
                    alerts = run_scan(poller)
                    tg_send(f"✅ Manual scan complete. {alerts} new alerts sent.")
                except Exception as e:
                    logger.error(f"Manual scan error: {e}")
                    tg_send(f"⚠️ Scan error: {str(e)[:200]}")
                finally:
                    poller.scanning = False
                    last_scan_time = time.time()

            # Auto scan on interval
            elapsed = time.time() - last_scan_time
            if not poller.paused and elapsed >= SCAN_INTERVAL_MINUTES * 60:
                try:
                    run_scan(poller)
                except Exception as e:
                    logger.error(f"Auto scan error: {e}")
                    tg_send(f"⚠️ Auto scan error: {str(e)[:200]}")
                finally:
                    last_scan_time = time.time()

            time.sleep(3)  # Poll interval

        except KeyboardInterrupt:
            logger.info("Shutting down...")
            tg_send("🛑 JobApp Bot stopped.")
            break
        except Exception as e:
            logger.error(f"Main loop error: {e}")
            time.sleep(30)


if __name__ == "__main__":
    main()
