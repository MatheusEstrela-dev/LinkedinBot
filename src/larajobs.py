"""Vagas do LaraJobs (larajobs.com), o quadro oficial de vagas de Laravel.

Não há RSS (as rotas /feed, /rss etc. respondem 404). A página inicial lista as
vagas em HTML (o robots.txt permite a página; bloqueia só as buscas com "?").
A maioria é importada de outros sites e fica na Índia/EUA, então só ficam:
- vagas no Brasil;
- vagas remotas abertas a Brasil / América Latina / mundo.
Todas são vagas de Laravel, por isso a stack entra no texto.
"""
import html
import logging
import re
import urllib.request
from datetime import date, timedelta

logger = logging.getLogger(__name__)

BASE = "https://larajobs.com"
_HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"}
_OPEN_TO_US = re.compile(r"brazil|brasil|latin america|latam|latinoam|south america|worldwide|anywhere|global", re.I)
_MANY_COUNTRIES = re.compile(r"\+(\d+) more")


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))).strip()


def _span(block: str, cls: str) -> str:
    m = re.search(rf'<span class="{cls}"[^>]*>(.*?)</span>', block, re.S)
    return _text(m.group(1)) if m else ""


def _row(block: str, href: str) -> dict:
    meta = _span(block, "job-meta")
    company, _, via = meta.partition(" · via ")
    location_block = re.search(r'<span class="job-location">(.*?)</span>\s*<span class="job-salary"', block, re.S)
    location = _text(location_block.group(1)) if location_block else _span(block, "job-location")
    posted = re.search(r'dateTime="(\d{4}-\d{2}-\d{2})"', block)
    return {
        "href": href,
        "title": _span(block, "job-title"),
        "company": company.strip(),
        "via": via.strip(),
        "workplace": _span(block, "job-workplace"),
        "location": location,
        "salary": _span(block, "job-salary").replace("—", "").strip(),
        "posted": posted.group(1) if posted else "",
        "meta": meta,
    }


def parse(page: str) -> list[dict]:
    rows = []
    # Vaga simples: <a class="job-row ..." href="/jobs/...">
    for m in re.finditer(r'<a class="job-row[^"]*" href="(/jobs/[^"]+)">(.*?)</a>', page, re.S):
        rows.append(_row(m.group(2), m.group(1)))
    # Vaga agrupada (mesma vaga em vários sites): <details class="job-posting-group">
    for m in re.finditer(r'<details class="job-posting-group">(.*?)</details>', page, re.S):
        group = m.group(1)
        summary = re.search(r"<summary[^>]*>(.*?)</summary>", group, re.S)
        href = re.search(r'class="job-posting-description" href="(/jobs/[^"]+)"', group)
        variant = re.search(r'<li class="job-posting-variant">(.*?)</li>', group, re.S)
        if not summary or not href:
            continue
        row = _row(summary.group(1), href.group(1))
        if variant:
            first = re.search(r"<span>([^<]*)</span>", variant.group(1))
            row["location"] = _text(first.group(1)) if first else row["location"]
            row["meta"] += " " + _span(variant.group(1), "job-meta")
            posted = re.search(r'dateTime="(\d{4}-\d{2}-\d{2})"', variant.group(1))
            row["posted"] = posted.group(1) if posted else row["posted"]
        rows.append(row)
    return rows


def _relevant(row: dict) -> tuple[bool, bool]:
    """(manter?, é no Brasil?)"""
    # Só local, países aceitos e título — o nome da empresa ("Insight Global") não conta.
    applicants = row["meta"].split("Remote applicants:", 1)[1] if "Remote applicants:" in row["meta"] else ""
    where = f"{row['location']} {applicants} {row['title']}"
    in_brazil = bool(re.search(r"brazil|brasil", row["location"], re.I))
    remote = "remote" in f"{row['workplace']} {row['location']}".lower()
    many = _MANY_COUNTRIES.search(row["meta"])
    open_to_us = bool(_OPEN_TO_US.search(where)) or bool(many and int(many.group(1)) >= 20)
    return in_brazil or (remote and open_to_us), in_brazil


def to_job(row: dict) -> dict:
    in_brazil = _relevant(row)[1]
    job_id = re.search(r"-(\d+)$", row["href"]) or re.search(r"/jobs/(.+)$", row["href"])
    remote = "remote" in f"{row['workplace']} {row['location']}".lower()
    workplace = {"remote": "Remoto", "hybrid": "Híbrido", "on-site": "Presencial"}.get(row["workplace"].lower(), row["workplace"])
    # "Hybrid · Belo Horizonte, ..." → "Belo Horizonte, ..." (a modalidade vai entre parênteses)
    place = re.sub(r"^(remote|hybrid|on-site)\s*·\s*", "", row["location"], flags=re.I) or "Exterior"
    return {
        "id": f"larajobs:{job_id.group(1)}",
        "title": row["title"],
        "company": row["company"] or "LaraJobs",
        "location": f"{place} ({workplace})" if workplace else place,
        "link": BASE + row["href"],
        "description": f"{row['title']}\n{row['meta']}\nStack: Laravel, PHP\nModalidade: {workplace}",
        "salary_text": row["salary"],
        "employment_type": "",
        "remote": remote,
        "international": not in_brazil,
        "language": "Inglês" if not in_brazil else "",
        "source": f"LaraJobs (via {row['via']})" if row["via"] else "LaraJobs",
    }


def fetch(days: int = 7) -> list[dict]:
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    try:
        req = urllib.request.Request(BASE + "/", headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=30) as resp:
            rows = parse(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        logger.error("LaraJobs falhou: %s", exc)
        return []
    jobs = {}
    for row in rows:
        if row["title"] and (not row["posted"] or row["posted"] >= cutoff) and _relevant(row)[0]:
            job = to_job(row)
            jobs.setdefault(job["id"], job)
    logger.info("[larajobs] %d de %d vagas (Brasil ou remotas abertas à América Latina)", len(jobs), len(rows))
    return list(jobs.values())
