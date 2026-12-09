"""Gera fixtures de teste a partir de respostas REAIS das APIs (do cache em .cache/http), anonimizadas:
empresa -> 'Empresa N', e-mails/telefones/URLs de pessoas removidos, descrições truncadas.
Uso: python tools/make_fixtures.py [lever_json_opcional]"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "fixtures"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"\+?\d[\d\s().-]{8,}\d")
LINKEDIN = re.compile(r"https?://(www\.)?linkedin\.com/\S+")


def scrub(s):
    if not isinstance(s, str):
        return s
    s = LINKEDIN.sub("[link removido]", EMAIL.sub("[email removido]", s))
    return PHONE.sub(lambda m: m.group(0) if re.fullmatch(r"[\d\s.,-]+", m.group(0)) and len(m.group(0)) < 14 else "[telefone removido]", s)


def cached():
    for p in (ROOT / ".cache" / "http").glob("*.json"):
        yield json.loads(p.read_text(encoding="utf-8"))["text"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    names = {}
    def anon(name):
        if name not in names:
            names[name] = f"Empresa {len(names) + 1}"
        return names[name]

    remotive = gob = None
    for text in cached():
        try:
            d = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(d, dict) and "0-legal-notice" in d and not remotive:
            remotive = d
        if isinstance(d, dict) and isinstance(d.get("data"), list) and d["data"] and d["data"][0].get("type") == "job" and not gob:
            gob = d
    # Remotive: 6 vagas
    jobs = remotive["jobs"][:6]
    for j in jobs:
        j["company_name"] = anon(j["company_name"]); j["company_logo"] = j["company_logo_url"] = None
        j["description"] = scrub(j["description"])[:6000]
    (OUT / "remotive.json").write_text(json.dumps({"job-count": len(jobs), "jobs": jobs}, ensure_ascii=False, indent=1), encoding="utf-8")
    # Get on Board: 8 vagas variadas (remoto, híbrido, fully_remote)
    items, seen = [], set()
    for it in gob["data"]:
        k = it["attributes"].get("remote_modality")
        if sum(1 for x in items if x["attributes"].get("remote_modality") == k) < 3:
            items.append(it)
        if len(items) >= 8:
            break
    for it in items:
        a = it["attributes"]
        comp = a.get("company", {}).get("data", {})
        if comp.get("attributes"):
            comp["attributes"] = {"name": anon(comp["attributes"]["name"])}
        for f in ("description", "functions", "desirable", "projects", "benefits"):
            a[f] = scrub(a.get(f) or "")[:4000]
        it["id"] = f"vaga-{len(seen)}"; seen.add(it["id"])
        it["links"] = {"public_url": f"https://www.getonbrd.com/jobs/{it['id']}"}
    (OUT / "getonboard.json").write_text(json.dumps({"data": items, "meta": {"page": 1, "total_pages": 1}}, ensure_ascii=False, indent=1), encoding="utf-8")
    # Greenhouse: menor board em cache que tem vaga de Data Engineer; token e URLs anonimizados
    boards = []
    for text in cached():
        try:
            d = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(d, dict) and d.get("jobs") and isinstance(d["jobs"], list) and "absolute_url" in d["jobs"][0]:
            if any("data engineer" in j["title"].lower() for j in d["jobs"]):
                boards.append(d)
    if boards:
        b = min(boards, key=lambda d: len(d["jobs"]))
        keep = [j for j in b["jobs"] if "data engineer" in j["title"].lower()][:3] +                [j for j in b["jobs"] if "data engineer" not in j["title"].lower()][:2]
        for n, j in enumerate(keep):
            j["absolute_url"] = f"https://job-boards.greenhouse.io/empresa-x/jobs/{1000 + n}"
            j["id"] = 1000 + n
            j["content"] = scrub(j.get("content") or "")[:8000]
            for k in ("company_name", "data_compliance", "metadata", "internal_job_id", "requisition_id"):
                j.pop(k, None)
        (OUT / "greenhouse.json").write_text(json.dumps({"jobs": keep, "meta": {"total": len(keep)}}, ensure_ascii=False, indent=1), encoding="utf-8")
    # Lever: board de demonstração pública da própria Lever (leverdemo)
    if len(sys.argv) > 1:
        lv = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))[:5]
        for j in lv:
            for f in ("description", "descriptionPlain", "additional", "additionalPlain"):
                j[f] = scrub(j.get(f) or "")[:3000]
        (OUT / "lever.json").write_text(json.dumps(lv, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ok", {k: v for k, v in names.items()} and len(names), "empresas anonimizadas")


if __name__ == "__main__":
    main()
