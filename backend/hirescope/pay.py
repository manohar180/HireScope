"""Extract advertised pay and summarise one comparable population of postings."""

import re
from collections import defaultdict
from decimal import Decimal

from .domain import Compensation, Distribution, Pay, Posting

CODES = r"USD|CAD|GBP|EUR|INR|AUD|NZD"
MONEY = rf"(?:{CODES}|US\$|CA?\$|AU?\$|NZ\$|Rs\.?|[$₹£€])"
NUMBER = r"\d+(?:,\d{2,3})*(?:\.\d+)?"
SCALE = r"(?:lakhs?|lacs?|lpa|k)\b"
AMOUNT = re.compile(
    rf"(?<![\w.,])(?P<c1>{MONEY})?\s*(?P<a>{NUMBER})\s*(?P<s1>{SCALE})?"
    rf"(?:\s*(?:[-–—]|\bto\b)\s*(?P<c2>{MONEY})?\s*(?P<b>{NUMBER})\s*(?P<s2>{SCALE})?)?",
    re.I,
)
UNITS = {
    "annual": r"\b(?:annual(?:ly)?|yearly|(?:a|per)\s+(?:year|annum|yr))\b|(?<![a-z])lpa\b|/\s*(?:yr|year)\b|\bp\.a\.",
    "monthly": r"\b(?:monthly|(?:a|per)\s+month)\b|/\s*(?:mo|month)\b",
    "hourly": r"\b(?:hourly|(?:an|per)\s+(?:hour|hr))\b|/\s*(?:hr|hour)\b",
}
EXCLUDED = r"\b(?:bonus(?:es)?|equity|revenue|budget|funding|sales target|commission|stock options?|ote|sign.on)\b"
BASE = r"\b(?:salary|salaries|base pay|base compensation|hourly rate|wage|pay)\b"
CURRENCIES = {
    "₹": "INR",
    "RS": "INR",
    "RS.": "INR",
    "£": "GBP",
    "€": "EUR",
    "US$": "USD",
    "CA$": "CAD",
    "C$": "CAD",
    "AU$": "AUD",
    "A$": "AUD",
    "NZ$": "NZD",
    "$": "",
}


def number(raw: str, scale: str) -> Decimal:
    multiplier = 1000 if scale.lower() == "k" else 100000 if scale else 1
    return Decimal(raw.replace(",", "")) * multiplier


