"""Vagas do ProgramaThor (programathor.com.br), lidas da listagem pública.

Cada card da listagem já traz título, empresa, local, salário, nível, regime
(CLT/PJ) e tecnologias, então não é preciso abrir a página de cada vaga.
"""
import html
import logging
import re
import time
import urllib.request

logger = logging.getLogger(__name__)

BASE = "https://programathor.com.br"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept-Language": "pt-BR,pt;q=0.9",
}
# Ícone (Font Awesome) que antecede cada informação do card.
_FIELDS = {
    "fa-briefcase": "company",
    "fa-map-marker-alt": "location",
    "fa-money-bill-alt": "salary_text",
    "fa-chart-bar": "level",
    "fa-file-alt": "contract",
}


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def parse_listing(page: str) -> list[dict]:
    jobs = []
    for card in page.split('<div class="cell-list ')[1:]:
        link = re.search(r'href="(/jobs/(\d+)[^"]*)"', card)
        title = re.search(r"<h3[^>]*>(.*?)</h3>", card, re.S)
        if not link or not title:  # anúncios e blocos sem vaga
            continue
        info = {"company": "", "location": "", "salary_text": "", "level": "", "contract": ""}
        for icon, value in re.findall(r"<i class='([^']+)'></i>([^<]*)", card):
            for key_icon, field in _FIELDS.items():
                if key_icon in icon:
                    info[field] = html.unescape(value).strip()
        tags = [html.unescape(t).strip() for t in re.findall(r"tag-list background-gray'>([^<]+)", card)]
        title_text = _text(title.group(1))
        jobs.append({
            "id": f"programathor:{link.group(2)}",
            "title": title_text,
            "company": info["company"] or "ProgramaThor",
            "location": info["location"] or "Brasil",
            "link": BASE + link.group(1),
            # Tecnologias e regime entram no texto para o score e a detecção de contrato.
            "description": f"{title_text}\nTecnologias: {', '.join(tags)}\nRegime: {info['contract']}",
            "salary_text": info["salary_text"],
            "employment_type": info["contract"],
            "level": info["level"],
            "remote": "remoto" in info["location"].lower(),
            "source": "ProgramaThor",
        })
    return jobs


def fetch(paths: list[str]) -> list[dict]:
    """Lê cada listagem (ex.: '/jobs', '/jobs/page/2', '/jobs-php') e junta sem repetir."""
    found: dict[str, dict] = {}
    for path in paths:
        try:
            for job in parse_listing(_get(BASE + path)):
                found.setdefault(job["id"], job)
        except Exception as exc:
            logger.error("ProgramaThor %s falhou: %s", path, exc)
        time.sleep(1)
    logger.info("[programathor] %d vagas", len(found))
    return list(found.values())
