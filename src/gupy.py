"""Vagas da Gupy, pela busca pública do portal (portal.gupy.io).

A API antiga (employability-portal / portal.api.gupy.io /api/v1/jobs) foi
desativada em out/2026; o portal passou a buscar em /api/job-search/jobs, com os
mesmos parâmetros (jobName, limit, offset). É uma rota interna, não documentada:
se mudar de novo, a busca registra o erro no log e o resto do bot segue.
"""
import json
import logging
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

_URL = "https://portal.gupy.io/api/job-search/jobs"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept": "application/json",
}
_CONTRACTS = {
    "vacancy_type_effective": "CLT",
    "vacancy_legal_entity": "PJ",
    "vacancy_type_internship": "Estágio",
    "vacancy_type_temporary": "Temporário",
    "vacancy_type_freelancer": "Freelance",
    "vacancy_type_autonomous": "Autônomo",
    "vacancy_type_trainee": "Trainee",
    "vacancy_type_apprentice": "Jovem aprendiz",
}
_SKIP_TYPES = {"vacancy_type_talent_pool"}  # banco de talentos, não é vaga aberta
_WORKPLACE = {"remote": "Remoto", "hybrid": "Híbrido", "on-site": "Presencial"}


def _get(params: dict) -> dict:
    url = f"{_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def _company(job: dict) -> str:
    # careerPageName às vezes é slogan ("VENHA SER #SANGUELARANJA"); o subdomínio
    # da vaga (onfly.gupy.io) é o nome da empresa.
    host = urllib.parse.urlparse(job.get("jobUrl") or "").hostname or ""
    if host.endswith(".gupy.io") and host.count(".") == 2:
        return host.split(".")[0].replace("-", " ").title()
    return job.get("careerPageName") or "Gupy"


def to_job(job: dict) -> dict:
    workplace = _WORKPLACE.get(job.get("workplaceType") or "", "")
    place = ", ".join(p for p in (job.get("city"), job.get("state")) if p) or "Brasil"
    contract = _CONTRACTS.get(job.get("type") or "", "")
    title = (job.get("name") or "").strip()
    description = re.sub(r"\n{3,}", "\n\n", job.get("description") or "")
    return {
        "id": f"gupy:{job['id']}",
        "title": title,
        "company": _company(job),
        # Modalidade no local: entra na detecção de remoto e na regra de fora da região.
        "location": f"{place} ({workplace})" if workplace else place,
        "link": job.get("jobUrl") or "",
        "description": f"{description}\n\nModalidade: {workplace}\nRegime: {contract}",
        "salary_text": "",
        "employment_type": contract,
        "remote": job.get("workplaceType") == "remote",
        "source": "Gupy",
    }


def fetch(terms: list[str], days: int = 30, limit: int = 50) -> list[dict]:
    """Vagas publicadas nos últimos `days` dias para cada termo, sem repetir."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    found: dict[str, dict] = {}
    for term in terms:
        try:
            data = _get({"jobName": term, "limit": limit, "offset": 0}).get("data", [])
        except Exception as exc:
            logger.error("Gupy '%s' falhou: %s", term, exc)
            continue
        for job in data:
            if job.get("type") in _SKIP_TYPES or (job.get("publishedDate") or "") < cutoff:
                continue
            item = to_job(job)
            found.setdefault(item["id"], item)
        time.sleep(1)
    logger.info("[gupy] %d vagas", len(found))
    return list(found.values())
