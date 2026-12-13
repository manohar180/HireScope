"""Build one validated brief from posting-level observations and render it without I/O."""

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from .domain import (
    Advice,
    Attempt,
    Confidence,
    Coverage,
    Decision,
    Exchange,
    Finding,
    HiringRequest,
    Interpretation,
    MarketBrief,
    Outlook,
    Posting,
    Recommendations,
    Skill,
    valid_date,
)
from .matching import employer, norm
from .models import Focus
from .pay import format_pay, summarise_pay
from .providers import ProviderError


def confidence(n: int, total: int, diversity: int, limited: bool = False) -> Confidence:
    coverage = n / total if total else 0
    tag = (
        "High"
        if n >= 20 and coverage >= 0.8 and diversity >= 3 and not limited
        else ("Medium" if n >= 5 and coverage >= 0.5 else "Low")
    )
    return Confidence(
        tag=tag,
        reason=f"{n} usable of {total}, covering {diversity} named employers."
        + (" Incomplete search or concentrated evidence limits inference." if limited else ""),
    )


def build_brief(
    *,
    original: str,
    request: HiringRequest,
    as_of: datetime,
    exchanges: list[Exchange],
    history: list[Attempt],
    postings: dict[str, Posting],
    decisions: dict[str, Decision],
    analyses: dict[str, Interpretation],
    failures: dict[str, str],
    aliases: dict[str, str],
    limitations: list[str],
    model,
) -> MarketBrief:
    ids = sorted(i for i, d in decisions.items() if d.status == "confirmed")
    confirmed = [postings[i] for i in ids]
    n = len(ids)
    if not n:
        raise ValueError("A market brief requires confirmed evidence")
    limits = list(dict.fromkeys(limitations))

    def diversity(indices):
        return len({employer(postings[i].employer) for i in indices} - {""})

    def finding(label, indices, denom, conf=None):
        indices = sorted(set(indices))
        return Finding(
            label=label,
            ids=indices,
            count=len(indices),
            denominator=denom,
            percent=round(100 * len(indices) / denom, 2) if denom else None,
            confidence=conf or confidence(len(indices), denom, diversity(indices)),
        )

    statuses = Counter(d.status for d in decisions.values())
    if statuses["unanalysed"]:
        limits.append(f"Relevance classification failed for {statuses['unanalysed']} ads.")
    if statuses["uncertain"]:
        limits.append(f"{statuses['uncertain']} ads had insufficient evidence of relevance.")
    retrieved = sum(h.received for h in history)
    invalid = sum(h.malformed for h in history)
    coverage = Coverage(
        retrieved=retrieved,
        malformed=invalid,
        duplicates=retrieved - invalid - len(postings),
        unique=len(postings),
        confirmed=n,
        uncertain=statuses["uncertain"],
        irrelevant=statuses["irrelevant"],
        unanalysed=statuses["unanalysed"],
        skill_assessed=len(analyses),
    )
    demand = finding("Confirmed relevant advertisements", ids, len(postings))
    grouped = defaultdict(list)
    dates = {}
    for p in confirmed:
        if name := employer(p.employer):
            grouped[name].append(p.id)
        if created := valid_date(p.created, as_of):
            dates[p.id] = created
    employers = [
        finding(postings[members[0]].employer, members, n)
        for _, members in sorted(grouped.items(), key=lambda group: (-len(group[1]), group[0]))
    ]
    known = sum(x.count for x in employers)
    concentration = round(100 * employers[0].count / known, 2) if known else None
    recent_ids = [i for i, date in dates.items() if date >= as_of - timedelta(days=7)]
    date_conf = confidence(len(dates), n, diversity(dates))
    recent = finding("Ads posted in the last seven days", recent_ids, len(dates), date_conf)
    comp = summarise_pay(confirmed, request.currency, finding)
    pay_employers = Counter(employer(postings[i].employer) for i in comp.midpoints)
    pay_employers.pop("", None)
    pay_concentrated = bool(
        pay_employers and max(pay_employers.values()) > sum(pay_employers.values()) / 2
    )
    comp.comparable.confidence = confidence(
        len(comp.midpoints),
        n,
        len(pay_employers),
        limited=pay_concentrated or bool(comp.outlier_ids),
    )
    skill_map = defaultdict(dict)
    display_names = {}
    for i, a in sorted(analyses.items()):
        for m in a.mentions:
            group = (
                "skill"
                if m.kind in {"technical", "tool", "professional", "interpersonal"}
                else m.kind
            )
            key = (group, m.name.casefold())
            display_names.setdefault(key, (m.kind, m.name))
            skill_map[key][i] = m
    ranked = []
    for key, examples in skill_map.items():
        kind, name = display_names[key]
        count = len(examples)
        quality = confidence(len(analyses), n, diversity(examples), limited=diversity(examples) < 3)
        if count < 5 or all(m.field == "title" for m in examples.values()):
            quality = Confidence(
                tag="Low" if count == 1 or quality.tag == "Low" else "Medium",
                reason=f"{count} supporting ads from {diversity(examples)} named employers; {len(analyses)}/{n} ads assessed.",
            )
        ranked.append(
            Skill(
                **finding(name, examples, len(analyses), quality).model_dump(),
                kind=kind,
                examples=examples,
                independent_employers=diversity(examples),
                title_only_count=sum(m.field == "title" for m in examples.values()),
            )
        )
    ranked.sort(key=lambda s: (-s.count, -s.independent_employers, s.label))
    skills = [s for s in ranked if s.kind in {"technical", "tool", "professional", "interpersonal"}]
    recommended = [
        Advice(value=s.label, ids=s.ids, confidence=s.confidence)
        for s in skills
        if s.count >= 2 and s.independent_employers >= 2 and s.title_only_count < s.count
    ][:5]
    titles = Counter(norm(p.title) for p in confirmed)
    requested = " ".join(filter(None, [request.seniority.title(), request.occupation]))
    best = min(titles, key=lambda t: (-titles[t], t != norm(requested), t))
    title_ids = [p.id for p in confirmed if norm(p.title) == best]
    title_advice = Advice(
        value=postings[title_ids[0]].title,
        ids=title_ids,
        confidence=confidence(len(title_ids), n, diversity(title_ids)),
    )
    band = None
    if (
        comp.p25 is not None
        and (not request.currency or request.currency == comp.currency)
        and diversity(comp.midpoints) >= 2
        and not pay_concentrated
        and comp.comparable.confidence.tag != "Low"
    ):
        band = f"{format_pay(comp.p25, comp.currency, comp.period)} – {format_pay(comp.p75, comp.currency, comp.period)} ({comp.period})"
    else:
        if not comp.disclosure.count:
            limits.append(
                "No verified numeric pay was advertised. Predictions cannot establish a hiring band."
            )
        elif len(comp.midpoints) < 5:
            limits.append(
                f"Only {len(comp.midpoints)} comparable ads. A band requires five closed pay observations in one currency, period and employment group."
            )
        elif request.currency and request.currency != comp.currency:
            limits.append(
                f"No supported band in {request.currency}. Observations remain in {comp.currency}."
            )
        else:
            limits.append("Pay coverage or employer diversity is too low for a recommended band.")
    band_advice = Advice(
        value=band or "Insufficient comparable pay",
        ids=comp.comparable.ids,
        confidence=comp.comparable.confidence,
    )
    if comp.unknown_period_ids:
        limits.append(
            f"{len(comp.unknown_period_ids)} ads contain advertised pay with an unknown period."
        )
    if len(analyses) < n:
        limits.append(f"Skill extraction completed for {len(analyses)} of {n} relevant ads.")
    if any(not p.description for p in confirmed):
        limits.append(
            "Some relevant ads have only title evidence; body-only requirements may be missing."
        )
    if confirmed[0].provider == "adzuna":
        limits.append(
            "Adzuna provides description snippets. Disclosure and skill shares reflect the available text."
        )
    if len(dates) < n:
        limits.append(f"{n - len(dates)} relevant ads have missing, invalid or future dates.")
    if comp.outlier_ids:
        limits.append(
            "Verified pay outliers are retained; inspect their posting IDs before setting pay."
        )
    partial = (
        bool(limitations)
        or (concentration is not None and concentration > 50)
        or len(dates) < n / 2
        or known < n / 2
        or not recent_ids
        or statuses["uncertain"] + statuses["unanalysed"] > len(postings) / 5
    )
    market_conf = confidence(n, len(postings), len(employers), limited=partial)
    # Unknown employers/dates can change these lower and upper bounds.
    pressure_low = sum(
        (
            len(employers) >= 5,
            len(dates) >= 5 and len(recent_ids) / max(1, len(dates)) >= 0.5,
            len(recent_ids) >= 10,
        )
    )
    employer_possible = len(employers) + (n - known) >= 5
    share_possible = len(dates) < 5 or (len(recent_ids) + n - len(dates)) / n >= 0.5
    pressure_high = sum((employer_possible, share_possible, len(recent_ids) + n - len(dates) >= 10))

    def category(score):
        return ("Favourable", "Competitive", "Hard to fill")[min(score, 2)]

    ambiguous = category(pressure_low) != category(max(pressure_high, pressure_low))
    provisional = ambiguous or market_conf.tag == "Low"
    reason = f"{len(employers)} named employers and {len(recent_ids)} recent ads among {len(dates)} dated ads"
    pressure = "uncertain" if ambiguous else ("lower", "moderate", "higher")[min(pressure_low, 2)]
    reason += f" indicate {pressure} advertising pressure"
    outlook = Outlook(
        category="Competitive" if ambiguous else category(pressure_low),
        reason=reason + (" (provisional estimate)." if provisional else "."),
        confidence=Confidence(tag="Low", reason="Missing evidence can change the category.")
        if ambiguous
        else market_conf,
        provisional=provisional,
    )
    headlines = {}
    if comp.median is not None:
        headlines["compensation"] = (
            f"Median advertised pay was {format_pay(comp.median, comp.currency, comp.period)} ({comp.period}) across {comp.comparable.count} comparable ads."
        )
    if skills:
        lead = skills[0]
        headlines["leading_skill"] = (
            f"{lead.label} appeared in {lead.count} of {lead.denominator} skill-assessed ads."
        )
    if dates:
        headlines["recency"] = (
            f"{len(recent_ids)} of {len(dates)} dated ads appeared during the last seven days."
        )
    headlines["disclosure"] = f"{comp.disclosure.count} of {n} relevant ads disclose numeric pay."
    facts = {
        "headlines": headlines,
        "band": band,
        "title": title_advice.value,
        "skills": [a.value for a in recommended],
        "relevant": n,
    }
    try:
        focus = Focus.model_validate(model.focus(facts))
        headline = headlines[focus.headline]
        priorities = focus.priorities
    except (KeyError, ValueError, ProviderError):
        headline = next(iter(headlines.values()))
        priorities = ["title", "pay", "skills"]
        limits.append("Structured synthesis unavailable; steps use verified observations.")
    steps = {
        "title": f"Use “{title_advice.value}” as the working title.",
        "pay": f"Review {band} against the role's responsibilities."
        if band
        else "Collect comparable advertised base pay before setting a band.",
        "skills": "Lead the description with " + ", ".join(a.value for a in recommended) + "."
        if recommended
        else "Validate priority skills with the hiring team.",
        "coverage": "Check additional independent advertisements before generalising this sample.",
    }
    max_days = max((h.query.days for h in history if h.status == "received"), default=request.days)
    return MarketBrief(
        provenance=confirmed[0].provider,
        original=original,
        request=request,
        as_of=as_of,
        window_start=as_of - timedelta(days=max_days),
        summary=[
            f"The search found {n} relevant ads for {requested} in {request.location} from {len(employers)} named employers.",
            headline,
        ],
        exchanges=exchanges,
        history=history,
        assumptions=[
            "Ads measure sampled advertiser demand. Candidate availability and time to hire are unobserved.",
            f"Search window covers up to {max_days} days. Recency uses the research timestamp.",
        ],
        limitations=list(dict.fromkeys(limits)),
        coverage=coverage,
        demand=demand,
        recent=recent,
        known_date_ids=sorted(dates),
        employers=employers,
        named_employers=len(employers),
        employer_concentration_pct=concentration,
        compensation=comp,
        skills=skills,
        recommendations=Recommendations(
            title=title_advice,
            salary_band=band_advice,
            skills=recommended,
            next_steps=list(dict.fromkeys(steps[k] for k in priorities)),
        ),
        outlook=outlook,
        market_confidence=market_conf,
        postings=postings,
        decisions=decisions,
        analyses=analyses,
        analysis_failures=failures,
        aliases=aliases,
    )


