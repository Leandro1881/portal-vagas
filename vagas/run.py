"""Execução diária: coleta -> normaliza -> nota -> trilhas -> dedupe -> SQLite -> site -> notificação -> relatório.

Uso:  python -m vagas.run [--sources remotive,getonboard] [--no-url-check] [--sample 20]
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from collections import Counter
from pathlib import Path

import yaml

from . import store
from .dedupe import dedupe
from .filters import classify, prefilter
from .net import HttpClient
from .normalize import compile_vocab, stable_id
from .notify import notify
from .render import render
from .score import enrich, score_job
from .sources import REGISTRY

ROOT = Path(__file__).resolve().parent.parent


def load_yaml(name: str) -> dict:
    p = ROOT / name
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}


def process(raw_jobs: list[dict], cfg: dict, profile: dict) -> tuple[list[dict], Counter]:
    """Pré-filtro de título, enriquecimento, nota e trilhas. Puro (sem rede/DB) para facilitar teste."""
    vocab_skills = compile_vocab(profile.get("skills"))
    vocab_lac = compile_vocab(profile.get("lacunas"))
    vocab_all = compile_vocab(profile.get("skills"), profile.get("lacunas"), cfg.get("stack_extra"))
    skills, lacunas = set(vocab_skills), set(vocab_lac)
    out, why = [], Counter()
    for j in raw_jobs:
        if not prefilter(j, cfg):
            why["titulo_fora"] += 1
            continue
        enrich(j, vocab_all, vocab_lac)
        j["score"], j["score_detalhe"] = score_job(j, cfg, skills, lacunas)
        j["trilhas"], reasons = classify(j, cfg)
        if not j["trilhas"]:
            rel = [r for r in reasons.values() if r != "título fora da trilha"] or ["título fora da trilha"]
            why[rel[0].split(":")[0].split(" ")[0] if rel[0].startswith("nota") else rel[0].split(":")[0]] += 1
        j["id"] = stable_id(j.get("company"), j.get("title"), j.get("url"))
        j.pop("_lacunas", None)
        out.append(j)
    return out, why


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", help="lista separada por vírgula (padrão: as habilitadas no config)")
    ap.add_argument("--no-url-check", action="store_true")
    ap.add_argument("--sample", type=int, default=0, help="imprime N vagas com nota e explicação")
    ap.add_argument("--forcar", action="store_true",
                    help="atualização manual: ignora o cache HTTP (exceto fontes com respeitar_cache_sempre)")
    args = ap.parse_args(argv)

    cfg, profile, companies = load_yaml("config.yaml"), load_yaml("profile.yaml"), load_yaml("companies.yaml")
    h = cfg["http"]
    client = HttpClient(h["user_agent"], ROOT / h.get("cache_dir", ".cache/http"), h.get("min_interval_s", 1.0),
                        h.get("timeout_s", 30), h.get("max_retries", 3))
    started = store.utcnow()
    wanted = args.sources.split(",") if args.sources else [k for k, v in cfg["fontes"].items() if v.get("enabled")]
    report = {"inicio": started, "fontes": {}, "erros": []}

    raw, ok_sources = [], []
    for name in wanted:
        fetch, _label = REGISTRY[name]
        try:
            src_cfg = dict(cfg["fontes"].get(name, {}))
            if args.forcar and not src_cfg.get("respeitar_cache_sempre"):
                src_cfg["cache_ttl_h"] = 0
            items = fetch(client, src_cfg, companies)
            errs = [e for i in items if "__errors__" in i for e in i["__errors__"]]
            items = [i for i in items if "__errors__" not in i]
            raw.extend(items)
            report["fontes"][name] = {"ok": True, "coletadas": len(items), "erros_parciais": errs}
            # só expira por ausência vagas de fonte que respondeu 100% e cuja listagem é completa
            if not errs and cfg["fontes"].get(name, {}).get("expira_por_ausencia", True):
                ok_sources.append(name)
        except Exception as e:
            report["fontes"][name] = {"ok": False, "coletadas": 0, "erro": f"{type(e).__name__}: {e}"}
            report["erros"].append(f"{name}: {traceback.format_exc(limit=2)}")

    raw_ids = {stable_id(j.get("company"), j.get("title"), j.get("url")) for j in raw}
    jobs, why = process(raw, cfg, profile)
    jobs, dups = dedupe(jobs)
    now = store.utcnow()
    db = store.connect(ROOT / cfg.get("db", "data/vagas.db"))
    up = store.upsert(db, jobs, now)
    expired = store.expire_missing(db, ok_sources, raw_ids, now)
    store.hide_filtered(db, raw_ids - {j["id"] for j in jobs})
    url_chk = {}
    exp_cfg = cfg.get("expiracao") or {}
    if exp_cfg.get("verificar_urls") and not args.no_url_check:
        url_chk = store.check_urls(db, client, now, exp_cfg.get("max_por_execucao", 30), exp_cfg.get("dias_entre_checagens", 3))

    site_jobs = store.jobs_for_site(db, now, cfg["site"].get("dias_expiradas_visiveis", 14))
    in_trilha = [j for j in jobs if j["trilhas"]]
    report.update({
        "coletadas": len(raw), "apos_filtro_titulo": len(jobs) + dups, "duplicadas": dups,
        "em_trilhas": len(in_trilha), "por_trilha": dict(Counter(t for j in in_trilha for t in j["trilhas"])),
        "fora_das_trilhas_motivo": dict(why), "db": up, "expiradas_sumiram": expired, "checagem_urls": url_chk,
        "no_site": len(site_jobs), "requisicoes_http": client.requests_made,
    })
    novas_ids = {r["id"] for r in db.execute("SELECT id FROM jobs WHERE first_seen_at=?", (now,))}
    report["notificacao"] = notify([j for j in in_trilha if j["id"] in novas_ids], cfg, h["user_agent"])
    out = render(site_jobs, cfg, now, {"fontes": report["fontes"]}, ROOT / cfg["site"]["saida"])
    report["site"] = str(out.relative_to(ROOT))
    report["fim"] = store.utcnow()
    store.save_run(db, started, report["fim"], report)

    rep_dir = ROOT / cfg.get("relatorios", "data/reports")
    rep_dir.mkdir(parents=True, exist_ok=True)
    (rep_dir / f"run-{started[:19].replace(':', '')}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    client.close()

    print(json.dumps({k: v for k, v in report.items() if k != "erros"}, ensure_ascii=False, indent=2))
    for e in report["erros"]:
        print("ERRO", e, file=sys.stderr)
    if args.sample:
        print_sample(sorted(in_trilha, key=lambda j: -j["score"]), args.sample)
    return 0


def print_sample(jobs: list[dict], n: int):
    """Amostra estratificada: top, meio e base da distribuição de notas."""
    if len(jobs) > n:
        idx = sorted({round(i * (len(jobs) - 1) / (n - 1)) for i in range(n)})
        jobs = [jobs[i] for i in idx]
    for j in jobs:
        d = j["score_detalhe"]
        print(f"\n[{j['score']:>3}] {j['title']} | {j.get('company')} | {j['source']}")
        print(f"      {j.get('location')} | {j.get('modalidade')} | regiões={j.get('regioes_aceitas')} | sen={j.get('seniority_inferida')} | trilhas={j['trilhas']}")
        print("      " + " · ".join(f"{c['criterio']} {c['pontos']}/{c['max']} ({c['motivo']})" for c in d["criterios"]))
        if d["penalidades"]:
            print("      penalidades: " + ", ".join(f"{p['tag']} {p['pontos']} ({p['tipo']})" for p in d["penalidades"]))
        print(f"      tem: {', '.join(d['tem']) or '-'} | falta: {', '.join(x['tag'] + ('*' if x['tipo'] == 'obrigatorio' else '') for x in d['falta']) or '-'}")
        print(f"      {j.get('url')}")


if __name__ == "__main__":
    sys.exit(main())
