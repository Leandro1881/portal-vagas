from vagas.filters import classify, prefilter, salary_meets
from vagas.run import process
from vagas.score import score_job


def SK(profile):
    return set(profile["skills"]), set(profile["lacunas"])


# ---------- filtros ----------
def test_prefilter_titles(cfg, make):
    assert prefilter(make(title="Analytics Engineer"), cfg)
    assert prefilter(make(title="Engenheiro de Dados Sênior"), cfg)
    assert prefilter(make(title="Senior Data Engineer (Databricks)"), cfg)
    for t in ["Junior Data Engineer", "Data Engineer Jr", "Data Engineering Manager", "Head of Data Engineering",
              "Estágio em Engenharia de Dados", "Data Engineer Intern", "Data Analyst", "Software Engineer"]:
        assert not prefilter(make(title=t), cfg), t


def _trilhas(job, cfg, profile):
    s, l = SK(profile)
    job["score"], job["score_detalhe"] = score_job(job, cfg, s, l)
    return classify(job, cfg)[0]


def test_trilhas_brasil_vs_gringa(cfg, profile, make):
    assert _trilhas(make(), cfg, profile) == ["ae_nacional"]
    assert _trilhas(make(regioes_aceitas=["LATAM"], location="LATAM"), cfg, profile) == ["ae_gringa"]
    de = make(title="Senior Data Engineer", regioes_aceitas=["LATAM"], location="LATAM")
    assert _trilhas(de, cfg, profile) == ["de_latam", "de_nearshore"]
    de_no_dbx = make(title="Senior Data Engineer", regioes_aceitas=["LATAM"], stack_tags=["python", "sql"])
    assert _trilhas(de_no_dbx, cfg, profile) == ["de_latam"]       # nearshore exige databricks; de_latam não
    assert _trilhas(make(title="Senior Data Engineer"), cfg, profile) == ["de_brasil"]


def test_remoto_obrigatorio_e_hibrido_sp(cfg, profile, make):
    hib_sp = make(modalidade="hibrido", is_remote=False, location="São Paulo, Brazil (Hybrid)")
    assert _trilhas(hib_sp, cfg, profile) == ["ae_nacional"]       # nacional aceita híbrido em SP
    hib_rj = make(modalidade="hibrido", is_remote=False, location="Rio de Janeiro (Hybrid)")
    assert _trilhas(hib_rj, cfg, profile) == []
    hib_sp_latam = make(modalidade="hibrido", location="São Paulo (Hybrid)", regioes_aceitas=["Brazil", "LATAM"])
    assert "ae_gringa" not in _trilhas(hib_sp_latam, cfg, profile)
    assert _trilhas(make(modalidade=None, is_remote=None), cfg, profile) == []


def test_regiao_fora_e_desconhecida(cfg, profile, make):
    assert _trilhas(make(regioes_aceitas=["USA"], location="Remote - US"), cfg, profile) == []
    assert _trilhas(make(regioes_aceitas=None, location="Remote"), cfg, profile) == []


def test_salario_minimo(make):
    j = make(salary_min=5000, salary_max=7000, currency="USD", period="month")
    assert salary_meets(j, {"valor": 6000, "currency": "USD", "period": "month"}) is True
    assert salary_meets(j, {"valor": 96000, "currency": "USD", "period": "year"}) is False
    assert salary_meets(j, {"valor": 1, "currency": "BRL", "period": "month"}) is None   # sem câmbio
    assert salary_meets(make(), {"valor": 1, "currency": "USD"}) is None                 # sem salário: não exclui


# ---------- scoring ----------
def test_score_explicavel_e_deterministico(cfg, profile, make):
    s, l = SK(profile)
    j = make()
    a, da = score_job(j, cfg, s, l)
    b, db = score_job(j, cfg, s, l)
    assert (a, da) == (b, db)
    assert 0 <= a <= 100
    assert a == round(sum(c["pontos"] for c in da["criterios"]) + da["penalidade_total"])
    assert {c["criterio"] for c in da["criterios"]} == {"Título", "Stack", "Senioridade", "Região e remoto", "Salário"}
    assert da["tem"] == ["databricks", "python", "sql"] and da["falta"] == []
    assert a == 25 + 30 + 15 + 20 + 5  # match perfeito, salário não informado = neutro


def test_penalidade_lacunas(cfg, profile):
    raw = [{
        "source": "lever", "title": "Senior Analytics Engineer", "company": "ACME", "location": "Remote - Brazil",
        "modalidade": "remoto", "is_remote": True, "regioes_aceitas": ["Brazil"], "seniority_inferida": "senior",
        "url": "https://x.com/1",
        "description": "Requirements:\n- dbt and Snowflake\n- SQL, Python\nNice to have:\n- AWS",
    }]
    (j,), _ = process(raw, cfg, profile)
    pens = {p["tag"]: p for p in j["score_detalhe"]["penalidades"]}
    assert pens["dbt"]["tipo"] == "obrigatorio" and pens["dbt"]["pontos"] == -10
    assert pens["snowflake"]["pontos"] == -8
    assert pens["aws"]["tipo"] == "desejavel" and pens["aws"]["pontos"] == -2.4
    falta = {x["tag"]: x["tipo"] for x in j["score_detalhe"]["falta"]}
    assert falta == {"aws": "desejavel", "dbt": "obrigatorio", "snowflake": "obrigatorio"}
    assert set(j["score_detalhe"]["tem"]) == {"python", "sql"}


def test_penalidade_maxima(cfg, profile, make):
    s, l = SK(profile)
    j = make(stack_tags=["aws", "dbt", "kafka", "snowflake"])
    j["_lacunas"] = {"dbt": "obrigatorio", "snowflake": "obrigatorio", "aws": "obrigatorio", "kafka": "obrigatorio"}
    sc, d = score_job(j, cfg, s, l)
    assert d["penalidade_total"] == -cfg["scoring"]["penalidade_maxima"]
    assert sc >= 0


def test_salario_alvo(cfg, profile, make):
    s, l = SK(profile)
    cfg2 = {**cfg, "scoring": {**cfg["scoring"], "salario_alvo": [{"currency": "USD", "period": "month", "valor": 5000}]}}
    hi, _ = score_job(make(salary_max=6000, currency="USD", period="month"), cfg2, s, l)
    lo, _ = score_job(make(salary_max=4000, currency="USD", period="month"), cfg2, s, l)
    assert hi - lo == 10


def test_anuncio_antigo_sai_das_trilhas(cfg, profile, make):
    from datetime import datetime, timedelta, timezone
    iso = lambda d: (datetime.now(timezone.utc) - timedelta(days=d)).isoformat(timespec="seconds")
    assert _trilhas(make(posted_at=iso(cfg["idade_maxima_dias"] - 1)), cfg, profile) == ["ae_nacional"]
    assert _trilhas(make(posted_at=iso(cfg["idade_maxima_dias"] + 1)), cfg, profile) == []
    assert _trilhas(make(posted_at="2022-07-26T22:26:30+00:00"), cfg, profile) == []   # caso real (Lever createdAt)
    assert _trilhas(make(posted_at=None), cfg, profile) == ["ae_nacional"]             # sem data: não exclui
    cfg_off = {**cfg, "idade_maxima_dias": None}
    assert _trilhas(make(posted_at="2022-07-26T22:26:30+00:00"), cfg_off, profile) == ["ae_nacional"]
