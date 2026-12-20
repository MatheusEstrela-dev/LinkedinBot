"""Vagas do GeekHunter (geekhunter.com/pt/vagas).

O site não expõe a API: as vagas vêm embutidas no HTML (payload do Next.js com o
cache do GraphQL). Cada `PublicJob` traz título, nível, modalidade, regime com
salário, skills e cidade. A listagem vem da mais nova para a mais antiga, ~25
por página. O robots.txt permite /pt/vagas (bloqueia só /pt/vagas-* e /pt/jobs).
"""
import json
import logging
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

BASE = "https://www.geekhunter.com"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept-Language": "pt-BR,pt;q=0.9",
}
_LEVELS = {"intern": "Estágio", "entry": "Júnior", "assistent": "Júnior", "mid": "Pleno",
           "senior": "Sênior", "specialist": "Especialista", "lead": "Sênior"}
_MODALITY = {"remote": "Remoto", "hybrid": "Híbrido", "on-site": "Presencial"}
_CONTRACTS = {"TEMP": "Temporário", "INTERN": "Estágio"}


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _public_jobs(page: str) -> list[dict]:
    """Extrai os objetos PublicJob do payload do Next.js embutido no HTML."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', page)
    text = "".join(json.loads(c) for c in chunks)
    decoder = json.JSONDecoder()
    jobs = []
    for m in re.finditer(r'\{"__typename":"PublicJob"', text):
        try:
            jobs.append(decoder.raw_decode(text, m.start())[0])
        except ValueError:
            continue
    return jobs


def _company(slug: str) -> str:
    # "nava-technology-for-business-1" → "Nava Technology For Business"
    return re.sub(r"-\d+$", "", slug or "").replace("-", " ").title() or "GeekHunter"


def to_job(public_job: dict) -> dict | None:
    ats = public_job.get("atsJob") or {}
    detail = ats.get("atsJobDetail") or {}
    if not detail.get("title"):
        return None
    slug = (ats.get("company") or {}).get("slug") or ""
    modality = _MODALITY.get(detail.get("workModality") or "", "")
    cities = [c.get("name") or (c.get("city") or {}).get("name")
              for c in detail.get("atsJobCities") or []]
    place = ", ".join(c for c in cities if c) or "Brasil"

    contracts, salary_text = [], ""
    for s in detail.get("atsJobSalaries") or []:
        ctype = s.get("contractType") or ""
        name = _CONTRACTS.get(ctype, ctype)
        if name and name not in contracts:
            contracts.append(name)
        if not salary_text and (s.get("minSalary") or s.get("maxSalary")):
            symbol = (s.get("currencyRef") or {}).get("symbol") or s.get("currency") or "R$"
            lo, hi = s.get("minSalary") or s.get("maxSalary"), s.get("maxSalary") or s.get("minSalary")
            salary_text = f"{symbol} {lo} a {symbol} {hi}"
    skills = [(sk.get("atsSkill") or {}).get("name") for sk in detail.get("atsJobSkills") or []]
    skills = [s for s in skills if s]

    return {
        "id": f"geekhunter:{ats.get('id')}",
        "title": detail["title"].strip(),
        "company": _company(slug),
        "location": f"{place} ({modality})" if modality else place,
        "link": f"{BASE}/pt/{slug}/jobs/{ats.get('jobSlug')}" if slug else f"{BASE}/pt/vagas",
        "description": f"{detail.get('description') or ''}\n\nSkills: {', '.join(skills)}"
                       f"\nModalidade: {modality}\nRegime: {', '.join(contracts)}",
        "salary_text": salary_text,
        "employment_type": ", ".join(contracts),
        "level": _LEVELS.get(detail.get("experienceLevel") or "", ""),
        "remote": detail.get("workModality") == "remote",
        "published_at": int(ats.get("publishedAt") or 0),
        "source": "GeekHunter",
    }


def fetch(pages: int = 3, days: int = 7) -> list[dict]:
    """Primeiras `pages` páginas, só vagas publicadas nos últimos `days` dias."""
    cutoff_ms = (datetime.now(timezone.utc) - timedelta(days=days)).timestamp() * 1000
    found: dict[str, dict] = {}
    for n in range(1, pages + 1):
        url = f"{BASE}/pt/vagas" + (f"?page={n}" if n > 1 else "")
        try:
            batch = [to_job(pj) for pj in _public_jobs(_get(url))]
        except Exception as exc:
            logger.error("GeekHunter página %d falhou: %s", n, exc)
            break
        batch = [j for j in batch if j]
        for job in batch:
            if job["published_at"] >= cutoff_ms:
                found.setdefault(job["id"], job)
        if not batch or all(j["published_at"] < cutoff_ms for j in batch):
            break  # a lista é da mais nova para a mais antiga
        time.sleep(1)
    logger.info("[geekhunter] %d vagas", len(found))
    return list(found.values())
