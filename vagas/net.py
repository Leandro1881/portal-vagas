"""Cliente HTTP educado: User-Agent identificado, cache em disco, backoff e 1 req/s por domínio."""
from __future__ import annotations

import hashlib
import json
import time
import urllib.robotparser
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx

RETRY_STATUS = {429, 500, 502, 503, 504}


@dataclass
class Resp:
    status_code: int
    text: str
    url: str
    from_cache: bool = False

    def json(self):
        return json.loads(self.text)


class HttpError(Exception):
    def __init__(self, status: int, url: str, msg: str = ""):
        super().__init__(f"HTTP {status} em {url} {msg}".strip())
        self.status = status
        self.url = url


class HttpClient:
    def __init__(self, user_agent: str, cache_dir: str | Path = ".cache/http", min_interval_s: float = 1.0,
                 timeout_s: float = 30, max_retries: int = 3, sleep=time.sleep, clock=time.monotonic,
                 transport: httpx.BaseTransport | None = None):
        self.cache_dir = Path(cache_dir)
        self.min_interval = max(1.0, float(min_interval_s))  # nunca mais rápido que 1 req/s
        self.max_retries = max_retries
        self._sleep = sleep
        self._clock = clock
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self.requests_made = 0
        self._client = httpx.Client(headers={"User-Agent": user_agent, "Accept": "application/json, application/xml, text/xml, */*"},
                                    timeout=timeout_s, follow_redirects=True, transport=transport)

    def close(self):
        self._client.close()

    # ---------- rate limit ----------
    def _throttle(self, url: str):
        host = urlsplit(url).netloc.lower()
        last = self._last.get(host)
        if last is not None:
            wait = self.min_interval - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last[host] = self._clock()

    # ---------- cache ----------
    @staticmethod
    def full_url(url: str, params: dict | None) -> str:
        if not params:
            return url
        return f"{url}{'&' if '?' in url else '?'}{urlencode(sorted(params.items()), doseq=True)}"

    def _cache_path(self, full: str) -> Path:
        return self.cache_dir / (hashlib.sha1(full.encode()).hexdigest() + ".json")

    def _cache_get(self, full: str, ttl_s: float) -> Resp | None:
        if ttl_s <= 0:
            return None
        p = self._cache_path(full)
        if not p.exists():
            return None
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if time.time() - d["ts"] > ttl_s:
            return None
        return Resp(d["status"], d["text"], full, from_cache=True)

    def _cache_put(self, full: str, resp: Resp):
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._cache_path(full).write_text(json.dumps({"ts": time.time(), "status": resp.status_code, "text": resp.text}),
                                          encoding="utf-8")

    # ---------- requests ----------
    def _retry_after(self, r: httpx.Response, attempt: int) -> float:
        ra = r.headers.get("Retry-After")
        if ra:
            try:
                return min(60.0, float(ra))
            except ValueError:
                try:
                    return min(60.0, max(0.0, parsedate_to_datetime(ra).timestamp() - time.time()))
                except (TypeError, ValueError):
                    pass
        return min(60.0, 2.0 ** (attempt + 1))

    def request(self, method: str, url: str, params: dict | None = None) -> httpx.Response:
        full = self.full_url(url, params)
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._throttle(full)
            try:
                self.requests_made += 1
                r = self._client.request(method, full)
            except httpx.TransportError as e:
                last_exc = e
                self._sleep(min(60.0, 2.0 ** (attempt + 1)))
                continue
            if r.status_code in RETRY_STATUS and attempt < self.max_retries:
                self._sleep(self._retry_after(r, attempt))
                continue
            return r
        raise HttpError(-1, full, f"falha de rede: {last_exc}")

    def get(self, url: str, params: dict | None = None, ttl_s: float = 0) -> Resp:
        full = self.full_url(url, params)
        cached = self._cache_get(full, ttl_s)
        if cached:
            return cached
        r = self.request("GET", url, params)
        if r.status_code != 200:
            raise HttpError(r.status_code, full)
        resp = Resp(r.status_code, r.text, full)
        if ttl_s > 0:
            self._cache_put(full, resp)
        return resp

    def allowed(self, url: str) -> bool:
        """Respeita robots.txt antes de acessar páginas de vaga. robots 404 = liberado; erro = bloqueado."""
        p = urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.request("GET", base + "/robots.txt")
                if r.status_code == 200:
                    rp.parse(r.text.splitlines())
                elif r.status_code in (404, 410):
                    rp.parse([])
                else:
                    rp.parse(["User-agent: *", "Disallow: /"])
            except HttpError:
                rp.parse(["User-agent: *", "Disallow: /"])
            self._robots[base] = rp
        return self._robots[base].can_fetch(self._client.headers["User-Agent"], url)

    def status_of(self, url: str) -> int | None:
        """Status HTTP de uma URL de vaga (HEAD, fallback GET). None se o robots.txt não permitir."""
        if not self.allowed(url):
            return None
        r = self.request("HEAD", url)
        if r.status_code in (403, 405, 501):
            r = self.request("GET", url)
        return r.status_code
