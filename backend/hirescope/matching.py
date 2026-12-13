"""Canonicalise source text and decide only what the evidence establishes."""

import re
import unicodedata
from html import unescape

from .domain import Decision, Exchange, HiringRequest, Mention, Posting, Question

ALIASES = {
    "JavaScript": "JavaScript|JS",
    "Python": "Python",
    "TypeScript": "TypeScript",
    "React": "React(?:\\.?js)?",
    "Node.js": "Node\\.?js",
    "Java": "Java",
    "Spring Boot": "Spring\\s?Boot",
    "AWS": "AWS|Amazon Web Services",
    "Azure": "Azure",
    "Google Cloud": "Google Cloud(?: Platform)?|GCP",
    "Kubernetes": "Kubernetes|K8s",
    "Docker": "Docker",
    "SQL": "SQL",
    "PostgreSQL": r"Postgres(?:\s?QL)?",
    "Excel": "(?:MS |Microsoft )?Excel",
    "Power BI": "Power\\s?BI",
    "Tableau": "Tableau",
    "CI/CD": "CI[ /-]+CD",
    "REST APIs": "REST(?:ful)? APIs?",
    "AutoCAD": "AutoCAD",
    "SolidWorks": "SolidWorks",
    "Patient assessment": "patient assessment",
    "Triage": "triage",
    "Financial reporting": "financial reporting",
    "Reconciliation": "(?:bank )?reconciliation",
    "Communication": "communication",
    "CPR": "CPR",
    "Infection Control": "infection control",
    "GD&T": r"GD\s*&\s*T|geometric dimensioning and tolerancing",
    "Go": "Golang|Go",
    "C": "C",
}
KINDS = {
    "Infection Control": "professional",
    "GD&T": "professional",
    "CPR": "certification",
    "Communication": "interpersonal",
    "Financial reporting": "professional",
    "Reconciliation": "professional",
    "Patient assessment": "professional",
    "Triage": "professional",
}
TOOLS = {
    "Excel",
    "AWS",
    "Azure",
    "Google Cloud",
    "Docker",
    "Kubernetes",
    "Tableau",
    "AutoCAD",
    "SolidWorks",
    "Power BI",
    "PostgreSQL",
}
PATTERNS = {k: re.compile(rf"(?<![\w+#])(?:{v})(?![\w+#])", re.I) for k, v in ALIASES.items()}
PLACES = {
    "bengaluru": "in",
    "mumbai": "in",
    "houston": "us",
    "texas": "us",
    "dallas": "us",
    "new york": "us",
    "toronto": "ca",
    "london": "gb",
    "austin": "us",
    "seattle": "us",
}
GEO_ALIASES = {
    "bangalore": "bengaluru",
    "bengaluru urban": "bengaluru",
    "nyc": "new york",
    "tx": "texas",
    "bombay": "mumbai",
}
GENERIC = {
    "engineer",
    "developer",
    "analyst",
    "manager",
    "specialist",
    "any",
    "anything",
    "unknown",
    "not sure",
    "unsure",
    "someone",
    "whatever",
    "i don't know",
    "yes",
    "no",
}
LEVELS = {"sr": "senior", "jr": "junior", "snr": "senior"}
LEVEL_RE = r"\b(senior|junior|lead|principal|staff|entry level|intern|trainee)\b"


def clean(value: str) -> str:
    plain = re.sub(r"<[^>]{1,300}>", " ", unescape(value))
    return " ".join(unicodedata.normalize("NFKC", plain).split())


def norm(value: str) -> str:
    return " ".join(re.findall(r"[\w+#]+", clean(value).casefold()))


def geo(value: str) -> str:
    value = norm(value)
    for alias, name in GEO_ALIASES.items():
        value = re.sub(rf"\b{alias}\b", name, value)
    return value


def employer(value: str) -> str:
    name = re.sub(r"\s+(?:ltd|limited|llc|inc|incorporated|pvt ltd|corp)$", "", norm(value))
    return (
        "" if name in {"unknown", "confidential", "not disclosed", "n a", "undisclosed"} else name
    )


