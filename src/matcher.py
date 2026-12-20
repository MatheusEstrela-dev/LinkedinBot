import re

# Palavras inteiras no título (evita "Mindgruve" → mid, "Internacional" → intern).
_SENIORITY_KEYWORDS = {
    "junior": ["junior", "júnior", "jr", "entry", "estágio", "estagiário", "trainee", "intern", "internship"],
    "pleno":  ["pleno", "mid", "middle", "mid-level", "ii", "2"],
    "senior": ["senior", "sênior", "sr", "lead", "staff", "principal", "architect", "especialista", "iii"],
}

_ADJACENT = {
    "junior": {"junior", "pleno"},
    "pleno":  {"junior", "pleno", "senior"},
    "senior": {"pleno", "senior"},
}


def score(job: dict, profile: dict) -> tuple[int, dict]:
    """Return (total_score, breakdown) for a job against the profile."""
    breakdown: dict = {}

    skills_score, matched, missing = _score_skills(job, profile)
    seniority_score             = _score_seniority(job, profile)
    location_score              = _score_location(job, profile)
    salary_score                = _score_salary(job, profile)

    total = skills_score + seniority_score + location_score + salary_score

    # Vaga fora da stack (nenhuma core skill citada, com descrição lida): no máximo 40,
    # para nível/local bons não empurrarem vagas de .NET/Java acima do corte.
    core = {c.lower() for c in profile.get("core_skills", [])}
    off_stack = bool(core) and bool(job.get("description")) and not any(
        s.lower() in core for s in matched)
    if off_stack:
        total = min(total, 40)
    breakdown["off_stack"] = off_stack

    # Presencial/híbrida em outra cidade: no máximo 40. Só quando a vaga DIZ que é
    # presencial/híbrida: no LinkedIn, vaga remota às vezes vem com a cidade da
    # empresa no local e sem a palavra "remoto".
    on_site_text = " ".join(job.get(k) or "" for k in ("location", "title", "description")).lower()
    says_on_site = re.search(r"presencial|h[íi]brid|hybrid|on-?site", on_site_text) is not None
    out_of_region = (not job.get("remote") and location_score == 0 and says_on_site
                     and bool(profile.get("location")))
    if out_of_region:
        total = min(total, 40)
    breakdown["out_of_region"] = out_of_region

    breakdown["skills_score"]    = skills_score
    breakdown["seniority_score"] = seniority_score
    breakdown["location_score"]  = location_score
    breakdown["salary_score"]    = salary_score
    breakdown["matched_skills"]  = matched
    breakdown["missing_skills"]  = missing

    return total, breakdown


# Termos que contam como a mesma skill (ecossistema). Chave = skill do perfil em minúsculas.
_ALIASES = {
    "php":        ["php", "laravel", "symfony", "codeigniter", "composer", "phpunit"],
    "laravel":    ["laravel", "lumen", "livewire", "filament", "eloquent", "inertia"],
    "javascript": ["javascript", "js", "typescript", "vue", "vue.js", "vuejs", "react", "node.js", "nodejs"],
    "sql":        ["sql", "mysql", "mariadb"],
    "postgresql": ["postgresql", "postgres"],
    "rest api":   ["rest api", "restful", "api rest", "apis rest"],
    "css":        ["css", "tailwind", "bootstrap", "sass"],
    "linux":      ["linux", "ubuntu"],
}


def _mentions(term: str, text: str) -> bool:
    return re.search(r"(?<![\w.])" + re.escape(term) + r"(?![\w])", text) is not None


def _score_skills(job: dict, profile: dict) -> tuple[int, list, list]:
    """Até 40 pts: 25 pela stack principal (core_skills) + 15 pelas demais skills."""
    description = (job.get("description") or "").lower()
    title       = (job.get("title") or "").lower()
    text        = description + " " + title

    user_skills = profile.get("skills", [])
    if not user_skills:
        return 20, [], []

    matched = [s for s in user_skills
               if any(_mentions(t, text) for t in _ALIASES.get(s.lower(), [s.lower()]))]
    missing = [s for s in user_skills if s not in matched]

    core = {c.lower() for c in profile.get("core_skills", [])}
    core_hits  = [s for s in matched if s.lower() in core]
    extra_hits = [s for s in matched if s.lower() not in core]

    core_pts = 0 if not core_hits else 18 if len(core_hits) == 1 else 25
    extra_pts = min(15, 3 * len(extra_hits))
    if not description:  # sem descrição (LinkedIn limitou) — não dá pra saber: neutro
        extra_pts = max(extra_pts, 7)
    return core_pts + extra_pts, matched, missing


def _score_seniority(job: dict, profile: dict) -> int:
    title = (job.get("title") or "").lower()
    target = profile.get("seniority", "pleno")

    # Fontes com nível estruturado (label "Pleno" no GitHub, etc.) completam o título.
    detected = _detect_seniority(title) or _detect_seniority((job.get("level") or "").lower())
    if detected is None:
        return 15  # não dá pra saber — neutro

    if detected == target:
        return 30
    if detected in _ADJACENT.get(target, set()):
        return 15
    return 0


def _detect_seniority(title: str) -> str | None:
    words = re.findall(r"[a-zà-ÿ0-9]+(?:-[a-z]+)?", title)
    for level, keywords in _SENIORITY_KEYWORDS.items():
        if any(kw in words for kw in keywords):
            return level
    return None


def _score_location(job: dict, profile: dict) -> int:
    if job.get("remote"):
        return 20

    place = (job.get("location") or "").lower()
    user_city = (profile.get("location") or "").lower()

    if user_city and user_city in place:
        return 20
    if profile.get("accept_remote") and ("remote" in place or "remoto" in place):
        return 20
    return 0


def _score_salary(job: dict, profile: dict) -> int:
    salary = job.get("salary_brl")  # faixa mensal já convertida para reais
    min_s = profile.get("min_salary")
    max_s = profile.get("max_salary")

    if salary is None or min_s is None or max_s is None:
        return 5  # sem informação — neutro

    lo, hi = salary
    if hi >= min_s:  # dentro da faixa ou pagando acima dela
        return 10
    return 0         # paga menos do que o mínimo
