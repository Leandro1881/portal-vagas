"""Nota de aderência 0-100, determinística e explicável. Sem LLM."""
from __future__ import annotations

from .filters import _monthly, title_points
from .normalize import extract_stack, is_hybrid_sp, lacuna_mentions

SENIORITY_FACTOR = {"senior": 1.0, "pleno": 1.0, "pleno/senior": 1.0, "especialista": 0.8, "lead": 0.5,
                    None: 0.5, "junior": 0.0, "intern": 0.0, "gestao": 0.0}


def enrich(job: dict, vocab_all: dict, vocab_lacunas: dict) -> dict:
    text = f"{job.get('title') or ''}\n{job.get('description') or ''}"
    job["stack_tags"] = extract_stack(text, vocab_all)
    job["_lacunas"] = lacuna_mentions(text, vocab_lacunas)
    return job


def _salary(job: dict, alvos: list[dict], peso: int) -> tuple[int, str]:
    if job.get("currency") and (job.get("salary_min") or job.get("salary_max")):
        val = job.get("salary_max") or job.get("salary_min")
        alvo = next((a for a in alvos or [] if a.get("currency") == job["currency"]), None)
        label = f"{job['currency']} {val:,.0f}/{job.get('period') or '?'}"
        if not alvo:
            return round(peso * 0.7), f"informado ({label}); sem alvo nessa moeda para comparar"
        a, b = _monthly(val, job.get("period")), _monthly(alvo["valor"], alvo.get("period", "month"))
        if a is None or b is None:
            return round(peso * 0.7), f"informado ({label}); período não comparável"
        if a >= b:
            return peso, f"{label} ≥ alvo {alvo['currency']} {alvo['valor']:,.0f}/{alvo.get('period', 'month')}"
        return 0, f"{label} < alvo {alvo['currency']} {alvo['valor']:,.0f}/{alvo.get('period', 'month')}"
    if job.get("salary_raw"):
        return round(peso * 0.5), "faixa sem moeda/período explícitos (neutro)"
    return round(peso * 0.5), "não informado (neutro)"


def score_job(job: dict, cfg: dict, skills: set[str], lacunas: set[str]) -> tuple[int, dict]:
    sc = cfg["scoring"]
    w = sc["pesos"]
    crit = []

    # título
    term, raw = max((title_points(job.get("title"), cfg["titulos"][g]) for g in ("ae", "de")), key=lambda x: x[1])
    pts = round(w["titulo"] * raw / 25)
    crit.append({"criterio": "Título", "pontos": pts, "max": w["titulo"],
                 "motivo": f"casa com '{term}'" if term else "sem termo-alvo"})

    # stack
    tags = job.get("stack_tags") or []
    tem = [t for t in tags if t in skills]
    falta = [t for t in tags if t not in skills]
    if tags:
        pts = round(w["stack"] * len(tem) / len(tags))
        motivo = f"{len(tem)} de {len(tags)} tecnologias citadas"
    else:
        pts = round(w["stack"] * 0.5)
        motivo = "nenhuma tecnologia reconhecida no anúncio (neutro)"
    crit.append({"criterio": "Stack", "pontos": pts, "max": w["stack"], "motivo": motivo})

    # senioridade
    sen = job.get("seniority_inferida")
    f = SENIORITY_FACTOR.get(sen, 0.5)
    crit.append({"criterio": "Senioridade", "pontos": round(w["senioridade"] * f), "max": w["senioridade"],
                 "motivo": sen or "não identificada (neutro)"})

    # região e remoto
    regions = job.get("regioes_aceitas") or []
    accepted = set(regions) & set(cfg["regioes_aceitas"])
    mod = job.get("modalidade")
    if mod == "remoto" and accepted:
        f, motivo = 1.0, f"remoto, aceita {', '.join(sorted(accepted))}"
    elif mod == "remoto" and not regions:
        f, motivo = 0.5, "remoto, região não informada"
    elif is_hybrid_sp(job):
        f, motivo = 0.6, "híbrido em São Paulo"
    elif mod is None and accepted:
        f, motivo = 0.3, f"modalidade não informada; região {', '.join(sorted(accepted))}"
    else:
        f, motivo = 0.0, f"{mod or 'modalidade ?'} / {', '.join(regions) or 'região ?'}"
    crit.append({"criterio": "Região e remoto", "pontos": round(w["regiao_remoto"] * f), "max": w["regiao_remoto"],
                 "motivo": motivo})

    # salário
    pts, motivo = _salary(job, sc.get("salario_alvo") or [], w["salario"])
    crit.append({"criterio": "Salário", "pontos": pts, "max": w["salario"], "motivo": motivo})

    # penalidades por lacunas
    pens, total_pen = [], 0.0
    for tag, kind in sorted((job.get("_lacunas") or {}).items()):
        if tag not in lacunas:
            continue
        base = sc["penalidades"].get(tag, 0)
        p = base if kind == "obrigatorio" else base * sc.get("fator_desejavel", 0.3)
        if p:
            pens.append({"tag": tag, "tipo": kind, "pontos": -round(p, 1)})
            total_pen += p
    total_pen = min(total_pen, sc.get("penalidade_maxima", 30))

    total = sum(c["pontos"] for c in crit) - total_pen
    score = max(0, min(100, round(total)))
    lac = job.get("_lacunas") or {}
    detalhe = {
        "criterios": crit, "penalidades": pens, "penalidade_total": -round(total_pen, 1),
        "tem": tem,
        "falta": [{"tag": t, "tipo": lac.get(t, "citado")} for t in falta],
    }
    return score, detalhe