def title(value: str) -> tuple[str, str]:
    words = " ".join(LEVELS.get(w, w) for w in norm(value).split())
    level = re.search(LEVEL_RE, words)
    core = re.sub(LEVEL_RE, " ", words)
    core = re.sub(r"\bsoftware developer\b", "software engineer", core)
    core = re.sub(r"\b(?:software development engineer|sde|swe)\b", "software engineer", core)
    core = re.sub(
        r"\bregistered nurse rn\b|\brn registered nurse\b|^rn$", "registered nurse", core.strip()
    )
    core = re.sub(r"\bmech engineer\b", "mechanical engineer", core)
    core = re.sub(
        r"\bfull time\b|\bpart time\b|\bpermanent\b|\bhybrid\b|\bon site\b|\bremote\b", " ", core
    )
    return " ".join(core.split()), level[0] if level else ""


def verified(text: str, field: str, match: re.Match, name: str) -> bool:
    before, after = text[: match.start()], text[match.end() :]
    clause = re.split(r"[.;:\n]|\b(?:but|however)\b", before, flags=re.I)[-1]
    if re.search(r"\b(?:no|without|neither|not|lack of)\b[^,;:.]{0,65}$", clause, re.I):
        return False
    if re.match(
        r"\s*(?:(?:is|experience is|skills? (?:is|are))\s+)?(?:not (?:needed|required|used)|unnecessary)\b",
        after,
        re.I,
    ):
        return False
    if (
        name == "Excel"
        and match[0].casefold() == "excel"
        and (
            re.match(r"\s+(?:at|in|as|under)\b", after, re.I)
            or re.search(r"\b(?:to|will|can)\s*$", before, re.I)
        )
    ):
        return False
    if name in {"Go", "C"} and match[0].lower() != "golang":
        return (
            match[0] == name
            and bool(
                re.search(
                    r"programming|language|developer|engineer|coding|Python|Java|C\+\+|Golang",
                    text,
                    re.I,
                )
            )
            and not re.match(r"\s+(?:to|ahead|through|on|out)\b", after, re.I)
        )
    return True


def skills(p: Posting, proposals: list[Mention]) -> list[Mention]:
    found = {}
    for field in ("title", "description"):
        text = getattr(p, field)
        for name, pat in PATTERNS.items():
            for m in pat.finditer(text):
                if verified(text, field, m, name):
                    excerpt = text[max(0, m.start() - 35) : m.end() + 35].strip()
                    found[name.casefold()] = Mention(
                        name=name,
                        kind=KINDS.get(name, "tool" if name in TOOLS else "technical"),
                        field=field,
                        excerpt=excerpt,
                    )
                    break
    for item in proposals:
        body = getattr(p, item.field)
        if item.excerpt not in body or len(item.name.split()) > 6:
            continue
        name = next((k for k, r in PATTERNS.items() if r.fullmatch(item.name)), item.name)
        if name in PATTERNS:
            continue  # Already verified against every occurrence above.
        token = re.compile(rf"(?<!\w){re.escape(item.name)}(?!\w)", re.I)
        if not token.search(item.excerpt):
            continue
        pos = body.index(item.excerpt)
        m = token.search(body, pos, pos + len(item.excerpt))
        if not m or not verified(body, item.field, m, name):
            continue
        if item.kind in {"technical", "tool"} and re.search(
            r"\b(?:years?|degree|bachelor|master|diploma|responsible|certified|licen[cs]e)\b|[;.!?]$",
            item.name,
            re.I,
        ):
            continue
        if item.kind in {"technical", "tool"} and re.match(
            r"^(?:you |we |develop |build |maintain |manage |provide |create |deliver |support )",
            item.name,
            re.I,
        ):
            continue
        if item.name.casefold() not in found or item.field == "description":
            found[item.name.casefold()] = item
    for mention in found.values():
        if mention.field == "title":
            mention.demand = "title-only"
            continue
        pattern = PATTERNS.get(mention.name, re.compile(re.escape(mention.name), re.I))
        source = getattr(p, mention.field)
        offset = source.find(mention.excerpt)
        match = pattern.search(source, offset, offset + len(mention.excerpt))
        if match:
            before = re.split(r"[.;!?]", source[: match.start()])[-1][-80:]
            after = re.split(r"[.;!?]", source[match.end() :])[0][:55]
            phrase = before + " " + after
            if re.search(r"preferred|desirable|nice.to.have", phrase, re.I):
                mention.demand = "preferred"
            elif re.search(r"required|must.have|essential", phrase, re.I):
                mention.demand = "required"
            else:
                mention.demand = "mentioned"
    return sorted(found.values(), key=lambda x: x.name.casefold())


