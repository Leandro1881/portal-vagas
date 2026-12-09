"""Remotive - API pública documentada: https://github.com/remotive-com/remote-jobs-api
Termos: citar Remotive como fonte + link para a URL da Remotive; no máx. 4 chamadas/dia."""
from __future__ import annotations

from ..normalize import html_to_text, infer_regions, infer_seniority, make_job, parse_salary_text, to_iso

URL = "https://remotive.com/api/remote-jobs"
NAME = "remotive"
LABEL = "Remotive"


def normalize(j: dict) -> dict:
    loc = j.get("candidate_required_location") or None
    raw_sal = (j.get("salary") or "").strip() or None
    sal = parse_salary_text(raw_sal) or {}
    return make_job(
        source=NAME, source_job_id=str(j.get("id")) if j.get("id") is not None else None,
        title=j.get("title"), company=j.get("company_name"), location=loc,
        is_remote=True, modalidade="remoto",  # a Remotive só publica vagas remotas
        regioes_aceitas=infer_regions(loc), seniority_inferida=infer_seniority(j.get("title")),
        salary_min=sal.get("salary_min"), salary_max=sal.get("salary_max"),
        currency=sal.get("currency"), period=sal.get("period"), salary_raw=raw_sal,
        posted_at=to_iso(j.get("publication_date")), url=j.get("url"),
        description=html_to_text(j.get("description")),
    )


def fetch(client, cfg: dict, companies: dict) -> list[dict]:
    ttl = cfg.get("cache_ttl_h", 6) * 3600
    # Em 2026-12 a API pública ignora category/search/limit e devolve só as ~15 vagas mais recentes:
    # 1 chamada por execução basta (a Remotive pede no máximo 4/dia).
    data = client.get(URL, params={"category": cfg.get("category", "data")}, ttl_s=ttl).json()
    return [normalize(j) for j in data.get("jobs", [])]