def markdown(brief: MarketBrief) -> str:
    def esc(value):
        return re.sub(r"([\\\x60*_<>\[\]#|])", r"\\\1", str(value)).replace("\n", " ")

    c, r = brief.compensation, brief.recommendations

    def metric(f):
        return f"{esc(f.label)} — {f.count}/{f.denominator} ({f.percent if f.percent is not None else 'unavailable'}{'%' if f.percent is not None else ''}), {f.confidence.tag}"

    lines = [
        f"# {esc((brief.request.seniority.title() + ' ' + brief.request.occupation).strip())} · {esc(brief.request.location)}",
        f"Source: {brief.provenance} | {brief.window_start.date()} through {brief.as_of.isoformat()}",
        f"Requested: {esc(brief.original)}",
        " ".join(esc(s) for s in brief.summary),
        "## Hiring outlook",
        f"{brief.outlook.category} ({brief.outlook.confidence.tag}). {brief.outlook.reason}",
        f"Market confidence: {brief.market_confidence.tag}. {brief.market_confidence.reason}",
        "## Demand and employers",
        metric(brief.demand),
        metric(brief.recent),
        f"Named employers: {brief.named_employers}. Largest share of named ads: "
        + (
            f"{brief.employer_concentration_pct}%."
            if brief.employer_concentration_pct is not None
            else "unavailable."
        ),
        *(metric(f) for f in brief.employers),
        "## Compensation",
        metric(c.disclosure),
        metric(c.comparable),
    ]
    if c.midpoints:
        lines.append(f"Cohort: {c.currency}, {c.period}, {esc(c.basis)}.")
        for name, value in [
            ("Mean", c.mean),
            ("Median", c.median),
            ("P25", c.p25),
            ("P75", c.p75),
            ("Lowest lower bound", c.minimum),
            ("Highest upper bound", c.maximum),
        ]:
            if value is not None:
                lines.append(f"{name}: {format_pay(value, c.currency, c.period)}")
    for row in c.observations:
        if row.status == "advertised" and (
            row.period == "unknown" or c.comparable.count < 5 or row.reason
        ):
            unit = "Pay period unknown" if row.period == "unknown" else row.period
            lines.append(
                f"{unit} · {row.currency or 'Currency unknown'} · {esc(row.posting_id)} · {esc(row.raw)} {esc(row.reason)}"
            )
    lines.extend(
        [
            "## Observed skills",
            *(metric(s) + f" · {s.kind} · {s.title_only_count} title-only" for s in brief.skills),
            "## Recommendations",
            f"Suggested title: {esc(r.title.value)} ({len(r.title.ids)} ads, {r.title.confidence.tag}).",
            f"Salary band: {esc(r.salary_band.value)} ({len(r.salary_band.ids)} comparable ads, {r.salary_band.confidence.tag}).",
            "Priority skills: "
            + (
                ", ".join(
                    f"{esc(a.value)} ({len(a.ids)} ads, {a.confidence.tag})" for a in r.skills
                )
                or "Insufficient repeated evidence."
            ),
            *map(esc, r.next_steps),
            "## Run notes",
            *(f"{esc(x.question.prompt)} — {esc(x.answer)}" for x in brief.exchanges),
            *(
                f"{esc(h.query.title)}, {esc(h.query.location)}, {h.query.days} days, page {h.query.page}: {esc(h.status)} ({h.received} rows)."
                for h in brief.history
            ),
            ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in brief.coverage.model_dump().items()),
            *map(esc, brief.assumptions),
            *map(esc, brief.limitations),
            "## Evidence",
            *(
                f"{esc(f.label)}: {', '.join(map(esc, f.ids)) or 'No verified observations'}"
                for f in [
                    brief.demand,
                    brief.recent,
                    *brief.employers,
                    c.disclosure,
                    c.comparable,
                    *brief.skills,
                ]
            ),
            *(
                f"{esc(p.id)} · {esc(p.title)} · {esc(p.employer)} · {esc(p.url) or 'synthetic or unavailable source link'}"
                for p in brief.postings.values()
            ),
        ]
    )
    return "\n\n".join(lines) + "\n"