def interpret(text: str, exchanges: list[Exchange]) -> HiringRequest:
    source = clean(text)
    parts = re.split(r"\s+(?:in|near|based in)\s+|,\s*", source, maxsplit=1, flags=re.I)
    role = re.sub(
        r"^(?:(?:we(?:'re| are)? |i am )?(?:looking for|hiring|need)\s+(?:a |an )?)",
        "",
        parts[0],
        flags=re.I,
    )
    role = re.split(r"\s+(?:with|requiring|using)\s+", role, flags=re.I)[0]
    loc = parts[1].split(",")[0].strip() if len(parts) == 2 else ""
    statewide = bool(
        re.search(r"\b(?:statewide|whole state|all of texas|across texas)\b", source, re.I)
    )
    constraints_text = source
    for x in exchanges:
        answer = x.answer.strip()
        if not answer or norm(answer) in GENERIC:
            continue
        if x.question.field == "occupation":
            role = answer
        elif x.question.field in {"location", "scope"}:
            if re.search(r"statewide|whole state|entire state|all of texas", answer, re.I):
                statewide = True
            else:
                loc = answer
        else:
            constraints_text = answer
    location_text = geo(loc)
    known = min(
        (place for place in PLACES if re.search(rf"\b{place}\b", location_text)),
        key=location_text.index,
        default=None,
    )
    country = PLACES.get(known, "")
    # Country-qualified locations also work outside the small offline alias catalogue.
    explicit = {
        "canada": "ca",
        "india": "in",
        "united kingdom": "gb",
        "uk": "gb",
        "united states": "us",
        "usa": "us",
    }
    scope = " ".join([parts[1] if len(parts) > 1 else "", loc])
    for label, code in explicit.items():
        if re.search(rf"\b{label}\b", scope, re.I):
            country = code
            loc = re.sub(rf"\b{label}\b", "", loc, flags=re.I).strip(" ,")
    if known == "london" and re.search(r"\bontario\b", scope, re.I):
        country = "ca"
    role = re.sub(
        r"\b(?:full[- ]time|part[- ]time|permanent|contract|remote|hybrid|on[- ]site)\b",
        " ",
        role,
        flags=re.I,
    )
    core, seniority = title(role)
    arrangement = [
        x
        for x in ("hybrid", "remote", "on-site")
        if re.search(x.replace("-", "[- ]?"), constraints_text, re.I)
    ]
    experience = re.findall(
        r"\b\d+\+?\s*(?:years?|yrs?)\b(?:\s+(?:of\s+)?experience)?", source, re.I
    )
    skill_text = re.search(
        r"\b(?:with|required skills?[: ]|requiring|using)\s*(.*?)(?:\s+in\s+|,|$)", source, re.I
    )
    required = []
    if skill_text:
        for entry in re.split(r"\s+and\s+|\s*&\s*|\s+/\s+", skill_text[1], flags=re.I):
            if entry.strip():
                required.append(
                    next(
                        (k for k, v in PATTERNS.items() if v.fullmatch(entry.strip())),
                        entry.strip(),
                    )
                )
    emp = re.search(r"\b(full[- ]time|part[- ]time)\b", source, re.I)
    contract = re.search(r"\b(permanent|contract)\b", source, re.I)
    cur = re.search(r"\b(INR|USD|CAD|GBP|EUR|AUD|NZD)\b", source, re.I)
    window = re.search(r"(?:last|past)\s+(\d+)\s+days?", source, re.I)
    return HiringRequest(
        occupation=core.title(),
        seniority=seniority,
        location=(known or loc).title(),
        country=country,
        statewide=statewide,
        required_skills=required,
        constraints=experience,
        employment=emp[0].lower().replace("-", "_").replace(" ", "_") if emp else "",
        contract=contract[0].lower() if contract else "",
        arrangement=" / ".join(arrangement),
        currency=cur[0].upper() if cur else "",
        days=int(window[1]) if window else 30,
        explicit_window=bool(window),
    )


