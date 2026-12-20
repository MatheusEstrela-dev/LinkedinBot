"""Vagas do Vagas de Programador (vagasdeprogramador.com.br), parte do Vagas PJ.

O site publica TODAS as vagas abertas num único Markdown feito para leitura
automática (llms-full.txt, linkado no <head> e liberado no robots.txt):

    ## Título · Empresa
    - URL: https://www.vagaspj.com.br/vaga-externa/22101/...
    - Presencial · Pleno · São Paulo, SP · Desenvolvimento
    - Resumo: ...

Todas as vagas do site são PJ.
"""
import logging
import re
import urllib.request

logger = logging.getLogger(__name__)

URL = "https://vagasdeprogramador.com.br/llms-full.txt"
_HEADERS = {"User-Agent": "linkedinbot (+https://github.com/MatheusEstrela-dev/LinkedinBot)"}
_MODELS = {"remoto", "híbrido", "hibrido", "presencial"}


def parse(markdown: str) -> list[dict]:
    jobs = []
    for block in re.split(r"^## ", markdown, flags=re.M)[1:]:
        header, _, body = block.partition("\n")
        title, _, company = header.rpartition(" · ")
        if not title:
            title, company = header, ""
        url = re.search(r"^- URL:\s*(\S+)", body, re.M)
        meta = re.search(r"^- (?!URL:|Resumo:)(.+)$", body, re.M)
        summary = re.search(r"^- Resumo:\s*(.+)$", body, re.M)
        if not url:
            continue
        parts = [p.strip() for p in (meta.group(1).split(" · ") if meta else [])]
        model = parts[0] if parts and parts[0].lower() in _MODELS else ""
        level = parts[1] if len(parts) > 1 and parts[1].lower() != "não informado" else ""
        city = parts[2] if len(parts) > 2 else ""
        # Dois formatos de link: vagaspj.com.br/vaga-externa/22306/... e
        # vagasdeprogramador.com.br/vaga/<slug>-404041961
        job_id = re.search(r"/vaga-externa/(\d+)|-(\d+)/?$", url.group(1))
        place = city or "Brasil"
        jobs.append({
            "id": f"vagaspj:{(job_id.group(1) or job_id.group(2)) if job_id else url.group(1)}",
            "title": title.strip(),
            "company": company.strip() or "Vagas PJ",
            "location": f"{place} ({model})" if model else place,
            "link": url.group(1),
            "description": f"{summary.group(1) if summary else ''}\nModalidade: {model}\nRegime: PJ",
            "salary_text": "",
            "employment_type": "PJ",
            "level": level,
            "remote": model.lower() == "remoto",
            "source": "Vagas de Programador",
        })
    return jobs


def fetch() -> list[dict]:
    try:
        req = urllib.request.Request(URL, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=30) as resp:
            jobs = parse(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        logger.error("Vagas de Programador falhou: %s", exc)
        return []
    logger.info("[vagasdeprogramador] %d vagas", len(jobs))
    return jobs
