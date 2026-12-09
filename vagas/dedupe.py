"""Dedupe por URL canônica e por empresa+título. Fica a versão de maior nota (empate: fonte direta da empresa)."""
from __future__ import annotations

from .normalize import canonical_url, dedupe_key

# Preferência em empate: ATS da própria empresa > agregadores.
SOURCE_RANK = {"greenhouse": 0, "lever": 0, "workable": 0, "getonboard": 1, "remotive": 2, "weworkremotely": 2}


def _better(a: dict, b: dict) -> dict:
    ka = (a.get("score") or 0, -SOURCE_RANK.get(a["source"], 9))
    kb = (b.get("score") or 0, -SOURCE_RANK.get(b["source"], 9))
    return a if ka >= kb else b


def dedupe(jobs: list[dict]) -> tuple[list[dict], int]:
    by_url: dict[str, dict] = {}
    no_url = []
    for j in jobs:
        u = canonical_url(j.get("url"))
        if not u:
            no_url.append(j)
        else:
            by_url[u] = _better(by_url[u], j) if u in by_url else j
    by_key: dict[str, dict] = {}
    rest = []
    for j in list(by_url.values()) + no_url:
        k = dedupe_key(j.get("company"), j.get("title"))
        if not k:
            rest.append(j)
        else:
            by_key[k] = _better(by_key[k], j) if k in by_key else j
    out = list(by_key.values()) + rest
    return out, len(jobs) - len(out)
