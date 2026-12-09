"""Gera tests/fixtures/himalayas.json e ashby.json a partir de respostas REAIS salvas em disco, anonimizadas
(empresa -> 'Empresa N', logos e slugs trocados, e-mails/telefones/links de pessoas removidos, descrição truncada).
Uso: python tools/make_fixtures_himalayas_ashby.py <himalayas_search.json> <ashby_board.json>"""
import json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_fixtures import scrub  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
DATA = re.compile(r"data engineer|analytics engineer|engenheir[oa] de dados", re.I)


def himalayas(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    jobs = d["jobs"]
    pick = [j for j in jobs if DATA.search(j["title"]) and j.get("locationRestrictions") == ["Brazil"]][:2]
    pick += [j for j in jobs if DATA.search(j["title"]) and len(j.get("locationRestrictions") or []) >= 3][:1]
    pick += [j for j in jobs if j.get("minSalary") and j.get("currency")][:1]
    pick += [j for j in jobs if not DATA.search(j["title"])][:1]
    out = []
    for i, j in enumerate(pick, 1):
        j = dict(j)
        slug = f"empresa-{i}"
        # nome completo, cada palavra do nome (>= 4 letras), o slug e qualquer link para a página da empresa
        words = [re.escape(w) for w in re.split(r"[\s.,]+", j.get("companyName") or "") if len(w) >= 4]
        alts = [re.escape(j.get("companyName") or "@@"), re.escape(j.get("companySlug") or "@@")] + words
        real = re.compile(r"https?://himalayas\.app/companies/[\w-]+|" + "|".join(alts), re.I)
        j["companyName"], j["companySlug"], j["companyLogo"] = f"Empresa {i}", slug, None
        tail = j["guid"].rsplit("/jobs/", 1)[-1]
        j["guid"] = f"https://himalayas.app/companies/{slug}/jobs/{tail}"
        j["applicationLink"] = j["guid"]
        j["description"] = real.sub(f"Empresa {i}", scrub(j.get("description") or ""))[:4000]
        j["excerpt"] = real.sub(f"Empresa {i}", scrub(j.get("excerpt") or ""))[:300]
        for f in ("description", "excerpt"):  # nomes de outras empresas citadas no texto (clientes, ex.: Klarna)
            j[f] = re.sub(r"\b(OneClick Code|Bluelight|Klarna|Retool|Pinterest)\b", "Empresa X", j[f])
        out.append(j)
    (OUT / "himalayas.json").write_text(json.dumps({"jobs": out, "totalCount": len(out)}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("himalayas:", [(j["title"], j.get("locationRestrictions", [])[:3]) for j in out])


def ashby(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    jobs = [j for j in d["jobs"] if DATA.search(j["title"])][:2] + [j for j in d["jobs"] if not DATA.search(j["title"])][:1]
    out = []
    for i, j in enumerate(jobs, 1):
        j = dict(j)
        j["id"] = f"vaga-{i}"
        j["jobUrl"] = f"https://jobs.ashbyhq.com/empresa/vaga-{i}"
        j["applyUrl"] = j["jobUrl"] + "/application"
        j["descriptionPlain"] = scrub(j.get("descriptionPlain") or "")[:4000]
        j["descriptionPlain"] = re.sub("truelogic", "Empresa", j["descriptionPlain"], flags=re.I)
        j["descriptionHtml"] = None
        j.pop("address", None)
        out.append(j)
    (OUT / "ashby.json").write_text(json.dumps({"apiVersion": "1", "jobs": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ashby:", [(j["title"], j["location"], j["workplaceType"]) for j in out])


if __name__ == "__main__":
    himalayas(sys.argv[1])
    ashby(sys.argv[2])