def text_pay(p: Posting) -> list[Pay]:
    result = []
    # Split clauses while retaining decimal points, thousands separators and p.a.
    for clause in re.split(
        r"[;\n!?]|\.(?=\s+[A-Z])|,\s+(?=[A-Za-z])|\s+(?:plus|and an additional)\s+", p.description
    ):
        for match in AMOUNT.finditer(clause):
            c1, a, s1, c2, b, s2 = match.group("c1", "a", "s1", "c2", "b", "s2")
            before = clause[: match.start()].lower()
            after = clause[match.end() :].lower()
            suffix = re.match(rf"\s*({CODES})\b", after, re.I)
            if not (c1 or c2 or suffix or s1 or s2 or re.search(BASE, before[-35:], re.I)):
                continue
            if not (c1 or c2 or s1 or s2 or suffix) and (
                re.match(
                    r"\s*(?:%|(?:years?|yrs?|people|ads|days?|months?|weeks?|hours?)\b)", after
                )
                or not re.search(
                    r"(?:salary|pay|wage|rate)\s*(?:is|of|from|up to|:|=)?\s*$", before, re.I
                )
            ):
                continue
            # The closest prefixed descriptor distinguishes salary from budgets and bonuses.
            cues = list(re.finditer(f"{BASE}|{EXCLUDED}", before, re.I))
            excluded = bool(cues and re.fullmatch(EXCLUDED, cues[-1][0], re.I))
            excluded |= bool(re.match(rf"\s*(?:annual\s+)?{EXCLUDED}", after, re.I))
            if not cues and not (b or re.search("|".join(UNITS.values()), clause, re.I)):
                continue
            symbol = (c1 or c2 or (suffix[1] if suffix else "")).upper()
            currency = CURRENCIES.get(symbol, symbol)
            prefix = re.search(r"\b(USD|CAD|AUD|NZD)\s*$", before, re.I)
            if symbol == "$" and prefix:
                currency = prefix[1].upper()
            if symbol == "$" and suffix and suffix[1].upper() in {"USD", "CAD", "AUD", "NZD"}:
                currency = currency or suffix[1].upper()
            if (
                not symbol
                and p.country == "in"
                and any(scale and scale.lower().startswith("l") for scale in (s1, s2))
            ):
                currency = "INR"
            second_currency = CURRENCIES.get((c2 or "").upper(), (c2 or "").upper())
            # Explicit source currency (fixtures/other documented feeds) can resolve a bare $.
            if (
                symbol == "$"
                and not currency
                and p.provider == "synthetic"
                and p.currency in {"USD", "CAD", "AUD", "NZD"}
            ):
                currency = p.currency
            left_scale, right_scale = s1 or "", s2 or ""
            if b and not left_scale and right_scale and Decimal(a.replace(",", "")) < 1000:
                left_scale = right_scale
            low = number(a, left_scale)
            high = number(b, right_scale) if b else low
            unit_context = f"{before[-32:]} {match[0]} {after[:28]}"
            units = [unit for unit, pat in UNITS.items() if re.search(pat, unit_context, re.I)]
            period = units[0] if len(units) == 1 else "unknown"
            status, reason = "advertised", ""
            if excluded:
                status, reason = "excluded", "Non-base compensation or business amount"
            elif (
                len(units) > 1
                or (c1 and c2 and c1.upper() != c2.upper() and currency != second_currency)
                or (suffix and currency and suffix[1].upper() != currency)
            ):
                status, reason = "conflict", "Conflicting currency or period"
            elif (
                low <= 0
                or high < low
                or high >= Decimal("1e18")
                or before.rstrip().endswith(("-", "−"))
            ):
                status, reason = "invalid", "Invalid or reversed salary"
            elif re.search(
                r"\b(?:from|at least|starting at|minimum)\s*$", before
            ) or after.lstrip().startswith("+"):
                high, reason = None, "Open lower bound"
            elif re.search(r"\b(?:up to|maximum)\s*$", before):
                low, reason = None, "Open upper bound"
            result.append(
                Pay(
                    posting_id=p.id,
                    raw=clause.strip(),
                    status=status,
                    low=low,
                    high=high,
                    currency=currency,
                    period=period,
                    basis=basis(p),
                    source="description",
                    reason=reason,
                )
            )
    return result


def basis(p: Posting) -> str:
    return " / ".join((p.employment or "unknown hours", p.contract or "unknown contract"))


def observations(p: Posting) -> list[Pay]:
    rows = text_pay(p)
    if p.salary_min is None and p.salary_max is None:
        return rows
    low, high = p.salary_min, p.salary_max
    status = (
        "predicted"
        if p.predicted is True
        else "advertised"
        if p.predicted is False
        else "unverified"
    )
    if any(v is not None and (not v.is_finite() or v <= 0) for v in (low, high)) or (
        low is not None and high is not None and high < low
    ):
        status = "invalid"
    rows.append(
        Pay(
            posting_id=p.id,
            raw=(
                f"{low} – {high}"
                if low is not None and high is not None
                else f"Lower bound {low}"
                if low is not None
                else f"Upper bound {high}"
            ),
            low=low,
            high=high,
            currency=p.currency,
            period=p.period,
            basis=basis(p),
            status=status,
            source="structured",
        )
    )
    return rows


def format_pay(value: Decimal, currency: str, period: str) -> str:
    if currency == "INR":
        digits, fraction = format(value, ".2f").split(".")
        prefix, last = digits[:-3], digits[-3:]
        groups = []
        while prefix:
            groups.insert(0, prefix[-2:])
            prefix = prefix[:-2]
        amount = "₹" + ",".join([*groups, last])
        if fraction != "00":
            amount += "." + fraction
        if period == "annual":
            amount += f" ({value / 100000:g} LPA)"
        return amount
    return f"{currency} {value:,.2f}".removesuffix(".00")


