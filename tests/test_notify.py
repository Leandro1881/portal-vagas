import httpx

from vagas.notify import notify


def _cfg(enabled=True, metodo="ntfy"):
    return {"notificacao": {"enabled": enabled, "nota_minima": 80, "metodo": metodo}}


JOBS = [{"score": 85, "title": "Senior AE", "company": "ACME", "location": "LATAM", "url": "https://x.com/1"},
        {"score": 60, "title": "DE", "company": "B", "location": "Brazil", "url": "https://x.com/2"}]


def test_desligada_por_padrao():
    assert notify(JOBS, _cfg(enabled=False), "ua") == "desligada"
    assert notify(JOBS, {}, "ua") == "desligada"


def test_ntfy_so_vagas_acima_da_nota():
    sent = []

    def handler(req):
        sent.append((str(req.url), req.content.decode()))
        return httpx.Response(200)
    r = notify(JOBS, _cfg(), "ua", env={"NTFY_TOPIC": "topico-teste"}, transport=httpx.MockTransport(handler))
    assert r == "ntfy: HTTP 200"
    assert sent[0][0] == "https://ntfy.sh/topico-teste"
    assert "Senior AE" in sent[0][1] and "https://x.com/2" not in sent[0][1]


def test_sem_credenciais_nao_envia():
    assert notify(JOBS, _cfg(), "ua", env={}) == "ntfy: defina NTFY_TOPIC"
    assert notify(JOBS, _cfg(metodo="smtp"), "ua", env={}).startswith("smtp: defina")
    assert notify([JOBS[1]], _cfg(), "ua", env={"NTFY_TOPIC": "t"}) == "nenhuma vaga nova acima da nota"
