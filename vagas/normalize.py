"""Normalização: schema único, inferências determinísticas. Campo ausente = None."""
from __future__ import annotations

import hashlib
import html as htmllib
import re
import unicodedata
from datetime import datetime, timezone

SCHEMA = ["id", "source", "source_job_id", "title", "company", "location", "is_remote", "modalidade",
          "regioes_aceitas", "seniority_inferida", "salary_min", "salary_max", "currency", "period", "salary_raw",
          "posted_at", "url", "description", "stack_tags", "first_seen_at", "last_seen_at", "status"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fold(s: str | None) -> str:
    """minúsculas, sem acento, espaços colapsados."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower()).strip()


def make_job(**kw) -> dict:
    job = {k: None for k in SCHEMA}
    job.update({k: v for k, v in kw.items()})
    return job


# ---------------- HTML -> texto ----------------
_BLOCK = re.compile(r"<\s*(br|/p|/div|/li|/h[1-6]|/ul|/ol|/tr|p|div|h[1-6]|ul|ol|tr)\b[^>]*>", re.I)
_LI = re.compile(r"<\s*li\b[^>]*>", re.I)


def html_to_text(s: str | None) -> str:
    if not s:
        return ""
    if "&lt;" in s and "<" not in s:  # Greenhouse manda HTML escapado
        s = htmllib.unescape(s)
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", s, flags=re.S | re.I)
    s = _LI.sub("\n- ", s)
    s = _BLOCK.sub("\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = htmllib.unescape(s).replace("\xa0", " ")
    lines = (re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines())
    return "\n".join(ln for ln in lines if ln and ln != "-")


# ---------------- região ----------------
# Aplicado SÓ ao campo de localização (não à descrição).
REGION_PATTERNS: list[tuple[str, str]] = [
    ("Brazil", r"\bbrazil\b|\bbrasil\b|sao paulo|rio de janeiro|belo horizonte|curitiba|porto alegre|florianopolis|campinas|recife|\bbrazilian\b"),
    ("LATAM", r"\blatam\b|latin america|america latina|latinoamerica|latinamerica|south america|sudamerica|america do sul|\blatin american\b"),
    ("Americas", r"\bamericas\b|north (and|&) south america|\bamer\b"),
    ("Worldwide", r"worldwide|\bglobal\b|anywhere in the world|\bwork from anywhere\b|\bremote ?- ?anywhere\b"),
    ("Anywhere", r"\banywhere\b(?!\s+in\b)"),
    ("USA", r"united states|\busa?\b|\bu\.s\.?\b|new york|san francisco|seattle|california|texas|chicago|boston"),
    ("Canada", r"\bcanada\b|toronto|vancouver|montreal"),
    ("Europe", r"\beurope\b|\bemea\b|\beu\b|european union"),
    ("UK", r"\buk\b|united kingdom|london|england"),
    ("Mexico", r"\bmexico\b|\bcdmx\b|\bcmx\b|guadalajara|monterrey"),
    ("Argentina", r"argentina|buenos aires"),
    ("Colombia", r"colombia|bogota|medellin"),
    ("Chile", r"\bchile\b|santiago"),
    ("Peru", r"\bperu\b|\blima\b"),
    ("Uruguay", r"uruguay|montevideo"),
    ("Costa Rica", r"costa rica"),
    ("Spain", r"\bspain\b|espana|madrid|barcelona"),
    ("Portugal", r"portugal|lisbon|lisboa|porto\b"),
    ("India", r"\bindia\b|bangalore|bengaluru|hyderabad|pune"),
    ("Ireland", r"\bireland\b|dublin"),
    ("Germany", r"germany|deutschland|berlin|munich"),
    ("Netherlands", r"netherlands|amsterdam"),
    ("France", r"\bfrance\b|\bparis\b"),
    ("Italy", r"\bitaly\b|\bitalia\b|\bmilan\b|\brome\b"),
    ("Poland", r"poland|warsaw|krakow"),
]
_REGION_RX = [(name, re.compile(rx)) for name, rx in REGION_PATTERNS]


def infer_regions_with_title(location: str | None, title: str | None, *extra: str | None) -> list[str] | None:
    """Região pela localização; se ela não disser nada, tenta o título (ex.: 'Data Engineer - Latam')."""
    return infer_regions(location, *extra) or infer_regions(title)


def regions_from_countries(countries: list[str] | None) -> list[str] | None:
    """Lista de países aceitos (Himalayas, Jobicy). Vazia = aberta a qualquer país.
    Brasil junto com 2 ou mais países = vaga regional/global aberta ao Brasil -> LATAM."""
    countries = [c.strip() for c in countries or [] if c and c.strip()]
    if not countries:
        return ["Worldwide"]
    if "Brazil" in countries and len(countries) >= 3:
        return ["LATAM"]
    return infer_regions(", ".join(countries))


def infer_regions(*locations: str | None) -> list[str] | None:
    text = " | ".join(fold(x) for x in locations if x)
    if not text:
        return None
    found = [name for name, rx in _REGION_RX if rx.search(text)]
    if "Worldwide" in found and "Anywhere" in found:
        found.remove("Anywhere")
    return found or None


# Sinais de vaga só para quem mora/trabalha nos EUA. Forte = basta um; fraco = precisa de dois.
_US_STRONG = re.compile(r"\b(?:us|u\.s\.|usa)[- ]only\b|must (?:reside|live|be (?:based|located)) in the (?:us|u\.s\.|usa|united states)\b"
                        r"|authorized to work in the (?:us|u\.s\.|united states)\b")
_US_WEAK = [re.compile(rx) for rx in (r"\b401\s?\(?k\)?", r"\be-verify\b", r"\bus applicants\b", r"\bpay transparency\b")]


def us_only_signals(text: str | None) -> list[str]:
    """Trechos do anúncio que indicam vaga restrita aos EUA (vazio se não houver evidência suficiente)."""
    t = fold(text or "")
    m = _US_STRONG.search(t)
    if m:
        return [m.group(0)]
    weak = [m.group(0) for rx in _US_WEAK if (m := rx.search(t))]
    return weak if len(weak) >= 2 else []


def restrict_generic_regions(regions: list[str] | None, description: str | None) -> list[str] | None:
    """'Worldwide'/'Anywhere' genérico + sinais de EUA no texto -> ['USA']. Região específica não é mexida."""
    if regions and set(regions) <= {"Worldwide", "Anywhere"} and us_only_signals(description):
        return ["USA"]
    return regions


# ---------------- modalidade ----------------
_REMOTE_LOC = re.compile(r"\bremot[eo]\b|\bremota\b|home ?office|teletrabajo|work from home|\bwfh\b|anywhere|worldwide")
_HYBRID = re.compile(r"\bhybrid\b|\bhibrid[oa]\b")
_ONSITE = re.compile(r"\bon-?site\b|presencial|in-office|in office")
_REMOTE_DESC = re.compile(r"100% remot|fully remote|remote[- ]first|full[- ]remote|totalmente remot|trabalho remoto|trabajo remoto|this (is a|role is) remote|vaga remota|posicao remota|modelo remoto|remote position|remote role")


def infer_modalidade(location: str | None = None, description: str | None = None, hint: str | None = None,
                     title: str | None = None) -> str | None:
    """'remoto' | 'hibrido' | 'presencial' | None.
    Ordem: campo estruturado da fonte (hint) > título > localização > frases explícitas na descrição."""
    if hint in ("remoto", "hibrido", "presencial"):
        return hint
    tit = fold(title)
    if _HYBRID.search(tit):
        return "hibrido"
    if re.search(r"\bremot[eo]\b|\bremota\b", tit):
        return "remoto"
    loc = fold(location)
    if loc:
        if _HYBRID.search(loc):
            return "hibrido"
        if _REMOTE_LOC.search(loc):
            return "remoto"
        if _ONSITE.search(loc):
            return "presencial"
    desc = fold(description)
    if desc:
        if _HYBRID.search(desc[:3000]) and not _REMOTE_DESC.search(desc):
            return "hibrido"
        if _REMOTE_DESC.search(desc):
            return "remoto"
    return None


def is_hybrid_sp(job: dict) -> bool:
    return job.get("modalidade") == "hibrido" and bool(re.search(r"sao paulo", fold(job.get("location"))))


# ---------------- senioridade ----------------
_SEN = [
    ("intern", r"\bintern(ship)?\b|estagi|\btrainee\b|practica|practicante"),
    ("junior", r"\bjunior\b|\bjr\b|\bassociate\b|\bentry[- ]level\b"),
    ("gestao", r"\bmanager\b|\bhead\b|\bdirector\b|\bgerente\b|\bdiretor[a]?\b|\bcoordenador[a]?\b"),
    ("lead", r"\bstaff\b|\bprincipal\b|\blead\b|\blider\b|tech lead"),
    ("senior", r"\bsenior\b|\bsr\b|\biii\b"),
    ("pleno", r"\bpleno\b|\bmid(-| )?level\b|\bmid\b|semi ?-?senior|\bssr\b|\bpl\b|\bii\b|intermediate"),
]
_SEN_RX = [(n, re.compile(rx)) for n, rx in _SEN]


def infer_seniority(title: str | None, hint: str | None = None) -> str | None:
    t = re.sub(r"semi ?-?senior", "pleno", fold(title))
    found = [n for n, rx in _SEN_RX if rx.search(t)]
    for n in ("intern", "junior", "gestao", "lead"):
        if n in found:
            return n
    if "senior" in found and "pleno" in found:
        return "pleno/senior"
    if "senior" in found:
        return "senior"
    if "pleno" in found:
        return "pleno"
    return hint


# ---------------- stack ----------------
def compile_vocab(*groups: dict[str, list[str]]) -> dict[str, re.Pattern]:
    vocab = {}
    for g in groups:
        for tag, pats in (g or {}).items():
            vocab[tag] = re.compile("|".join(f"(?:{p})" for p in pats))
    return vocab


def extract_stack(text: str | None, vocab: dict[str, re.Pattern]) -> list[str]:
    t = fold(text)
    return sorted(tag for tag, rx in vocab.items() if rx.search(t))


_NICE = re.compile(r"nice[- ]to[- ]have|\bplus\b|\bbonus\b|desejav|diferencia|preferred|preferably|is a plus|\bdeseable|\bopcional|\bideal(mente)?\b|good to have|nice if|would be great|valorizad|sera um plus|desirable|not required")
_REQ = re.compile(r"requirement|requisito|must[- ]have|\bmust\b|required|qualification|what you (will )?(bring|need)|you (have|bring)|what we.?re looking for|buscamos|o que esperamos|necessario|obrigatori|responsibilit|responsabilidad|atividades|what you.?ll do")


def lacuna_mentions(text: str | None, lacunas: dict[str, re.Pattern]) -> dict[str, str]:
    """Para cada lacuna citada: 'obrigatorio' ou 'desejavel', pela seção/linha onde aparece.
    Determinístico: uma linha curta (título de seção) com marcador 'nice to have' abre seção desejável;
    uma com marcador de requisito fecha. Na própria linha, marcador desejável vale só para ela."""
    if not text:
        return {}
    result: dict[str, str] = {}
    in_nice = False
    for raw in text.splitlines():
        line = fold(raw)
        if not line:
            continue
        is_heading = len(line) <= 80 and (line.endswith(":") or not line.startswith("-"))
        if is_heading and _NICE.search(line) and not any(rx.search(line) for rx in lacunas.values()):
            in_nice = True
            continue
        if is_heading and _REQ.search(line) and not _NICE.search(line):
            in_nice = False
        for tag, rx in lacunas.items():
            if rx.search(line):
                kind = "desejavel" if (in_nice or _NICE.search(line)) else "obrigatorio"
                if result.get(tag) != "obrigatorio":
                    result[tag] = kind
    return result


# ---------------- salário ----------------
_CUR = r"(?P<cur>US\$|USD|R\$|BRL|EUR|€|GBP|£|CAD|MXN|COP|ARS|CLP)"
_NUM = r"\d{1,3}(?:[.,\s]\d{3})*(?:[.,]\d{1,2})?\s?[kK]?"
_PERIOD = (r"(?P<per>per\s+year|per\s+annum|/\s?(?:year|yr|ano|año)|a\s+year|annual(?:ly)?|yearly|por\s+ano|anual|ao\s+ano|al\s+año"
           r"|per\s+month|/\s?(?:month|mo|mes|mês)|a\s+month|monthly|por\s+m[eê]s|mensal|mensual|al\s+mes"
           r"|per\s+hour|/\s?(?:hour|hr|h)\b|an\s+hour|hourly|por\s+hora)")
_SAL_RX = re.compile(
    _CUR + r"\s?(?P<a>" + _NUM + r")(?:\s?(?:-|–|—|to|a|até|hasta)\s?(?:" + _CUR.replace("cur", "cur2") + r"\s?)?(?P<b>" + _NUM + r"))?"
    r"(?:\s?(?:USD|BRL|EUR))?\s{0,3}(?:[,(]?\s{0,3})" + _PERIOD, re.I)
# Período antes do valor e moeda depois: "Annual base salary range: $117,385 - $138,100 USD".
_SAL_RX2 = re.compile(
    r"(?P<per>annual|yearly|monthly|hourly|anual|mensal)\b[^\n$]{0,80}\n?\s*\$?\s?(?P<a>" + _NUM + r")"
    r"\s?(?:-|–|—|to|a|até|hasta)\s?\$?\s?(?P<b>" + _NUM + r")\s?(?P<cur>USD|BRL|EUR|GBP|CAD|MXN|COP|ARS|CLP)\b", re.I)
_CUR_MAP = {"US$": "USD", "USD": "USD", "R$": "BRL", "BRL": "BRL", "EUR": "EUR", "€": "EUR", "GBP": "GBP", "£": "GBP",
            "CAD": "CAD", "MXN": "MXN", "COP": "COP", "ARS": "ARS", "CLP": "CLP"}


def _num(s: str, cur: str) -> float | None:
    s = s.strip()
    mult = 1000 if s[-1:] in "kK" else 1
    s = s.rstrip("kK").strip().replace(" ", "")
    if cur == "BRL" or re.search(r"\d\.\d{3}(?!\d)", s) and "," in s[-3:]:
        s = s.replace(".", "").replace(",", ".")  # 15.000,00
    else:
        if re.search(r",\d{3}(?!\d)", s):
            s = s.replace(",", "")
        elif re.search(r"\.\d{3}(?!\d)", s):
            s = s.replace(".", "")
        else:
            s = s.replace(",", ".")
    try:
        return float(s) * mult
    except ValueError:
        return None


def _period(p: str) -> str:
    p = fold(p)
    if re.search(r"hour|hr|\bh\b|hora", p):
        return "hour"
    if re.search(r"month|\bmo\b|mes|mensal|mensual", p):
        return "month"
    return "year"


def parse_salary_text(text: str | None) -> dict | None:
    """Só retorna salário se moeda E período estiverem explícitos no texto."""
    if not text:
        return None
    m = _SAL_RX.search(text) or _SAL_RX2.search(text)
    if not m:
        return None
    cur = _CUR_MAP.get(m.group("cur").upper() if m.group("cur") not in ("€", "£") else m.group("cur"))
    a = _num(m.group("a"), cur)
    b = _num(m.group("b"), cur) if m.group("b") else None
    if a is None or a <= 0:
        return None
    lo, hi = (a, b) if b and b >= a else (a, b if b else None)
    return {"salary_min": lo, "salary_max": hi, "currency": cur, "period": _period(m.group("per")),
            "salary_raw": m.group(0).strip()}


def to_iso(value) -> str | None:
    """epoch (s ou ms) ou string ISO -> ISO UTC. None se não der para interpretar."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            v = float(value)
            if v > 1e11:
                v /= 1000
            return datetime.fromtimestamp(v, timezone.utc).isoformat(timespec="seconds")
        s = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return None


def stable_id(company: str | None, title: str | None, url: str | None) -> str:
    key = dedupe_key(company, title) or canonical_url(url)
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def dedupe_key(company: str | None, title: str | None) -> str:
    c = re.sub(r"[^a-z0-9]+", " ", fold(company)).strip()
    t = re.sub(r"[^a-z0-9]+", " ", fold(title)).strip()
    return f"{c}|{t}" if c and t else ""


def canonical_url(url: str | None) -> str:
    if not url:
        return ""
    from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
    p = urlsplit(url.strip())
    q = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "ref", "source", "gh_src", "lever-"))]
    path = p.path.rstrip("/") or "/"
    return urlunsplit((p.scheme.lower() or "https", p.netloc.lower(), path, urlencode(q), ""))