def display_range(low, high, currency: str, period: str) -> str:
    def amount(value):
        return format_pay(value, currency, period).strip()

    if low is None and high is None:
        return "Amount unavailable"
    if low is None:
        return "Up to " + amount(high)
    if high is None:
        return "From " + amount(low)
    return amount(low) if low == high else f"{amount(low)} – {amount(high)}"


def summarise_pay(postings: list[Posting], currency: str, finding) -> Compensation:
    all_rows = [row for p in postings for row in observations(p)]
    for row in all_rows:
        row.display = display_range(row.low, row.high, row.currency, row.period)
    advertised = [r for r in all_rows if r.status == "advertised"]
    groups = defaultdict(dict)
    by_id = defaultdict(list)
    for row in advertised:
        by_id[row.posting_id].append(row)
    for pid, rows in by_id.items():
        eligible = [
            r
            for r in rows
            if r.currency and r.period != "unknown" and r.low is not None and r.high is not None
        ]
        signatures = {(r.currency, r.period, r.low, r.high) for r in eligible}
        # An explicit text value can disambiguate identical structured endpoints of unknown unit.
        if len(signatures) > 1 or any(
            eligible
            and (
                (r.currency and r.currency != eligible[0].currency)
                or (r.period != "unknown" and r.period != eligible[0].period)
                or (r.low is not None and r.low != eligible[0].low)
                or (r.high is not None and r.high != eligible[0].high)
            )
            for r in rows
        ):
            for row in rows:
                row.reason = "Conflicting advertised observations; omitted from cohort"
            continue
        if eligible:
            r = eligible[0]
            groups[(r.currency, r.period, r.basis)][pid] = r
        else:
            for row in rows:
                if not row.reason:
                    row.reason = (
                        "Currency not verified"
                        if not row.currency
                        else "Pay period not verified"
                        if row.period == "unknown"
                        else "Only one endpoint supplied"
                    )
    key = (
        min(groups, key=lambda k: (k[0] != currency, -len(groups[k]), k))
        if groups
        else ("", "unknown", "")
    )
    rows = groups.get(key, {})
    for group, entries in groups.items():
        if group != key:
            for row in entries.values():
                row.reason = "Different currency, period or employment basis"
    mids = {i: (r.low + r.high) / 2 for i, r in rows.items()}
    stats = Distribution.from_midpoints(mids)
    p25, p75 = stats.p25, stats.p75
    outliers = []
    if p25 is not None:
        width = (p75 - p25) * Decimal("1.5")
        outliers = [i for i, v in mids.items() if v < p25 - width or v > p75 + width]
    explanation = ""
    if not advertised:
        explanation = "No verified advertised pay. Ask employers for a range and pay period."
    elif all(r.period == "unknown" for r in advertised):
        explanation = (
            f"{len(by_id)} of {len(postings)} advertisements disclosed pay. "
            "Their pay periods could not be verified, so an annual salary benchmark is unavailable."
        )
    elif len(mids) < 5:
        explanation = (
            f"{len(mids)} comparable ads. A median needs three and quartiles need five "
            "in one currency, pay period and employment group."
        )
    return Compensation(
        explanation=explanation,
        disclosure=finding("Disclosed numeric pay", list(by_id), len(postings)),
        comparable=finding("Comparable pay", list(mids), len(postings)),
        observations=all_rows,
        midpoints=mids,
        currency=key[0],
        period=key[1],
        basis=key[2],
        **stats.model_dump(),
        minimum=min((r.low for r in rows.values()), default=None),
        maximum=max((r.high for r in rows.values()), default=None),
        unknown_period_ids=sorted({r.posting_id for r in advertised if r.period == "unknown"}),
        outlier_ids=outliers,
    )
