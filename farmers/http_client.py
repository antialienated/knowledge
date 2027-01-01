"""Polite stdlib HTTP client with robots.txt compliance and zero anti-bot bypass."""

from __future__ import annotations

from dataclasses import dataclass
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from typing import Any

DEFAULT_USER_AGENT = (
    "AntiAlienate-LegalFarmers/0.1 "
    "(+https://github.com/antialienated/knowledge; primary-source-legal-monitor)"
)

ANTI_BOT_MARKERS = (
    "challenges.cloudflare.com",
    "cf-browser-verification",
    "just a moment...",
    "anubis",
    "making sure you're not a bot",
    "g-recaptcha",
    "hcaptcha",
    "turnstile",
)


class RobotsDisallowedError(RuntimeError):
    """Raised when a host's robots.txt disallows our User-Agent."""


class AntiBotChallengeError(RuntimeError):
    """Raised when an endpoint serves a CAPTCHA / PoW / anti-bot gate (never bypassed)."""


class UpstreamUnavailableError(RuntimeError):
    """Raised when an official endpoint returns HTTP 503/502/504 or times out."""

    def __init__(self, message: str, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


@dataclass(frozen=True)
class HttpResponse:
    status: int
    url: str
    headers: dict[str, str]
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


class PoliteHttpClient:
    """Rate-limited, robots.txt-respecting HTTP client using Python stdlib only."""

    def __init__(
        self,
        *,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 20.0,
        min_delay_seconds: float = 0.5,
        max_retries: int = 1,
    ) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        self.min_delay_seconds = min_delay_seconds
        self.max_retries = max_retries
        self._last_request_by_host: dict[str, float] = {}
        self._robots_cache: dict[str, tuple[bool, str]] = {}

    def _throttle(self, host: str) -> None:
        if self.min_delay_seconds <= 0:
            return
        last = self._last_request_by_host.get(host)
        if last is not None:
            elapsed = time.monotonic() - last
            if elapsed < self.min_delay_seconds:
                time.sleep(self.min_delay_seconds - elapsed)
        self._last_request_by_host[host] = time.monotonic()

    def check_robots(self, url: str) -> tuple[bool, str]:
        """Fetch and evaluate robots.txt for the target URL.

        Returns `(allowed, detail)`. Never spoofs any other User-Agent.
        """
        parsed = urllib.parse.urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        cache_key = f"{origin}|{parsed.path or '/'}"
        if cache_key in self._robots_cache:
            return self._robots_cache[cache_key]

        robots_url = f"{origin}/robots.txt"
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(robots_url)

        req = urllib.request.Request(robots_url, headers={"User-Agent": self.user_agent})
        try:
            self._throttle(parsed.netloc)
            with urllib.request.urlopen(req, timeout=min(self.timeout, 12.0)) as resp:
                raw_bytes = resp.read(65536)
                ctype = (resp.headers.get("Content-Type") or "").lower()
                text = raw_bytes.decode("utf-8", errors="replace")
                if "text/html" in ctype and "<html" in text.lower():
                    # SPA fallback HTML on /robots.txt (e.g. HUDOC) — treat as no robots restrictions
                    result = (True, "robots.txt returned HTML SPA fallback (no disallow rules)")
                else:
                    rp.parse(text.splitlines())
                    allowed = rp.can_fetch(self.user_agent, url)
                    detail = (
                        "allowed by robots.txt"
                        if allowed
                        else f"disallowed by {robots_url} for User-Agent {self.user_agent}"
                    )
                    result = (allowed, detail)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                body = exc.read(2048).decode("utf-8", errors="replace")
                if _looks_like_antibot(body):
                    result = (False, f"anti-bot challenge on {robots_url} (HTTP {exc.code})")
                else:
                    result = (False, f"{robots_url} returned HTTP {exc.code}")
            elif exc.code == 404:
                result = (True, "no robots.txt (HTTP 404)")
            elif exc.code >= 500:
                raise UpstreamUnavailableError(
                    f"{robots_url} returned HTTP {exc.code}", http_status=exc.code
                ) from exc
            else:
                result = (True, f"robots.txt returned HTTP {exc.code}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise UpstreamUnavailableError(f"Unable to reach {robots_url}: {exc}") from exc

        self._robots_cache[cache_key] = result
        return result

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        enforce_robots: bool = True,
    ) -> HttpResponse:
        """Execute a polite HTTP GET request.

        Refuses requests blocked by robots.txt or gated by CAPTCHA / anti-bot challenges.
        """
        if enforce_robots:
            allowed, detail = self.check_robots(url)
            if not allowed:
                if "anti-bot" in detail.lower():
                    raise AntiBotChallengeError(detail)
                raise RobotsDisallowedError(detail)

        parsed = urllib.parse.urlparse(url)
        req_headers = {"User-Agent": self.user_agent}
        if headers:
            req_headers.update(headers)

        attempt = 0
        effective_timeout = timeout if timeout is not None else self.timeout
        while True:
            attempt += 1
            self._throttle(parsed.netloc)
            req = urllib.request.Request(url, headers=req_headers, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=effective_timeout) as resp:
                    body = resp.read()
                    resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                    ctype = resp_headers.get("content-type", "").lower()
                    if "text/html" in ctype and _looks_like_antibot(
                        body[:4096].decode("utf-8", errors="replace")
                    ):
                        raise AntiBotChallengeError(
                            f"Anti-bot / CAPTCHA challenge detected at {url}; refusing bypass"
                        )
                    return HttpResponse(
                        status=int(resp.status),
                        url=resp.geturl(),
                        headers=resp_headers,
                        body=body,
                    )
            except urllib.error.HTTPError as exc:
                snippet = exc.read(1500).decode("utf-8", errors="replace")
                if exc.code in (403, 429) and _looks_like_antibot(snippet):
                    raise AntiBotChallengeError(
                        f"Anti-bot / CAPTCHA challenge detected at {url} (HTTP {exc.code}); refusing bypass"
                    ) from exc
                if exc.code in (429, 502, 503, 504):
                    if attempt <= self.max_retries and exc.code != 503:
                        retry_after = exc.headers.get("Retry-After")
                        delay = float(retry_after) if (retry_after and retry_after.isdigit()) else 1.5
                        time.sleep(min(delay, 5.0))
                        continue
                    cleaned_snippet = " ".join(snippet.split())[:220]
                    raise UpstreamUnavailableError(
                        f"HTTP {exc.code} from {url}: {cleaned_snippet or exc.reason}",
                        http_status=exc.code,
                    ) from exc
                raise
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempt <= self.max_retries:
                    time.sleep(1.0)
                    continue
                raise UpstreamUnavailableError(f"Network/timeout error for {url}: {exc}") from exc


def _looks_like_antibot(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in ANTI_BOT_MARKERS)
