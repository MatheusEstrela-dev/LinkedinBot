import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path

import schedule
from dotenv import load_dotenv

load_dotenv()

from src import auth, database, matcher, notifier, scraper

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("main")

PROFILE_PATH = Path(__file__).parent / "config" / "profile.json"


def load_profile() -> dict:
    with open(PROFILE_PATH, encoding="utf-8") as f:
        return json.load(f)


def run_pipeline():
    profile = load_profile()
    min_score = profile.get("min_score", 50)
    highlight = [c.lower() for c in profile.get("highlight_companies", [])]

    logger.info("Starting pipeline...")
    jobs = scraper.fetch_jobs(profile)
    logger.info("Found %d jobs", len(jobs))
    if not jobs:
        notifier.send_alert("a busca terminou com 0 vagas — verifique o log do GitHub Actions.")

    notified = 0
    seen_titles: set[tuple[str, str]] = set()
    companies_by_title: dict[str, list[str]] = {}
    for job in jobs:
        job_id = job.get("id")
        # Mesma vaga repostada com outro ID (ex.: uma por país) conta como repetida.
        title_key = (job["title"].strip().lower(), job["company"].strip().lower())
        if not job_id or title_key in seen_titles or database.seen(job_id, *title_key):
            continue
        # Mesma vaga em duas fontes com o nome da empresa escrito diferente
        # ("Onfly" x "Novas oportunidades na Onfly!"): título igual e um nome contém o outro.
        if any(c and (c in title_key[1] or title_key[1] in c)
               for c in companies_by_title.get(title_key[0], [])):
            continue
        seen_titles.add(title_key)
        companies_by_title.setdefault(title_key[0], []).append(title_key[1])

        total, breakdown = matcher.score(job, profile)
        # Empresas em destaque são sempre enviadas, mesmo abaixo do score mínimo.
        job["highlight"] = any(c in job["company"].lower() for c in highlight)
        logger.info("  [%3d]%s %s — %s", total, " 🔥" if job["highlight"] else "",
                    job["title"], job["company"])

        if total >= min_score or job["highlight"]:
            database.save(job, total)
            notifier.send(job, total, breakdown)
            notified += 1

    logger.info("Pipeline done. Notified: %d / %d", notified, len(jobs))
    if jobs:
        notifier.send_summary(len(jobs), notified)


def main():
    parser = argparse.ArgumentParser(description="LinkedIn Job Matcher Bot")
    parser.add_argument("--once", action="store_true", help="Run pipeline once and exit")
    parser.add_argument("--bot", action="store_true", help="Enable interactive Telegram bot (commands /ask, /vagas)")
    parser.add_argument("--interval", type=int, default=4, help="Hours between runs (default: 4)")
    args = parser.parse_args()

    database.init()

    # Se não tiver cookie mas tiver email/senha, faz login automático
    if (load_profile().get("browser_scraper")
            and not os.environ.get("LI_AT_COOKIE") and os.environ.get("LI_EMAIL")):
        from src import auth
        auth.refresh_cookie()

    if args.once:
        run_pipeline()
        return

    if args.bot:
        # Inicia bot interativo em thread separada
        import threading
        from src.bot import start_bot
        bot_thread = threading.Thread(target=start_bot, daemon=True)
        bot_thread.start()

    logger.info("Scheduler started. Running every %d hour(s).", args.interval)
    run_pipeline()  # run immediately on start
    schedule.every(args.interval).hours.do(run_pipeline)

    while True:
        schedule.run_pending()
        time.sleep(60)


if __name__ == "__main__":
    main()
