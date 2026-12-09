"""We Work Remotely - feeds RSS públicos. Ligada: ToS confirmado pelo dono do projeto no navegador em 2026-12-08 (o Cloudflare bloqueia leitura automatizada dos termos)."""
from __future__ import annotations

import feedparser

from ..normalize import html_to_text, infer_regions_with_title, infer_seniority, make_job, parse_salary_text, restrict_generic_regions, to_iso

NAME = "weworkremotely"
LABEL = "We Work Remotely"


def normalize(e) -> dict:
    raw_title = e.get("title") or ""
    company, title = (raw_title.split(":", 1) + [""])[:2] if ":" in raw_title else (None, raw_title)
    region = e.get("region") or None
    country = e.get("country") or None
    desc = html_to_text(e.get("summary") or e.get("description"))
    sal = parse_salary_text(desc) or {}
    published = e.get("published_parsed")
    posted = to_iso(f"{published.tm_year:04d}-{published.tm_mon:02d}-{published.tm_mday:02d}T{published.tm_hour:02d}:{published.tm_min:02d}:00") if published else None
    return make_job(
        source=NAME, source_job_id=e.get("id") or e.get("link"), title=(title or "").strip() or None,
        company=(company or "").strip() or None, location=region, is_remote=True, modalidade="remoto",
        regioes_aceitas=restrict_generic_regions(infer_regions_with_title(region, title, country), desc), seniority_inferida=infer_seniority(title),
        salary_min=sal.get("salary_min"), salary_max=sal.get("salary_max"), currency=sal.get("currency"),
        period=sal.get("period"), salary_raw=sal.get("salary_raw"), posted_at=posted, url=e.get("link"),
        description=desc,
    )


def fetch(client, cfg: dict, companies: dict) -> list[dict]:
    ttl = cfg.get("cache_ttl_h", 6) * 3600
    out, seen = [], set()
    for url in cfg.get("feeds", []):
        feed = feedparser.parse(client.get(url, ttl_s=ttl).text)
        for e in feed.entries:
            if e.get("link") not in seen:
                seen.add(e.get("link"))
                out.append(normalize(e))
    return out
