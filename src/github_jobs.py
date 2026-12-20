"""Vagas publicadas como issues em repositórios de comunidade no GitHub.

Ex.: backend-br/vagas, phpdevbr/vagas. Cada vaga é uma issue; o formulário da
backend-br gera o corpo em seções "### Título" e aplica labels de nível, regime,
modelo de trabalho e tecnologias. API REST pública do GitHub, sem scraping.
"""
import json
import logging
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

_API = "https://api.github.com/repos/{repo}/issues"
_LEVELS = {"estagiário", "estagiario", "júnior", "junior", "pleno", "sênior", "senior", "especialista"}
_WORK_MODELS = {"remoto", "híbrido", "hibrido", "presencial"}


def _get(url: str) -> list:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "linkedinbot"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:  # sem token o limite é 60 req/h por IP, dividido com todo o runner
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def _sections(body: str) -> dict[str, str]:
    """Corpo do issue form: '### Cabeçalho\\n\\nvalor' → {'cabeçalho': 'valor'}."""
    found: dict[str, str] = {}
    for part in re.split(r"^###\s+", body or "", flags=re.M)[1:]:
        heading, _, value = part.partition("\n")
        value = value.strip()
        found[heading.strip().lower()] = "" if value == "_No response_" else value
    return found


def _first(sections: dict, *headings: str) -> str:
    for h in headings:
        if sections.get(h):
            return sections[h]
    return ""


def _company(title: str, sections: dict, repo: str) -> str:
    # Título no padrão "[Remoto] Desenvolvedor PHP na Empresa X" / "... at Company".
    m = re.search(r"\s(?:na|no|at|@)\s+([^\[\]()|]+)$", title, re.I)
    if m:
        return m.group(1).strip()
    about = _first(sections, "sobre a empresa", "about the company")
    if about:  # só quando a seção é curta, tipo "ACME Tecnologia"
        first_line = re.sub(r"[*_#>\[\]]", "", about.splitlines()[0]).strip()
        if 0 < len(first_line) <= 40:
            return first_line
    return repo


def to_job(issue: dict, repo: str) -> dict:
    title = issue.get("title") or ""
    body = issue.get("body") or ""
    labels = [label["name"] for label in issue.get("labels", [])]
    lower = {label.lower() for label in labels}
    sections = _sections(body)

    work_model = next((label for label in labels if label.lower() in _WORK_MODELS), "")
    location = _first(sections, "localização", "location") or work_model or "Brasil"
    level = next((label for label in labels if label.lower() in _LEVELS), "") \
        or _first(sections, "nível", "level")
    contract = ", ".join(label for label in labels if label.upper() in ("CLT", "PJ")) \
        or _first(sections, "regime de contratação", "contract type")

    company = _company(title, sections, repo)
    clean_title = re.sub(r"^\s*\[[^\]]+\]\s*", "", title).strip() or title
    # "Desenvolvedor PHP na ACME" → "Desenvolvedor PHP" (a empresa já vai depois do travessão).
    clean_title = re.sub(r"\s(?:na|no|at|@)\s+" + re.escape(company) + r"\s*$", "", clean_title, flags=re.I)

    return {
        "id": f"gh:{repo}#{issue['number']}",
        "title": clean_title,
        "company": company,
        "location": location,
        "link": issue.get("html_url", ""),
        # Labels entram no texto: "PHP", "Laravel", "CLT" contam no score e no contrato.
        "description": f"{body}\n\nTags: {', '.join(labels)}",
        "salary_text": _first(sections, "faixa salarial", "salary range"),
        "employment_type": contract,
        "level": level,
        "remote": "remoto" in lower or "remote" in lower or work_model.lower() == "remoto",
        "source": repo,
    }


def fetch(repo: str, label: str | None = None, days: int = 7, limit: int = 50) -> list[dict]:
    """Issues abertas criadas nos últimos `days` dias (só as com `label`, se informado)."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    query = {"state": "open", "sort": "created", "direction": "desc",
             "since": since, "per_page": limit}
    if label:
        query["labels"] = label
    url = f"{_API.format(repo=repo)}?{urllib.parse.urlencode(query)}"
    try:
        issues = _get(url)
    except Exception as exc:
        logger.error("GitHub %s falhou: %s", repo, exc)
        return []
    jobs = []
    for issue in issues:
        # `since` filtra por atualização; mantém só as criadas na janela. PRs também vêm em /issues.
        if "pull_request" in issue or (issue.get("created_at") or "") < since:
            continue
        jobs.append(to_job(issue, repo))
    logger.info("[github] %s: %d vagas", repo, len(jobs))
    return jobs
