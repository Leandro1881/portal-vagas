from conftest import load_fixture
from vagas.normalize import (canonical_url, html_to_text, infer_modalidade, infer_regions, infer_seniority,
                             lacuna_mentions, compile_vocab, parse_salary_text, to_iso, SCHEMA)
from vagas.sources import ats, getonboard, remotive


# ---------- helpers ----------
def test_html_to_text_lists_and_escaped_html():
    assert html_to_text("<p>Req:</p><ul><li>SQL</li><li>dbt</li></ul>") == "Req:\n- SQL\n- dbt"
    assert "SQL" in html_to_text("&lt;p&gt;SQL&lt;/p&gt;")  # Greenhouse manda escapado
    assert html_to_text(None) == ""


def test_regions():
    assert infer_regions("Remote - Brazil") == ["Brazil"]
    assert infer_regions("Anywhere in Latin America") == ["LATAM"]
    assert infer_regions("Anywhere in the US") == ["USA"]           # 'anywhere in' não vira Anywhere
    assert infer_regions("Worldwide") == ["Worldwide"]
    assert infer_regions("São Paulo, SP") == ["Brazil"]
    assert infer_regions("Remote-North & South America") == ["LATAM", "Americas"]
    assert infer_regions(None) is None and infer_regions("Remote") is None


def test_seniority():
    assert infer_seniority("Senior Data Engineer") == "senior"
    assert infer_seniority("Engenheiro de Dados PL/SR") == "pleno/senior"
    assert infer_seniority("Data Engineer Semi Senior") == "pleno"
    assert infer_seniority("Staff Data Engineer") == "lead"
    assert infer_seniority("Junior Data Engineer") == "junior"
    assert infer_seniority("Data Engineer") is None
    assert infer_seniority("Data Engineer", "pleno") == "pleno"


def test_modalidade():
    assert infer_modalidade("Remote - Brazil") == "remoto"
    assert infer_modalidade("São Paulo (Hybrid)") == "hibrido"
    assert infer_modalidade("São Paulo, Brazil", "We are a remote-first company") == "remoto"
    assert infer_modalidade("São Paulo, Brazil", "Great team.") is None
    assert infer_modalidade(None, None, "presencial") == "presencial"


def test_salary_requires_currency_and_period():
    s = parse_salary_text("The range is USD 120,000 - 150,000 per year.")
    assert (s["salary_min"], s["salary_max"], s["currency"], s["period"]) == (120000, 150000, "USD", "year")
    s = parse_salary_text("Faixa: R$ 15.000 a R$ 18.000 por mês")
    assert (s["salary_min"], s["salary_max"], s["currency"], s["period"]) == (15000, 18000, "BRL", "month")
    s = parse_salary_text("US$ 4k-6k/month")
    assert (s["salary_min"], s["salary_max"], s["currency"], s["period"]) == (4000, 6000, "USD", "month")
    assert parse_salary_text("$3.5k–$5k/month") is None        # '$' sozinho é ambíguo: não inventa moeda
    assert parse_salary_text("USD 100,000") is None             # sem período
    assert parse_salary_text("competitive salary") is None
    # período antes, moeda depois (anúncio real da Coinbase no WWR)
    s = parse_salary_text("Annual base salary range (excluding equity and bonus):\n$117,385 \u2014 $138,100 USD\n- Application")
    assert (s["salary_min"], s["salary_max"], s["currency"], s["period"]) == (117385, 138100, "USD", "year")
    assert parse_salary_text("Annual review.\n$117,385 - $138,100") is None   # sem moeda explícita


def test_lacunas_obrigatorio_vs_desejavel():
    vocab = compile_vocab({"dbt": [r"\bdbt\b"], "snowflake": ["snowflake"], "aws": [r"\baws\b"]})
    text = "Requirements:\n- 3+ years with dbt\n- SQL\nNice to have:\n- Snowflake\n- AWS"
    assert lacuna_mentions(text, vocab) == {"dbt": "obrigatorio", "snowflake": "desejavel", "aws": "desejavel"}
    assert lacuna_mentions("Experience with AWS is a plus", vocab) == {"aws": "desejavel"}


def test_misc():
    assert to_iso(1796672365) == "2026-12-08T16:59:25+00:00" or to_iso(1796672365).startswith("2026-")
    assert to_iso("2026-12-01T10:00:00") == "2026-12-01T10:00:00+00:00"
    assert to_iso("lixo") is None
    assert canonical_url("https://Jobs.X.com/a/?utm_source=li&id=3") == "https://jobs.x.com/a?id=3"


