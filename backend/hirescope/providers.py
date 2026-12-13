"""Provider boundaries. Constructing an adapter never reads account credentials."""

import hashlib
import json
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from threading import Lock
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from pydantic import ValidationError

from .domain import Page, Posting, Query
from .matching import clean

CURRENCY = {"us": "USD", "gb": "GBP", "in": "INR", "ca": "CAD"}


class ProviderError(Exception):
    """Safe message suitable for run notes."""


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


class Authorise(Protocol):
    def __call__(self, provider: str, purpose: str, payload_hash: str) -> str | None:
        """Atomically consume one externally approved attempt or raise ProviderError."""


def deny(provider: str, purpose: str, payload_hash: str) -> None:
    raise ProviderError(f"{provider} is disabled pending authorised account accounting.")


class Attempts:
    """Process-local single-use receipts. Live transports additionally require a durable gate."""

    def __init__(self, allowance: int = 0):
        self.remaining = allowance
        self._receipts: dict[str, Page | str] = {}
        self._lock = Lock()

    def run(self, operation: str, approved: str, fn: Callable[[], Page]) -> Page:
        with self._lock:
            if approved != operation:
                raise ProviderError("Missing approval for this exact attempt.")
            receipt = self._receipts.get(operation)
            if isinstance(receipt, Page):
                return receipt
            if isinstance(receipt, str):
                raise ProviderError(receipt)
            if self.remaining < 1:
                raise ProviderError("Request budget exhausted.")
            self.remaining -= 1
            self._receipts[operation] = (
                "Dispatch outcome unknown. Further requests need new approval."
            )
        try:
            page = fn()
        except ProviderError as exc:
            with self._lock:
                self._receipts[operation] = str(exc)
            raise
        with self._lock:
            self._receipts[operation] = page
        return page


def url_key(url: str) -> str:
    try:
        parts = urlsplit(url)
        if (
            parts.scheme not in {"https", "http"}
            or not parts.hostname
            or parts.username
            or parts.password
        ):
            return ""
        pairs = parse_qsl(parts.query)
        if any(
            k.casefold()
            in {"app_id", "app_key", "api_key", "apikey", "access_token", "authorization"}
            for k, _ in pairs
        ):
            return ""
        keys = [
            (k, v)
            for k, v in pairs
            if not k.lower().startswith("utm_") and k.lower() not in {"tracking", "ref", "gclid"}
        ]
        return urlunsplit(
            (
                parts.scheme.lower(),
                parts.netloc.lower(),
                parts.path.rstrip("/"),
                urlencode(sorted(keys)),
                "",
            )
        )
    except ValueError:
        return ""


def money(value) -> Decimal | None:
    if value is None:
        return None
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and abs(number) < Decimal("1e18") else None
    except InvalidOperation:
        return None


def normalise(raw: dict, country: str) -> Posting:
    def field(name: str) -> str:
        v = raw.get(name)
        return clean(v) if isinstance(v, str) else ""

    def nested(name: str) -> str:
        v = raw.get(name)
        label = v.get("display_name") if isinstance(v, dict) else None
        return clean(label) if isinstance(label, str) else ""

    name, loc, company, desc = (
        field("title"),
        nested("location"),
        nested("company"),
        field("description"),
    )
    raw_url = field("redirect_url")
    ident = raw.get("id")
    if type(ident) not in (str, int) or not str(ident).strip():
        fallback = url_key(raw_url)
        if not fallback and company and loc and len(desc) >= 80:
            fallback = digest([name, loc, company, desc, field("created")])
        if not fallback:
            raise ValueError("Insufficient identity")
        ident = digest(fallback)
    flag = str(raw.get("salary_is_predicted", "")).lower()
    return Posting(
        id=f"adzuna:{ident}",
        provider="adzuna",
        title=name,
        location=loc,
        areas=[clean(x) for x in raw["location"]["area"] if isinstance(x, str)]
        if isinstance(raw.get("location"), dict) and isinstance(raw["location"].get("area"), list)
        else [],
        country=country,
        employer=company,
        description=desc,
        url=raw_url if url_key(raw_url) else "",
        created=field("created"),
        contract=field("contract_type"),
        employment=field("contract_time"),
        salary_min=money(raw.get("salary_min")),
        salary_max=money(raw.get("salary_max")),
        predicted={"0": False, "1": True, "true": True, "false": False}.get(flag),
        currency=CURRENCY[country],
    )


def deduplicate(existing: dict[str, Posting], aliases: dict[str, str], incoming: list[Posting]):
    posts, links = dict(existing), dict(aliases)
    urls = {url_key(p.url): i for i, p in posts.items() if url_key(p.url)}
    for p in incoming:
        key = url_key(p.url)
        canonical = links.get(p.id) or (p.id if p.id in posts else urls.get(key))
        if canonical:
            links[p.id] = canonical
        else:
            canonical = p.id
            posts[p.id] = p
        if key:
            urls[key] = canonical
    return posts, links


class Adzuna:
    source = "adzuna"

    def __init__(
        self,
        app_id: str,
        app_key: str,
        *,
        authorise: Authorise = deny,
        transport: httpx.MockTransport | None = None,
    ):
        self._credentials = {"app_id": app_id, "app_key": app_key}
        self._gate = authorise
        self._transport = transport

    def fetch(self, query: Query, operation: str) -> Page:
        self._gate("Adzuna", operation, digest(query.model_dump()))
        params = {
            **self._credentials,
            "what": query.title,
            "where": query.location,
            "max_days_old": query.days,
            "results_per_page": query.size,
        }
        try:
            with httpx.Client(
                transport=self._transport,
                follow_redirects=False,
                trust_env=False,
                timeout=httpx.Timeout(20, connect=5),
            ) as client:
                response = client.get(
                    f"https://api.adzuna.com/v1/api/jobs/{query.country}/search/{query.page}",
                    params=params,
                    headers={"Accept": "application/json"},
                )
            if response.status_code != 200:
                reason = {
                    400: "Invalid search parameters",
                    401: "Account credentials rejected",
                    403: "Access denied",
                    429: "Rate limit reached",
                    500: "Provider unavailable",
                }.get(response.status_code, "Search service error")
                cooldown = response.headers.get("Retry-After", "")
                if response.status_code == 429 and cooldown.isdecimal() and len(cooldown) <= 8:
                    reason += f". Wait {cooldown} seconds"
                raise ProviderError(f"{reason} (HTTP {response.status_code}).")
            body = response.json()
            if (
                not isinstance(body, dict)
                or not isinstance(body.get("results"), list)
                or type(body.get("count")) is not int
                or body["count"] < 0
            ):
                raise ProviderError("Invalid jobs response envelope.")
            posts, invalid = [], 0
            for row in body["results"]:
                try:
                    if not isinstance(row, dict):
                        raise ValueError("Invalid row")
                    posting = normalise(row, query.country)
                    if isinstance(self._transport, httpx.MockTransport):
                        posting.provider = "synthetic"
                    posts.append(posting)
                except (ValidationError, ValueError):
                    invalid += 1
            return Page(postings=posts, total=body["count"], malformed=invalid)
        except httpx.TimeoutException:
            raise ProviderError("Search timed out. Delivery is uncertain.") from None
        except (httpx.HTTPError, ValueError):
            raise ProviderError("Unreadable jobs response or connection failure.") from None
