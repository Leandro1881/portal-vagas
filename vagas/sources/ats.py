"""Job boards públicos de ATS: Greenhouse, Lever, Workable e Ashby. Só consulta empresas aprovadas em companies.yaml.
- Greenhouse Job Board API: https://developers.greenhouse.io/job-board.html (GET sem auth)
- Lever Postings API: https://github.com/lever/postings-api ("published postings are publicly viewable")
- Workable: endpoint público citado na help center (www.workable.com/api/accounts/{sub} redireciona para o widget)."""
from __future__ import annotations

from ..normalize import (html_to_text, infer_modalidade, infer_regions_with_title, infer_seniority, make_job,
                         parse_salary_text, to_iso)


def _approved(companies: dict, platform: str) -> list[dict]:
    items = ((companies or {}).get("aprovadas") or {}).get(platform) or []
    return [i if isinstance(i, dict) else {"token": i, "nome": i} for i in items]


# ---------------- Greenhouse ----------------
def normalize_greenhouse(j: dict, company: str) -> dict:
    loc = (j.get("location") or {}).get("name") or None
    desc = html_to_text(j.get("content"))
    sal = parse_salary_text(desc) or {}
    mod = infer_modalidade(loc, desc, title=j.get("title"))
    return make_job(
        source="greenhouse", source_job_id=str(j.get("id")), title=j.get("title"), company=company,
        location=loc, is_remote=(mod == "remoto") if mod else None, modalidade=mod,
        regioes_aceitas=infer_regions_with_title(loc, j.get("title")), seniority_inferida=infer_seniority(j.get("title")),
        salary_min=sal.get("salary_min"), salary_max=sal.get("salary_max"), currency=sal.get("currency"),
        period=sal.get("period"), salary_raw=sal.get("salary_raw"),
        posted_at=to_iso(j.get("first_published") or j.get("updated_at")), url=j.get("absolute_url"),
        description=desc,
    )


def fetch_greenhouse(client, cfg: dict, companies: dict) -> list[dict]:
    ttl = cfg.get("cache_ttl_h", 6) * 3600
    out, errors = [], []
    for c in _approved(companies, "greenhouse"):
        try:
            data = client.get(f"https://boards-api.greenhouse.io/v1/boards/{c['token']}/jobs",
                              params={"content": "true"}, ttl_s=ttl).json()
            out.extend(normalize_greenhouse(j, c.get("nome") or c["token"]) for j in data.get("jobs", []))
        except Exception as e:  # uma empresa falhar não derruba a fonte
            errors.append(f"{c['token']}: {e}")
    if errors:
        out.append({"__errors__": errors})
    return out


# ---------------- Lever ----------------
_LEVER_PERIOD = {"per-year-salary": "year", "per-month-salary": "month", "per-hour-wage": "hour"}
_LEVER_MOD = {"remote": "remoto", "hybrid": "hibrido", "on-site": "presencial", "onsite": "presencial"}


def normalize_lever(j: dict, company: str) -> dict:
    cats = j.get("categories") or {}
    locs = cats.get("allLocations") or ([cats["location"]] if cats.get("location") else [])
    loc = "; ".join(locs) or None
    parts = [j.get("descriptionPlain") or html_to_text(j.get("description"))]
    for lst in j.get("lists") or []:
        parts.append(f"{lst.get('text', '')}:")
        parts.append(html_to_text(lst.get("content")))
    parts.append(j.get("additionalPlain") or "")
    desc = "\n".join(p for p in parts if p).strip()
    sr = j.get("salaryRange") or {}
    if sr.get("currency") and sr.get("interval") in _LEVER_PERIOD and (sr.get("min") or sr.get("max")):
        sal = {"salary_min": sr.get("min"), "salary_max": sr.get("max"), "currency": sr["currency"],
               "period": _LEVER_PERIOD[sr["interval"]],
               "salary_raw": j.get("salaryDescriptionPlain") or f"{sr.get('min')}-{sr.get('max')} {sr['currency']} {sr['interval']}"}
    else:
        sal = parse_salary_text(j.get("salaryDescriptionPlain")) or parse_salary_text(desc) or {}
    mod = infer_modalidade(loc, desc, _LEVER_MOD.get((j.get("workplaceType") or "").lower()), j.get("text"))
    return make_job(
        source="lever", source_job_id=j.get("id"), title=j.get("text"), company=company, location=loc,
        is_remote=(mod == "remoto") if mod else None, modalidade=mod,
        regioes_aceitas=infer_regions_with_title(loc, j.get("text"), j.get("country")), seniority_inferida=infer_seniority(j.get("text")),
        salary_min=sal.get("salary_min"), salary_max=sal.get("salary_max"), currency=sal.get("currency"),
        period=sal.get("period"), salary_raw=sal.get("salary_raw"), posted_at=to_iso(j.get("createdAt")),
        url=j.get("hostedUrl"), description=desc,
    )


