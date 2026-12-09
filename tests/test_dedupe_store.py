import httpx

from vagas import store
from vagas.dedupe import dedupe
from vagas.net import HttpClient
from vagas.normalize import stable_id
from vagas.render import render


def _j(make, **kw):
    j = make(**kw)
    j.setdefault("score", 50)
    j["trilhas"] = kw.get("trilhas", ["ae_nacional"])
    j["id"] = stable_id(j["company"], j["title"], j["url"])
    return j


def test_dedupe_url_and_company_title(make):
    a = _j(make, url="https://x.com/job/1?utm_source=li", source="remotive", score=60)
    b = _j(make, url="https://x.com/job/1/", source="remotive", score=70)
    c = _j(make, url="https://boards.greenhouse.io/acme/1", source="greenhouse", score=70)  # mesma empresa+título
    d = _j(make, title="Data Engineer", url="https://x.com/job/2")
    out, n = dedupe([a, b, c, d])
    assert n == 2 and len(out) == 2
    kept = next(j for j in out if j["title"] == "Senior Analytics Engineer")
    assert kept["source"] == "greenhouse"  # empate de nota: fica a fonte direta da empresa


def test_store_status_lifecycle(tmp_path, make):
    db = store.connect(tmp_path / "v.db")
    a, b = _j(make, title="AE 1", url="https://x.com/1"), _j(make, title="AE 2", url="https://x.com/2")
    assert store.upsert(db, [a, b], "2026-12-01T09:00:00+00:00")["novas"] == 2
    st = {r["id"]: r["status"] for r in db.execute("select id,status from jobs")}
    assert set(st.values()) == {"nova"}
    # 2ª execução: 'a' continua, 'b' sumiu da fonte
    assert store.upsert(db, [a], "2026-12-02T09:00:00+00:00")["vistas"] == 1
    assert store.expire_missing(db, ["lever"], {a["id"]}, "2026-12-02T09:00:00+00:00") == 1
    st = {r["id"]: (r["status"], r["first_seen_at"]) for r in db.execute("select id,status,first_seen_at from jobs")}
    assert st[a["id"]] == ("vista", "2026-12-01T09:00:00+00:00")
    assert st[b["id"]][0] == "expirada"
    # fonte que falhou não expira nada
    assert store.expire_missing(db, [], set(), "2026-12-03T09:00:00+00:00") == 0
    # 'b' reaparece
    assert store.upsert(db, [b], "2026-12-04T09:00:00+00:00")["reativadas"] == 1


def test_check_urls_marks_404(tmp_path, make):
    db = store.connect(tmp_path / "v.db")
    a, b = _j(make, title="AE 1", url="https://x.com/ok"), _j(make, title="AE 2", url="https://x.com/gone")
    store.upsert(db, [a, b], "2026-12-01T09:00:00+00:00")

    class Fake:
        def status_of(self, url):
            return 404 if url.endswith("gone") else 200
    res = store.check_urls(db, Fake(), "2026-12-05T09:00:00+00:00", 10, 3)
    assert res == {"checadas": 2, "expiradas": 1, "erros": 0, "bloqueadas_robots": 0}
    row = db.execute("select status, expired_reason from jobs where id=?", (b["id"],)).fetchone()
    assert tuple(row) == ("expirada", "URL 404")


def test_http_rate_limit_retry_and_cache(tmp_path):
    calls, sleeps, t = [], [], [0.0]

    def handler(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return httpx.Response(200, text='{"ok": 1}')

    def sleep(s):
        sleeps.append(s)
        t[0] += s

    c = HttpClient("test-agent", tmp_path, sleep=sleep, clock=lambda: t[0], transport=httpx.MockTransport(handler))
    assert c.get("https://api.example.com/x", ttl_s=60).json() == {"ok": 1}
    assert 3 in sleeps                       # respeitou Retry-After
    assert len(calls) == 2
    c.get("https://api.example.com/x", ttl_s=60)
    assert len(calls) == 2                   # veio do cache
    c.get("https://api.example.com/y")
    assert all(s >= 0 for s in sleeps) and len(calls) == 3


def test_http_one_request_per_second_per_domain(tmp_path):
    t, sleeps = [100.0], []
    c = HttpClient("ua", tmp_path, sleep=lambda s: (sleeps.append(s), t.__setitem__(0, t[0] + s)), clock=lambda: t[0],
                   transport=httpx.MockTransport(lambda r: httpx.Response(200, text="{}")))
    c.get("https://a.com/1"); c.get("https://a.com/2"); c.get("https://b.com/1")
    assert sleeps == [1.0]  # 2ª chamada no mesmo domínio esperou 1s; outro domínio não espera


def test_render_embeds_json_safely(tmp_path, cfg, make):
    j = _j(make, title="</script><script>alert(1)</script> AE")
    j["score_detalhe"] = {"criterios": [], "penalidades": [], "tem": [], "falta": []}
    out = render([j], cfg, "2026-12-08T12:00:00+00:00", {"fontes": {}}, tmp_path / "index.html")
    html = out.read_text(encoding="utf-8")
    assert html.count("</script>") == 2      # só os fechamentos legítimos
    assert "/*__DATA__*/" not in html and '"generated_at"' in html


def test_hide_filtered_keeps_status(tmp_path, make):
    db = store.connect(tmp_path / "v.db")
    a = _j(make, title="AE 1", url="https://x.com/1")
    store.upsert(db, [a], "2026-12-01T09:00:00+00:00")
    assert store.hide_filtered(db, {a["id"]}) == 1
    row = db.execute("select status, trilhas from jobs").fetchone()
    assert tuple(row) == ("nova", "[]")
    assert store.jobs_for_site(db, "2026-12-02T09:00:00+00:00", 14) == []


def test_workflow_url():
    from vagas.render import workflow_url
    assert workflow_url({}, env={"GITHUB_REPOSITORY": "user/portal-vagas"}) == \
        "https://github.com/user/portal-vagas/actions/workflows/daily.yml"
    assert workflow_url({"site": {"github_repo": "a/b"}}, env={}) == "https://github.com/a/b/actions/workflows/daily.yml"
    assert workflow_url({"site": {"github_repo": ""}}, env={}) is None
