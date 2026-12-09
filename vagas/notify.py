"""Notificação opcional (desligada por padrão). Credenciais só por variáveis de ambiente, nunca no repositório."""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage

import httpx


def _body(jobs: list[dict]) -> str:
    return "\n\n".join(f"[{j['score']}] {j['title']} - {j.get('company') or '?'}\n{j.get('location') or ''}\n{j.get('url')}"
                       for j in jobs)


def notify(jobs: list[dict], cfg: dict, user_agent: str, env: dict | None = None,
           transport: httpx.BaseTransport | None = None) -> str:
    env = os.environ if env is None else env
    n = cfg.get("notificacao") or {}
    if not n.get("enabled"):
        return "desligada"
    hits = sorted([j for j in jobs if (j.get("score") or 0) >= n.get("nota_minima", 80)], key=lambda j: -j["score"])
    if not hits:
        return "nenhuma vaga nova acima da nota"
    title = f"{len(hits)} vaga(s) nova(s) com nota >= {n.get('nota_minima', 80)}"
    if n.get("metodo", "ntfy") == "ntfy":
        topic = env.get("NTFY_TOPIC")
        if not topic:
            return "ntfy: defina NTFY_TOPIC"
        server = env.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
        with httpx.Client(transport=transport, timeout=30) as c:
            r = c.post(f"{server}/{topic}", content=_body(hits[:10]).encode("utf-8"),
                       headers={"Title": title.encode("ascii", "ignore").decode(), "User-Agent": user_agent})
        return f"ntfy: HTTP {r.status_code}"
    need = ["SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_TO"]
    if any(not env.get(k) for k in need):
        return "smtp: defina " + ", ".join(need)
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = title, env["SMTP_USER"], env["SMTP_TO"]
    msg.set_content(_body(hits))
    with smtplib.SMTP(env["SMTP_HOST"], int(env.get("SMTP_PORT", "587")), timeout=30) as s:
        s.starttls()
        s.login(env["SMTP_USER"], env["SMTP_PASSWORD"])
        s.send_message(msg)
    return f"smtp: enviado ({len(hits)})"
