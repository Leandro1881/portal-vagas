"""Himalayas - API pública documentada em https://himalayas.app/api (lida em 2026-12-09).

Regras que este módulo segue (Termos, cláusula 113, e a página da API):
- uso pessoal permitido sem pedir autorização; sem chave a API tem limite menor (sem número publicado);
- candidatura sempre pelo `applicationLink` da API (é o link da vaga no site);
- o card mostra "Fonte: Himalayas" com link para a vaga no Himalayas (atribuição exigida);
- vagas expiradas (`expiryDate` no passado) são descartadas;
- as vagas não são repassadas a outros job boards ou feeds.
O robots.txt bloqueia `/jobs*&page=`: por isso só a página 1 de cada busca é lida.
"""
from __future__ import annotations

import time

from ..normalize import html_to_text, infer_regions, infer_seniority, make_job, to_iso

NAME = "himalayas"
LABEL = "Himalayas"
API = "https://himalayas.app/jobs/api/search"

_PERIOD = {"annual": "year", "monthly": "month", "hourly": "hour"}
_SENIORITY = {"Entry-level": "junior", "Mid-level": "pleno", "Senior": "senior", "Manager": "gestao",
              "Director": "gestao", "Executive": "gestao"}


def regions_from_restrictions(restr: list[str] | None) -> list[str] | None:
    """Lista vazia = aberta a qualquer país. Brasil + 2 ou mais países = vaga regional (LATAM)."""
    if not restr:
        return ["Worldwide"]
    if "Brazil" in restr and len(restr) >= 3:
        return ["LATAM"]
    return infer_regions(", ".join(restr))


def normalize(j: dict) -> dict:
    restr = j.get("locationRestrictions") or []
    location = ", ".join(restr[:6]) + (f" e mais {len(restr) - 6}" if len(restr) > 6 else "") if restr else "Worldwide"
    title = j.get("title")
    sal = {}
    period = _PERIOD.get(j.get("salaryPeriod") or "")
    # salaryPeriod vem "annual" por padrão mesmo sem salário: só usa com valor e moeda informados
    if (j.get("minSalary") or j.get("maxSalary")) and j.get("currency") and period:
        sal = {"salary_min": j.get("minSalary"), "salary_max": j.get("maxSalary"), "currency": j["currency"],
               "period": period,
               "salary_raw": f"{j.get('minSalary') or ''}-{j.get('maxSalary') or ''} {j['currency']} {j.get('salaryPeriod')}"}
    hint = next((_SENIORITY[s] for s in (j.get("seniority") or []) if s in _SENIORITY), None)
    return make_job(
        source=NAME, source_job_id=j.get("guid") or j.get("applicationLink"), title=title,
        company=j.get("companyName"), location=location, is_remote=True, modalidade="remoto",
        regioes_aceitas=regions_from_restrictions(restr), seniority_inferida=infer_seniority(title, hint),
        salary_min=sal.get("salary_min"), salary_max=sal.get("salary_max"), currency=sal.get("currency"),
        period=sal.get("period"), salary_raw=sal.get("salary_raw"), posted_at=to_iso(j.get("pubDate")),
        url=j.get("applicationLink") or j.get("guid"), description=html_to_text(j.get("description")),
    )


def expired(j: dict, now: float | None = None) -> bool:
    exp = j.get("expiryDate")
    try:
        return exp is not None and float(exp) < (now or time.time())
    except (TypeError, ValueError):
        return False


def fetch(client, cfg: dict, companies: dict) -> list[dict]:
    ttl = cfg.get("cache_ttl_h", 6) * 3600
    out, seen = [], set()
    for q in cfg.get("queries", []):
        params = {"q": q, "sort": "recent"}
        if cfg.get("country"):
            params["country"] = cfg["country"]
        for j in client.get(API, params=params, ttl_s=ttl).json().get("jobs", []):
            key = j.get("guid") or j.get("applicationLink")
            if key in seen or expired(j):
                continue
            seen.add(key)
            out.append(normalize(j))
    return out