# ---------- fixtures reais anonimizadas ----------
def _check_schema(job):
    assert set(SCHEMA) <= set(job)
    assert job["title"] and job["url"].startswith("https://")


def test_remotive_fixture():
    jobs = [remotive.normalize(j) for j in load_fixture("remotive.json")["jobs"]]
    for j in jobs:
        _check_schema(j)
        assert j["is_remote"] is True and j["source"] == "remotive"
    by_title = {j["title"]: j for j in jobs}
    fs = by_title["Full-Stack Developer"]
    assert fs["salary_raw"] == "$3.5k–$5k/month" and fs["currency"] is None and fs["salary_min"] is None
    assert by_title["Tier III Service Desk Engineer"]["regioes_aceitas"] == ["Worldwide"]
    assert by_title["Tier III Service Desk Engineer"]["salary_raw"] is None


def test_getonboard_fixture():
    jobs = [getonboard.normalize(i) for i in load_fixture("getonboard.json")["data"]]
    for j in jobs:
        _check_schema(j)
    fully = [j for j in jobs if j["location"] == "Remote (fully remote)"]
    assert fully and all(j["regioes_aceitas"] == ["Anywhere"] and j["modalidade"] == "remoto" for j in fully)
    hybrid = [j for j in jobs if j["modalidade"] == "hibrido"]
    assert hybrid and all(j["is_remote"] is False for j in hybrid)
    with_sal = [j for j in jobs if j["salary_raw"]]
    assert with_sal and all(j["currency"] is None and j["salary_min"] is None for j in with_sal)  # API não diz moeda
    assert all(j["company"].startswith("Empresa") for j in jobs)


def test_lever_fixture():
    jobs = [ats.normalize_lever(j, "Lever Demo") for j in load_fixture("lever.json")]
    for j in jobs:
        _check_schema(j)
    csm = next(j for j in jobs if j["title"] == "Customer Success Manager")
    assert (csm["salary_min"], csm["salary_max"], csm["currency"], csm["period"]) == (85000, 175000, "USD", "year")
    assert csm["modalidade"] == "hibrido"
    assert next(j for j in jobs if j["title"] == "Sales Engineer")["modalidade"] == "remoto"
    assert next(j for j in jobs if j["title"] == "Dentist")["modalidade"] == "presencial"


def test_greenhouse_fixture(cfg):
    from vagas.filters import prefilter
    jobs = [ats.normalize_greenhouse(j, "Empresa X") for j in load_fixture("greenhouse.json")["jobs"]]
    for j in jobs:
        _check_schema(j)
        assert j["regioes_aceitas"] == ["Brazil"] and j["posted_at"].startswith("2026-")
    de = next(j for j in jobs if "Data Engineer" in j["title"])
    assert de["modalidade"] == "hibrido"          # 'hybrid' explícito no texto do anúncio
    assert de["seniority_inferida"] == "junior"   # 'Associate' = nível de entrada
    assert not prefilter(de, cfg)                 # e por isso fica fora (termo excluído)
    assert "<" not in de["description"]           # HTML escapado do Greenhouse vira texto


def test_title_drives_modalidade_and_region():
    assert infer_modalidade("Florianópolis, Brasil", None, None, "Sênior Analytics Engineer - híbrido Floripa") == "hibrido"
    assert infer_modalidade("Remote", None, "presencial", "Remote AE") == "presencial"  # campo estruturado vence
    from vagas.normalize import infer_regions_with_title
    assert infer_regions_with_title("Remote", "Data Engineer Senior - Databricks - Latam") == ["LATAM"]
    assert infer_regions_with_title("Remote - Brazil", "Data Engineer - Mexico") == ["Brazil"]


def test_weworkremotely_fixture():
    import feedparser
    from conftest import FIX
    from vagas.sources import weworkremotely
    feed = feedparser.parse((FIX / "weworkremotely.xml").read_text(encoding="utf-8"))
    jobs = [weworkremotely.normalize(e) for e in feed.entries]
    assert len(jobs) == 6
    for j in jobs:
        _check_schema(j)
        assert j["company"].startswith("Empresa") and ":" not in j["title"]
        assert j["modalidade"] == "remoto" and "Worldwide" in j["regioes_aceitas"]
        assert j["posted_at"].startswith("2026-")
    br = next(j for j in jobs if j["title"].endswith("(Brazil)"))
    assert "Brazil" in br["regioes_aceitas"]


