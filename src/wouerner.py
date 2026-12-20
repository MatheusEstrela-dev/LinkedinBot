"""Agregadores de vagas por linguagem: vagasphp.wouerner.dev e vagaspython.wouerner.dev.

Projeto aberto (github.com/wouerner/vagas-php-coletor) que coleta de ~12 fontes
(Gupy, Sólides, Catho, Remotar, Coodesh, Nerdin, Recrutei, UpVagas, InHire,
ProgramaThor, comunidades do GitHub, LinkedIn), filtra só vagas de
desenvolvimento da linguagem e publica uma API JSON pública:
GET /api/jobs?hours=72&limit=100 (janela máxima de 72 h). Campos já
normalizados: workplace, seniority, contract, stack, salary, url original.
"""
import json
import logging
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

_HEADERS = {"User-Agent": "linkedinbot (+https://github.com/MatheusEstrela-dev/LinkedinBot)",
            "Accept": "application/json"}


def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def to_job(item: dict, site: str) -> dict:
    raw_id = item.get("id") or ""
    source, _, native_id = raw_id.partition(":")
    # Mesmos ids das buscas próprias do bot, para a vaga não chegar duas vezes:
    # LinkedIn usa só o número; Gupy e ProgramaThor já vêm como "gupy:<id>",
    # "programathor:<id>". As demais fontes ficam com o id do agregador.
    job_id = native_id if source == "linkedin" and native_id.isdigit() else raw_id or f"{site}:?"
    company = item.get("company") or source or site
    if source == "gupy":  # careerPageName às vezes é slogan; o subdomínio é a empresa
        from . import gupy
        company = gupy._company({"jobUrl": item.get("url"), "careerPageName": company})
    workplace = item.get("workplace") or ""
    place = item.get("location") or "Brasil"
    stack = item.get("stack") or ""
    return {
        "id": job_id,
        "title": (item.get("title") or "").strip(),
        "company": company,
        "location": f"{place} ({workplace})" if workplace else place,
        "link": item.get("url") or "",
        "description": f"{item.get('description') or ''}\n\nStack: {stack}"
                       f"\nModalidade: {workplace}\nRegime: {item.get('contract') or ''}",
        "salary_text": item.get("salary") or "",
        "employment_type": item.get("contract") or "",
        "level": item.get("seniority") or "",
        "remote": workplace.lower() == "remoto",
        "source": f"{site} (via {source})" if source else site,
    }


def fetch(sites: list[str], hours: int = 72) -> list[dict]:
    """sites: ex. ["vagasphp", "vagaspython"]. Só vagas abertas e marcadas como relevantes."""
    found: dict[str, dict] = {}
    for site in sites:
        offset, pages = 0, 0
        while pages < 5:  # limite de segurança: até 500 vagas por site
            query = urllib.parse.urlencode({"hours": hours, "limit": 100, "offset": offset})
            try:
                data = _get(f"https://{site}.wouerner.dev/api/jobs?{query}")
            except Exception as exc:
                logger.error("%s.wouerner.dev falhou: %s", site, exc)
                break
            items = data.get("jobs") or []
            for item in items:
                if item.get("closed_at") or item.get("dismissed") or item.get("relevant") == 0:
                    continue
                job = to_job(item, site)
                found.setdefault(job["id"], job)
            if not data.get("has_more") or not items:
                break
            offset += len(items)
            pages += 1
    logger.info("[wouerner] %d vagas", len(found))
    return list(found.values())
