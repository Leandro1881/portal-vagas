"""Filtros de título e de trilha (config.yaml)."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .normalize import fold, is_hybrid_sp


def age_days(posted_at: str | None, now: datetime | None = None) -> int | None:
    if not posted_at:
        return None
    try:
        dt = datetime.fromisoformat(posted_at)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return ((now or datetime.now(timezone.utc)) - dt).days


def _rx(term: str) -> re.Pattern:
    return re.compile(rf"(?<![a-z0-9]){re.escape(fold(term))}(?![a-z0-9])")


def excluded_term(title: str | None, excluded: list[str]) -> str | None:
    t = fold(title)
    for term in excluded or []:
        if _rx(term).search(t):
            return term
    return None


def title_points(title: str | None, terms: dict[str, int]) -> tuple[str | None, int]:
    """Melhor termo de título que casa e seus pontos (0 se nenhum)."""
    t = fold(title)
    best, pts = None, 0
    for term, p in (terms or {}).items():
        if _rx(term).search(t) and p > pts:
            best, pts = term, p
    return best, pts


def prefilter(job: dict, cfg: dict) -> bool:
    """Título casa com algum grupo (ae/de) e não tem termo excluído."""
    tit = cfg["titulos"]
    if excluded_term(job.get("title"), tit.get("excluidos", [])):
        return False
    return any(title_points(job.get("title"), tit[g])[1] > 0 for g in ("ae", "de"))


def _monthly(value: float, period: str | None) -> float | None:
    if period == "month":
        return value
    if period == "year":
        return value / 12
    return None


def salary_meets(job: dict, minimo: dict | None) -> bool | None:
    """True/False se dá para comparar (mesma moeda); None se não dá. Sem câmbio inventado."""
    if not minimo or job.get("currency") != minimo.get("currency"):
        return None
    val = job.get("salary_max") or job.get("salary_min")
    if val is None:
        return None
    a, b = _monthly(val, job.get("period")), _monthly(minimo["valor"], minimo.get("period", "month"))
    if a is None or b is None:
        return None
    return a >= b


def trilha_check(job: dict, name: str, tcfg: dict, cfg: dict) -> tuple[bool, str]:
    terms = cfg["titulos"][tcfg["titulos"]]
    if title_points(job.get("title"), terms)[1] == 0:
        return False, "título fora da trilha"
    ex = excluded_term(job.get("title"), cfg["titulos"].get("excluidos", []) + tcfg.get("titulos_excluidos", []))
    if ex:
        return False, f"título com termo excluído: {ex}"
    regions = job.get("regioes_aceitas") or []
    hyb = tcfg.get("aceitar_hibrido_sp") and is_hybrid_sp(job)
    if tcfg.get("remoto_obrigatorio", True) and job.get("modalidade") != "remoto" and not hyb:
        return False, f"modalidade: {job.get('modalidade') or 'não informada'}"
    if regions:
        if not set(regions) & set(tcfg["regioes"]) and not (hyb and "Brazil" in tcfg["regioes"]):
            return False, f"região fora: {', '.join(regions)}"
    elif not cfg.get("aceitar_regiao_desconhecida", False):
        return False, "região não informada"
    tags = set(job.get("stack_tags") or [])
    missing = [s for s in tcfg.get("stack_obrigatoria") or [] if s not in tags]
    if missing:
        return False, f"sem stack obrigatória: {', '.join(missing)}"
    max_age = tcfg.get("idade_maxima_dias", cfg.get("idade_maxima_dias"))
    age = age_days(job.get("posted_at"))
    if max_age and age is not None and age > max_age:
        return False, f"anúncio antigo: {age} dias"
    if salary_meets(job, tcfg.get("salario_minimo")) is False:
        return False, "salário abaixo do mínimo"
    if (job.get("score") or 0) < tcfg.get("nota_minima", 0):
        return False, f"nota {job.get('score')} < {tcfg.get('nota_minima')}"
    return True, "ok"


def classify(job: dict, cfg: dict) -> tuple[list[str], dict[str, str]]:
    ok, why = [], {}
    for name, tcfg in cfg["trilhas"].items():
        passed, reason = trilha_check(job, name, tcfg, cfg)
        why[name] = reason
        if passed:
            ok.append(name)
    return ok, why