def questions(r: HiringRequest) -> list[Question]:
    out = []
    if (
        not r.occupation
        or norm(r.occupation) in GENERIC
        or re.search(r"\b(?:or|maybe|either)\b", r.occupation, re.I)
    ):
        out.append(
            Question(
                field="occupation", prompt="Which occupation or discipline are you hiring for?"
            )
        )
    if (
        not r.location
        or norm(r.location) in GENERIC
        or re.search(r"\b(?:or|maybe|either)\b", r.location, re.I)
    ):
        out.append(
            Question(field="location", prompt="Which city or region, and country, should I search?")
        )
    elif geo(r.location) == "texas" and not r.statewide:
        out.append(
            Question(field="scope", prompt="Search across Texas, or focus on a particular city?")
        )
    if "/" in r.arrangement:
        out.append(
            Question(
                field="constraint", prompt="Which work arrangement is required for this search?"
            )
        )
    return out[:3]


def classify(p: Posting, r: HiringRequest) -> Decision:
    def result(status, reason):
        return Decision(status=status, reason=reason)

    if p.country and r.country != p.country:
        return result("irrelevant", "Country differs from the request")
    place = geo(" ".join([p.location, *p.areas]))
    if not place:
        return result("uncertain", "Location unavailable")
    texas_city = (
        r.statewide
        and geo(r.location) == "texas"
        and p.country == "us"
        and place in {"dallas", "houston", "austin"}
    )
    area = geo(r.location)
    if not texas_city and not re.search(rf"\b{re.escape(area)}\b", place):
        return result("irrelevant", "Outside requested geography")
    core, level = title(p.title)
    wanted = title(r.occupation)[0]
    # Common suffixes describe a speciality or location, not a different job.
    if core.startswith(wanted + " "):
        suffix = core.removeprefix(wanted + " ")
        if geo(suffix) == area or suffix in {
            "backend",
            "back end",
            "frontend",
            "front end",
            "full stack",
            "fullstack",
            "icu",
            "emergency department",
            "critical care",
            "pediatrics",
            "paediatrics",
        }:
            core = wanted
    if r.seniority and level and level != r.seniority:
        return result("irrelevant", "Explicit seniority mismatch")
    req_emp = r.employment
    if r.contract and r.contract != p.contract:
        return result(
            "irrelevant" if p.contract else "uncertain", "Contract type differs or is unknown"
        )
    if req_emp:
        employment = p.contract if req_emp in {"contract", "permanent"} else p.employment
        if employment != req_emp:
            return result(
                "irrelevant" if employment else "uncertain",
                "Employment basis differs or is unknown",
            )
    if r.arrangement:
        available = p.arrangement or next(
            (
                a
                for a in ("hybrid", "on-site", "remote")
                if re.search(rf"\b{a}\b", p.description, re.I)
            ),
            "",
        )
        if available != r.arrangement:
            return result(
                "irrelevant" if available else "uncertain", "Work arrangement differs or is unknown"
            )
    for constraint in r.constraints:
        if norm(constraint) not in norm(p.description):
            return result("uncertain", "Explicit constraint needs evidence")
    for name in r.required_skills:
        pat = PATTERNS.get(name, re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.I))
        if not any(
            verified(text, "description", m, name)
            for text in (p.title, p.description)
            for m in pat.finditer(text)
        ):
            return result("uncertain", "Required skill lacks affirmative evidence")
    if wanted == core and (not r.seniority or r.seniority == level):
        return result("confirmed", "Occupation, geography and supplied constraints match")
    if (wanted, core) in {
        ("data analyst", "business analyst"),
        ("data analyst", "data engineer"),
        ("software engineer", "software test engineer"),
        ("software engineer", "machine learning engineer"),
        ("registered nurse", "registered practical nurse"),
        ("mechanical engineer", "civil engineer"),
    } or core.startswith(wanted + " assistant"):
        return result("irrelevant", "Advertised occupation differs")
    other_heads = {
        "recruiter",
        "manager",
        "nurse",
        "accountant",
        "analyst",
        "engineer",
        "driver",
        "teacher",
        "architect",
    }
    if (set(core.split()) - set(wanted.split())) & {"recruiter", "manager"} or (
        not set(core.split()) & set(wanted.split()) and set(core.split()) & other_heads
    ):
        return result("irrelevant", "Advertised occupation differs")
    return result("uncertain", "Review occupational duties and seniority in context")