def test_us_only_signals_restrict_generic_regions():
    from vagas.normalize import restrict_generic_regions, us_only_signals
    us = "Benefits: medical, 401(k). US Applicants: View Employee Rights and E-Verify Notice."
    assert us_only_signals(us) and restrict_generic_regions(["Worldwide"], us) == ["USA"]
    assert restrict_generic_regions(["Worldwide"], "Candidates must reside in the United States.") == ["USA"]
    assert restrict_generic_regions(["Worldwide"], "We offer a 401(k) for US staff.") == ["Worldwide"]  # um sinal fraco só
    assert restrict_generic_regions(["LATAM"], us) == ["LATAM"]          # região específica não muda
    assert restrict_generic_regions(None, us) is None


def test_himalayas_fixture(cfg):
    from vagas.filters import prefilter
    from vagas.sources import himalayas
    raw = load_fixture("himalayas.json")["jobs"]
    jobs = [himalayas.normalize(j) for j in raw]
    for j in jobs:
        _check_schema(j)
        assert j["modalidade"] == "remoto" and j["url"].startswith("https://himalayas.app/")  # candidatura pelo applicationLink
        assert j["posted_at"].startswith("2026-")
    br = [j for j in jobs if j["location"] == "Brazil"]
    assert len(br) == 2 and all(j["regioes_aceitas"] == ["Brazil"] for j in br)
    latam = next(j for j in jobs if j["title"].startswith("Data Engineer, Azure"))
    assert latam["regioes_aceitas"] == ["LATAM"]  # Brasil + vários países
    pago = next(j for j in jobs if j["salary_min"])
    assert (pago["salary_min"], pago["currency"], pago["period"]) == (4000, "USD", "month")
    # salaryPeriod 'annual' por padrão, sem valor: não vira salário
    assert all(j["currency"] is None for j in jobs if not j["salary_min"] and not j["salary_max"])
    assert sum(prefilter(j, cfg) for j in jobs) == 3
    from vagas.normalize import regions_from_countries
    assert regions_from_countries([]) == ["Worldwide"]
    assert himalayas.expired({"expiryDate": "100"}) and not himalayas.expired({"expiryDate": None})


def test_ashby_fixture():
    raw = load_fixture("ashby.json")["jobs"]
    jobs = [ats.normalize_ashby(j, "Empresa X") for j in raw]
    for j in jobs:
        _check_schema(j)
        assert j["modalidade"] == "remoto" and j["regioes_aceitas"] == ["LATAM"]
        assert j["url"].startswith("https://jobs.ashbyhq.com/")
    sal = ats._ashby_salary({"shouldDisplayCompensationOnJobPostings": True, "compensation": {
        "compensationTierSummary": "$100K - $120K", "summaryComponents": [
            {"compensationType": "Salary", "interval": "1 YEAR", "currencyCode": "USD", "minValue": 100000, "maxValue": 120000}]}})
    assert (sal["salary_min"], sal["salary_max"], sal["currency"], sal["period"]) == (100000, 120000, "USD", "year")
    hidden = {"shouldDisplayCompensationOnJobPostings": False, "compensation": {"summaryComponents": [
        {"compensationType": "Salary", "interval": "1 YEAR", "currencyCode": "USD", "minValue": 1, "maxValue": 2}]}}
    assert ats._ashby_salary(hidden) == {}  # salário que não aparece no anúncio não entra


def test_jobicy_fixture():
    from vagas.sources import jobicy
    jobs = {j["location"]: j for j in (jobicy.normalize(x) for x in load_fixture("jobicy.json")["jobs"])}
    for j in jobs.values():
        _check_schema(j)
        assert j["modalidade"] == "remoto" and j["url"].startswith("https://jobicy.com/jobs/")  # link para a fonte
        assert j["posted_at"].startswith("2026-")
    assert jobs["Brazil"]["regioes_aceitas"] == ["Brazil"]
    assert jobs["Argentina,  Brazil,  Singapore"]["regioes_aceitas"] == ["LATAM"]
    assert jobs["LATAM,  Canada,  USA"]["regioes_aceitas"] == ["LATAM", "USA", "Canada"]
    assert jobs["Anywhere"]["regioes_aceitas"] == ["Anywhere"]
    s = jobs["LATAM,  Canada,  USA"]
    assert (s["salary_min"], s["salary_max"], s["currency"], s["period"]) == (165000, 227000, "USD", "year")
    assert jobs["Brazil"]["salary_min"] is None and jobs["Brazil"]["currency"] is None
