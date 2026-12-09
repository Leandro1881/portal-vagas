"""Get on Board - Public API (sem key). Docs: https://www.getonbrd.com/api-doc.html
Termos (ToS 7.1): mostrar "Get on Board" como fonte, linkar public_url, não alterar título/empresa/salário/local,
análise própria separada e rotulada, atualizar a cada <= 24h."""
from __future__ import annotations

from ..normalize import html_to_text, infer_regions, infer_seniority, make_job, to_iso

URL = "https://www.getonbrd.com/api/v0/search/jobs"
NAME = "getonboard"
LABEL = "Get on Board"
SENIORITY = {"1": "junior", "2": "junior", "3": "pleno", "4": "senior", "5": "especialista"}
MODALIDADE = {"fully_remote": "remoto", "remote_local": "remoto", "temporarily_remote": "presencial",
              "hybrid": "hibrido", "no_remote": "presencial"}
EXPAND = ["company", "location_regions", "location_tenants", "location_cities"]


def _names(rel) -> list[str]:
    data = (rel or {}).get("data") or []
    if isinstance(data, dict):
        data = [data]
    return [d["attributes"]["name"] for d in data if isinstance(d, dict) and d.get("attributes", {}).get("name")]


def normalize(item: dict) -> dict:
    a = item.get("attributes", {})
    modality = a.get("remote_modality")
    regions_rel = _names(a.get("location_regions"))
    countries_rel = _names(a.get("location_tenants"))
    cities = _names(a.get("location_cities"))
    countries = [c for c in (a.get("countries") or []) if c and c.lower() != "remote"]
    if modality == "fully_remote":
        location = "Remote (fully remote)"
        regions = ["Anywhere"]  # a doc da API: fully_remote limpa regiões/países/cidades
    else:
        parts = regions_rel + countries_rel + cities + countries
        location = ", ".join(dict.fromkeys(parts)) or None
        regions = infer_regions(location)
    if modality == "remote_local" and location:
        location = f"Remote ({location})"
    elif modality == "hybrid" and location:
        location = f"Hybrid ({location})"
    company = (((a.get("company") or {}).get("data") or {}).get("attributes") or {}).get("name")
    sen_id = str((((a.get("seniority") or {}).get("data")) or {}).get("id", ""))
    lo, hi = a.get("min_salary"), a.get("max_salary")
    # A API não informa moeda nem período: valores só como texto bruto (regra: nunca inventar).
    raw_sal = None
    if lo or hi:
        raw_sal = f"{lo or '?'}–{hi or '?'} (moeda/período não informados pela API)"
    desc_parts = [a.get("description_headline") or "", html_to_text(a.get("description")),
                  a.get("functions_headline") or "", html_to_text(a.get("functions"))]
    if a.get("desirable"):
        desc_parts += ["Nice to have:", html_to_text(a.get("desirable"))]
    desc_parts.append(html_to_text(a.get("projects")))
    return make_job(
        source=NAME, source_job_id=str(item.get("id")), title=a.get("title"), company=company,
        location=location, is_remote=modality in ("fully_remote", "remote_local"),
        modalidade=MODALIDADE.get(modality), regioes_aceitas=regions,
        seniority_inferida=infer_seniority(a.get("title"), SENIORITY.get(sen_id)),
        salary_raw=raw_sal, posted_at=to_iso(a.get("published_at")),
        url=(item.get("links") or {}).get("public_url"),
        description="\n".join(p for p in desc_parts if p).strip(),
    )


def fetch(client, cfg: dict, companies: dict) -> list[dict]:
    ttl = cfg.get("cache_ttl_h", 6) * 3600
    per_page = min(int(cfg.get("per_page", 100)), 120)
    seen, out = set(), []
    for q in cfg.get("queries", ["data engineer"]):
        page, total = 1, 1
        while page <= total and page <= cfg.get("max_pages", 3):
            params = {"query": q, "per_page": per_page, "page": page, "expand[]": EXPAND}
            data = client.get(URL, params=params, ttl_s=ttl).json()
            total = (data.get("meta") or {}).get("total_pages", 1)
            for item in data.get("data", []):
                if item.get("id") not in seen:
                    seen.add(item.get("id"))
                    out.append(normalize(item))
            page += 1
    return out
