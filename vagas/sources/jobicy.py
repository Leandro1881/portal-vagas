"""Jobicy - API pública documentada em https://jobicy.com/jobs-rss-feed e https://github.com/Jobicy/remote-jobs-api
(lida em 2026-12-09).

Regras que este módulo segue:
- crédito e link para a vaga no Jobicy: a URL da vaga é a `url` da API e o card mostra "Fonte: Jobicy";
- "Start a new automated pass no more than once per hour": cache mínimo de 1 h, respeitado até no --forcar;
- páginas seguidas pelo `nextCursor`, em sequência, até `max_pages`;
- a API só devolve vagas dos últimos 7 dias; sumir dela não significa vaga fechada.
"""
from __future__ import annotations

from ..normalize import html_to_text, infer_seniority, make_job, regions_from_countries, to_iso

NAME = "jobicy"
LABEL = "Jobicy"
API = "https://jobicy.com/api/jobs"

_PERIOD = {"yearly": "year", "annual": "year", "monthly": "month", "hourly": "hour"}
_LEVEL = {"Senior": "senior", "Midweight": "pleno", "Junior": "junior", "Entry-level": "junior", "Director": "gestao"}


def normalize(j: dict) -> dict:
    geo = j.get("jobGeo") or None
    title = j.get("jobTitle")
    period = _PERIOD.get((j.get("salaryPeriod") or "").lower())
    sal = {}
    if (j.get("salaryMin") or j.get("salaryMax")) and j.get("salaryCurrency") and period:
        sal = {"salary_min": float(j["salaryMin"]) if j.get("salaryMin") else None,
               "salary_max": float(j["salaryMax"]) if j.get("salaryMax") else None,
               "currency": j["salaryCurrency"], "period": period,
               "salary_raw": f"{j.get('salaryMin') or ''}-{j.get('salaryMax') or ''} {j['salaryCurrency']} {j.get('salaryPeriod')}"}
    return make_job(
        source=NAME, source_job_id=str(j.get("id")), title=title, company=j.get("companyName"),
        location=geo, is_remote=True, modalidade="remoto",
        regioes_aceitas=regions_from_countries(geo.split(",")) if geo else None,
        seniority_inferida=infer_seniority(title, _LEVEL.get(j.get("jobLevel") or "")),
        salary_min=sal.get("salary_min"), salary_max=sal.get("salary_max"), currency=sal.get("currency"),
        period=sal.get("period"), salary_raw=sal.get("salary_raw"), posted_at=to_iso(j.get("pubDate")),
        url=j.get("url"), description=html_to_text(j.get("jobDescription")),
    )


def fetch(client, cfg: dict, companies: dict) -> list[dict]:
    ttl = max(cfg.get("cache_ttl_h", 6), 1) * 3600  # nunca menos de 1 h entre coletas
    params = {"count": 100, "geo": cfg.get("geo", "latam,brazil")}
    out, seen = [], set()
    for _ in range(cfg.get("max_pages", 3)):
        data = client.get(API, params=params, ttl_s=ttl).json()
        for j in data.get("jobs", []):
            if j.get("id") not in seen:
                seen.add(j.get("id"))
                out.append(normalize(j))
        if not data.get("hasMore") or not data.get("nextCursor"):
            break
        params = {**params, "cursor": data["nextCursor"]}
    return out