def fetch_lever(client, cfg: dict, companies: dict) -> list[dict]:
    ttl = cfg.get("cache_ttl_h", 6) * 3600
    out, errors = [], []
    for c in _approved(companies, "lever"):
        try:
            data = client.get(f"https://api.lever.co/v0/postings/{c['token']}", params={"mode": "json"}, ttl_s=ttl).json()
            out.extend(normalize_lever(j, c.get("nome") or c["token"]) for j in data)
        except Exception as e:
            errors.append(f"{c['token']}: {e}")
    if errors:
        out.append({"__errors__": errors})
    return out


# ---------------- Workable ----------------
def normalize_workable(j: dict, company: str) -> dict:
    locs = j.get("locations") or []
    loc_parts = [", ".join(x for x in (l.get("city"), l.get("region"), l.get("country")) if x) for l in locs if not l.get("hidden")]
    if not loc_parts:
        loc_parts = [", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)]
    loc = "; ".join(p for p in loc_parts if p) or None
    desc = html_to_text(j.get("description"))
    sal = parse_salary_text(desc) or {}
    hint = "remoto" if j.get("telecommuting") else None
    mod = infer_modalidade(loc, desc, hint, j.get("title"))
    return make_job(
        source="workable", source_job_id=j.get("shortcode"), title=j.get("title"), company=company, location=loc,
        is_remote=(mod == "remoto") if mod else None, modalidade=mod,
        regioes_aceitas=infer_regions_with_title(loc, j.get("title")),
        seniority_inferida=infer_seniority(j.get("title")),
        salary_min=sal.get("salary_min"), salary_max=sal.get("salary_max"), currency=sal.get("currency"),
        period=sal.get("period"), salary_raw=sal.get("salary_raw"),
        posted_at=to_iso(j.get("published_on") or j.get("created_at")), url=j.get("url") or j.get("shortlink"),
        description=desc,
    )


def fetch_workable(client, cfg: dict, companies: dict) -> list[dict]:
    ttl = cfg.get("cache_ttl_h", 6) * 3600
    out, errors = [], []
    for c in _approved(companies, "workable"):
        try:
            data = client.get(f"https://apply.workable.com/api/v1/widget/accounts/{c['token']}",
                              params={"details": "true"}, ttl_s=ttl).json()
            out.extend(normalize_workable(j, c.get("nome") or data.get("name") or c["token"]) for j in data.get("jobs", []))
        except Exception as e:
            errors.append(f"{c['token']}: {e}")
    if errors:
        out.append({"__errors__": errors})
    return out


# ---------------- Ashby ----------------
# Public Job Posting API: https://developers.ashbyhq.com/docs/public-job-posting-api (GET sem auth, lida em 2026-12-09)
_ASHBY_MOD = {"Remote": "remoto", "Hybrid": "hibrido", "OnSite": "presencial"}
_ASHBY_PERIOD = {"1 YEAR": "year", "1 MONTH": "month", "1 HOUR": "hour"}


def _ashby_salary(j: dict) -> dict:
    """Só usa salário que a empresa mostra no anúncio (shouldDisplayCompensationOnJobPostings)."""
    if not j.get("shouldDisplayCompensationOnJobPostings"):
        return {}
    comp = j.get("compensation") or {}
    for c in comp.get("summaryComponents") or []:
        period = _ASHBY_PERIOD.get(c.get("interval") or "")
        if c.get("compensationType") == "Salary" and c.get("currencyCode") and period and (c.get("minValue") or c.get("maxValue")):
            return {"salary_min": c.get("minValue"), "salary_max": c.get("maxValue"), "currency": c["currencyCode"],
                    "period": period, "salary_raw": comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary")}
    return {}


def normalize_ashby(j: dict, company: str) -> dict:
    locs = [j.get("location")] + [s.get("location") for s in j.get("secondaryLocations") or []]
    loc = "; ".join(l for l in locs if l) or None
    desc = j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml"))
    sal = _ashby_salary(j) or parse_salary_text(desc) or {}
    mod = infer_modalidade(loc, desc, _ASHBY_MOD.get(j.get("workplaceType") or ""), j.get("title"))
    return make_job(
        source="ashby", source_job_id=j.get("id"), title=j.get("title"), company=company, location=loc,
        is_remote=(mod == "remoto") if mod else None, modalidade=mod,
        regioes_aceitas=infer_regions_with_title(loc, j.get("title")), seniority_inferida=infer_seniority(j.get("title")),
        salary_min=sal.get("salary_min"), salary_max=sal.get("salary_max"), currency=sal.get("currency"),
        period=sal.get("period"), salary_raw=sal.get("salary_raw"), posted_at=to_iso(j.get("publishedAt")),
        url=j.get("jobUrl"), description=desc,
    )


def fetch_ashby(client, cfg: dict, companies: dict) -> list[dict]:
    ttl = cfg.get("cache_ttl_h", 6) * 3600
    out, errors = [], []
    for c in _approved(companies, "ashby"):
        try:
            data = client.get(f"https://api.ashbyhq.com/posting-api/job-board/{c['token']}",
                              params={"includeCompensation": "true"}, ttl_s=ttl).json()
            out.extend(normalize_ashby(j, c.get("nome") or c["token"]) for j in data.get("jobs", []) if j.get("isListed", True))
        except Exception as e:
            errors.append(f"{c['token']}: {e}")
    if errors:
        out.append({"__errors__": errors})
    return out
