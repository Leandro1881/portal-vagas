"""Gera site/index.html auto-contido (HTML + CSS + JS vanilla, dados embutidos em JSON)."""
from __future__ import annotations

import json
from pathlib import Path

from .sources import LABELS

TEMPLATE = Path(__file__).with_name("template.html")
SITE_FIELDS = ["id", "source", "title", "company", "location", "is_remote", "modalidade", "regioes_aceitas",
               "seniority_inferida", "salary_min", "salary_max", "currency", "period", "salary_raw", "posted_at",
               "url", "stack_tags", "first_seen_at", "last_seen_at", "status", "trilhas", "score", "score_detalhe"]


def build_payload(jobs: list[dict], cfg: dict, generated_at: str, run_summary: dict) -> dict:
    return {
        "generated_at": generated_at,
        "fontes": LABELS,
        "trilhas": {k: v.get("descricao", k) for k, v in cfg["trilhas"].items()},
        "run": run_summary,
        "jobs": [{k: j.get(k) for k in SITE_FIELDS} for j in jobs],
    }


def render(jobs: list[dict], cfg: dict, generated_at: str, run_summary: dict, out_path: str | Path) -> Path:
    payload = build_payload(jobs, cfg, generated_at, run_summary)
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/{}", data)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
