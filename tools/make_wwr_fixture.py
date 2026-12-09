"""Gera tests/fixtures/weworkremotely.xml a partir de um feed RSS REAL da WWR em cache (.cache/http),
anonimizando a empresa ("Empresa N: Título") e removendo e-mails/telefones. Mantém 6 itens."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def main():
    feed = None
    for p in (ROOT / ".cache" / "http").glob("*.json"):
        text = json.loads(p.read_text(encoding="utf-8"))["text"]
        if "<title>We Work Remotely" in text[:2000]:
            feed = text
            break
    if not feed:
        raise SystemExit("nenhum feed WWR em cache: rode python -m vagas.run antes")
    head = feed.split("<item>", 1)[0]
    items = re.findall(r"<item>.*?</item>", feed, flags=re.S)
    # prioriza vagas de dados para o teste ser útil
    data = [i for i in items if re.search(r"data engineer|analytics engineer", i, re.I)]
    chosen = (data[:3] + [i for i in items if i not in data][:6])[:6]
    out = []
    for n, it in enumerate(chosen, 1):
        it = re.sub(r"<title>(.*?):", f"<title>Empresa {n}:", it, count=1, flags=re.S)
        it = re.sub(r"<media:content[^>]*/>", "", it)
        it = EMAIL.sub("[email removido]", it)
        out.append(it)
    (ROOT / "tests" / "fixtures" / "weworkremotely.xml").write_text(head + "\n".join(out) + "\n</channel>\n</rss>\n",
                                                                    encoding="utf-8")
    print(f"ok: {len(out)} itens ({len(data[:3])} de dados)")


if __name__ == "__main__":
    main()
