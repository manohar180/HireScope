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
from .matching import SKILL_KINDS, classify, employer, grounded_request, norm
from .matching import skills as verified_skills
from .models import Focus, context_decision
from .pay import display_range, format_pay, summarise_pay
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

    def capitalized(value):
        return " ".join(w.capitalize() if w.islower() else w for w in value.split())

    request = request.model_copy(
        update={
            "occupation": capitalized(request.occupation),
            "location": capitalized(request.location),
        }
    )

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
        limits.append(
            f"Contextual relevance is unfinished for {statuses['unanalysed']} ads. These ads are excluded from the findings."
        )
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
        source_checked=n,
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
    for i in ids:
        mentions = (
            analyses[i].mentions
            if i in analyses
            else verified_skills(postings[i], [], request.occupation)
        )
        for m in mentions:
            group = "skill" if m.kind in SKILL_KINDS else m.kind
            key = (group, m.name.casefold())
            display_names.setdefault(key, (m.kind, m.name))
            skill_map[key][i] = m
    ranked = []
    for key, examples in skill_map.items():
        kind, name = display_names[key]
        count = len(examples)
        quality = confidence(
            n,
            len(postings),
            diversity(examples),
            limited=diversity(examples) < 3 or len(analyses) < n or bool(statuses["unanalysed"]),
        )
        if count < 5 or all(m.field == "title" for m in examples.values()):
            firms = diversity(examples)
            quality = Confidence(
                tag="Low" if count == 1 or quality.tag == "Low" else "Medium",
                reason=f"{count} supporting {'ad' if count == 1 else 'ads'} from {firms} named "
                f"{'employer' if firms == 1 else 'employers'}. {n} checked against source text, "
                f"{len(analyses)} assessed by the model.",
            )
        ranked.append(
            Skill(
                **finding(name, examples, n, quality).model_dump(),
                kind=kind,
                examples=examples,
                independent_employers=diversity(examples),
                title_only_count=sum(m.field == "title" for m in examples.values()),
            )
        )
    ranked.sort(key=lambda s: (-s.count, -s.independent_employers, s.label))
    skills = [s for s in ranked if s.kind in SKILL_KINDS]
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
        band = f"{display_range(comp.p25, comp.p75, comp.currency, comp.period)} ({comp.period})"
    else:
        if comp.explanation:
            limits.append(comp.explanation)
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
    if comp.unknown_period_ids and not comp.explanation:
        limits.append(
            f"{len(comp.unknown_period_ids)} ads contain advertised pay with an unknown period."
        )
    if len(analyses) < n:
        limits.append(
            f"Source text checked for all {n} confirmed ads. Model skill analysis completed for {len(analyses)}. Unfamiliar skills may be missing."
        )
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
        or len(analyses) < n
        or (concentration is not None and concentration > 50)
        or len(dates) < n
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
    # Two measures of recency alone cannot demonstrate broad employer competition.
    if len(employers) < 5:
        pressure_low = min(pressure_low, 1)
    if not employer_possible:
        pressure_high = min(pressure_high, 1)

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
            f"{lead.label} appeared in {lead.count} of {lead.denominator} confirmed ads."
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
    headline = next(iter(headlines.values()))
    priorities = ["title", "pay", "skills"]
    if model is not None:
        try:
            focus = Focus.model_validate(model.focus(facts))
            headline = headlines[focus.headline]
            priorities = focus.priorities
        except (KeyError, ValueError, ProviderError):
            limits.append(
                "The summary uses verified observations because the writing step was unavailable."
            )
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
        schema_version="2",
        provenance=confirmed[0].provider,
        original=original,
        request=request,
        as_of=as_of,
        window_start=as_of - timedelta(days=max_days),
        summary=[
            f"The search found {n} relevant ads for {requested} in {request.location} from {len(employers)} named employers.",
            headline,
            (
                "Confirm the pay period with employers before setting a budget."
                if comp.unknown_period_ids and not comp.midpoints
                else "Check the suggested band against the responsibilities before publishing."
                if band
                else "Collect more comparable pay disclosures before setting a range."
            ),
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


WORK_REASONS = {
    "Contract type differs or is unknown",
    "Employment basis differs or is unknown",
    "Work arrangement differs or is unknown",
}


def recheck_empty(state: dict) -> tuple[HiringRequest, dict[str, Decision], MarketBrief | None]:
    """Read-only recovery for a finished page that never produced a brief."""
    exchanges = [Exchange.model_validate(x) for x in state["exchanges"]]
    request = grounded_request(
        HiringRequest.model_validate(state["request"]), state["original"], exchanges
    )
    postings = {i: Posting.model_validate(p) for i, p in state["postings"].items()}
    decisions = {i: Decision.model_validate(d) for i, d in state["decisions"].items()}
    for pid, d in decisions.items():
        # These records passed the date check before hitting an employment filter.
        if d.reason in WORK_REASONS:
            revised = classify(postings[pid], request)
            if revised.reason == "Review occupational duties and seniority in context":
                revised.reason = "The available evidence needs contextual review."
            decisions[pid] = revised
    confirmed = [i for i, d in decisions.items() if d.status == "confirmed"]
    if not confirmed:
        return request, decisions, None
    brief = build_brief(
        original=state["original"],
        request=request,
        as_of=datetime.fromisoformat(state["as_of"]),
        exchanges=exchanges,
        history=[Attempt.model_validate(h) for h in state["history"]],
        postings=postings,
        decisions=decisions,
        aliases=state["aliases"],
        analyses={},
        failures={i: "not_assessed_by_model" for i in confirmed},
        limitations=[
            "Rechecked saved ads using only the work requirements you specified. Skills use source text only."
        ],
        model=None,
    )
    return request, decisions, brief


def current_brief(state: dict) -> MarketBrief:
    """Upgrade earlier saved evidence in memory without writing a checkpoint or invoking a model."""
    b = MarketBrief.model_validate(state["report"]).model_copy(deep=True)
    b.request = grounded_request(b.request, b.original, b.exchanges)
    # Only promote previously uncertain rows. Keep exclusions, unfinished work
    # and original model coverage intact, including the historical search window.
    promoted = False
    for pid, decision in b.decisions.items():
        p = b.postings[pid]
        if decision.status == "uncertain" or decision.reason in WORK_REASONS:
            revised = classify(p, b.request)
            created = valid_date(p.created, b.as_of)
            if revised.status == "confirmed" and (not created or created >= b.window_start):
                b.decisions[pid] = revised
                b.analysis_failures[pid] = "not_assessed_by_model"
                promoted = True
                continue
            if decision.reason in WORK_REASONS and revised.status != "confirmed":
                b.decisions[pid] = revised
                promoted |= revised.status != decision.status
        if decision.status != "unanalysed" and " — " in decision.reason:
            b.decisions[pid] = context_decision(decision.status)
    if b.schema_version == "2" and b.coverage.source_checked and not promoted:
        for skill in b.skills:
            if skill.count == 1:
                skill.confidence.reason = skill.confidence.reason.replace(
                    "1 supporting ads", "1 supporting ad"
                ).replace("1 named employers", "1 named employer")
        return b
    for pid, item in b.analyses.items():
        item.mentions = verified_skills(b.postings[pid], item.mentions, b.request.occupation)
    limits = list(state.get("limitations", b.limitations))
    if promoted:
        confirmed = sum(d.status == "confirmed" for d in b.decisions.values())
        target = state.get("plan", {}).get("target")
        limits = [note for note in limits if not re.match(r"Found \d+ of \d+ target ads", note)]
        if target and confirmed < target:
            limits.append(
                f"Found {confirmed} of {target} target ads within the permitted queries and budget."
            )
    if any("valid permitted tool" in limit for limit in limits):
        limits.insert(
            0, "A further search could not be prepared. The brief uses the ads already collected."
        )
    return build_brief(
        original=b.original,
        request=b.request,
        as_of=b.as_of,
        exchanges=b.exchanges,
        history=b.history,
        postings=b.postings,
        decisions=b.decisions,
        aliases=b.aliases,
        analyses=b.analyses,
        failures=b.analysis_failures,
        limitations=limits,
        model=None,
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
                f"{esc(brief.postings[row.posting_id].employer or 'Unnamed employer')} · {esc(row.display)} · {unit} · {esc(row.posting_id)}"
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
