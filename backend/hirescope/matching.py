"""Canonicalise source text and decide only what the evidence establishes."""

import re
import unicodedata
from html import unescape

from .domain import Decision, Exchange, HiringRequest, Mention, Posting, Question

ALIASES = {
    "C++": r"C\+\+",
    "C#": r"C#",
    "Business Intelligence": r"business intelligence",
    "Data Analytics": r"data analytics",
    "Data Analysis": r"data analysis",
    "Power Query": r"power\s?query",
    "AI": "AI|artificial intelligence",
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
    "Business Intelligence": "professional",
    "Data Analytics": "professional",
    "Data Analysis": "professional",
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
    "Power Query",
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


SKILL_KINDS = {"technical", "professional", "tool", "interpersonal"}
ROLE_END = re.compile(
    r"\b(?:analyst|engineer|developer|nurse|manager|consultant|specialist|accountant|"
    r"associate|officer|director|executive|representative|coordinator|technician|"
    r"scientist|administrator|architect|designer|supervisor|assistant|recruiter)s?"
    r"(?:\s+(?:[ivx]+|\d+))?$"
)
NON_SKILL = re.compile(
    r"\b(?:years?|yrs?|experience required|degree|bachelor|master|diploma|phd|mba|"
    r"certified|certification|licen[cs]e|responsible|responsibilities|candidate|"
    r"apply|hiring|vacancy|job|salary|requirements?|benefits|opportunity|join (?:us|our)|"
    r"we|you|will|must|looking for|full time|part time|immediate joiner)\b|"
    r"^(?:develop|build|maintain|manage|provide|create|deliver|support|prepare|"
    r"perform|ensure|work|coordinate|analyse|analyze|design and|report to|seeking)\s"
)


def skills(p: Posting, proposals: list[Mention], occupation: str = "") -> list[Mention]:
    # Compare complete role phrases, never stems. Analysis and analyst are different.
    roles = {title(occupation)[0], title(p.title)[0]}
    roles.update(title(part)[0] for part in re.split(r"\s+[-–—]\s+|[|,(/]", p.title))
    places = {geo(x) for x in [*p.areas, *p.location.split(",")]}
    company = employer(p.employer)

    def entity(name: str) -> bool:
        return bool(company and employer(name) == company) or geo(name) in places

    found = {}
    for field in ("title", "description"):
        text = getattr(p, field)
        for name, pat in PATTERNS.items():
            for m in pat.finditer(text):
                if verified(text, field, m, name) and not entity(m[0]):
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
        if item.excerpt not in body or (item.kind in SKILL_KINDS and len(item.name.split()) > 6):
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
        if item.kind in SKILL_KINDS:
            core = title(name)[0]
            if (
                not core
                or core in roles
                or ROLE_END.search(core)
                or entity(name)
                or NON_SKILL.search(norm(name))
                or re.search(r"[;!?]|\.$", name)
            ):
                continue
            if name.islower():
                item = item.model_copy(update={"name": name.title()})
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


WORK_FILTERS = {
    "employment": {
        "full_time": r"full ?time|ft",
        "part_time": r"part ?time|pt",
    },
    "contract": {
        "permanent": r"permanent|perm|indefinite",
        "contract": r"contracts?|contractor|fixed term|freelance",
    },
    "arrangement": {
        "on-site": r"on ?site|in (?:the )?office|office based|work from (?:the )?office|wfo",
        "remote": r"remote(?:ly)?|work from home|wfh|home based",
        "hybrid": r"hybrid",
    },
}


def grounded_request(r: HiringRequest, original: str, exchanges: list[Exchange]) -> HiringRequest:
    """Work filters require user evidence. Never use model defaults as hard exclusions."""
    texts = [norm(t.replace("_", " ")) for t in [original, *(x.answer for x in exchanges)]]
    updates = {}
    for field, options in WORK_FILTERS.items():
        if not getattr(r, field) and not any(
            re.fullmatch(pattern, norm(c.replace("_", " ")))
            for pattern in options.values()
            for c in r.constraints
        ):
            continue
        value = ""
        for text in texts:
            mentioned = []
            for label, pattern in options.items():
                match = re.search(rf"\b(?:{pattern})\b", text)
                if (
                    match
                    and not re.search(
                        r"\b(?:no|not|without|exclude|except) $", text[: match.start()]
                    )
                    and not re.match(r" (?:optional|preferred|not required)\b", text[match.end() :])
                ):
                    mentioned.append(label)
            if mentioned:
                value = (
                    " / ".join(mentioned) if field == "arrangement" or len(mentioned) == 1 else ""
                )
        updates[field] = value
    # Some model responses repeat typed defaults in the free-form constraint list.
    patterns = [pattern for options in WORK_FILTERS.values() for pattern in options.values()]
    updates["constraints"] = [
        c
        for c in r.constraints
        if not any(re.fullmatch(pattern, norm(c.replace("_", " "))) for pattern in patterns)
    ]
    return r.model_copy(update=updates)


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


def occupation_key(core: str) -> str:
    """Compare role and specialty without discarding additional qualifications."""
    core = re.sub(r"\b(back|front) end\b", r"\1end", core)
    core = re.sub(r"\brn\b", "registered nurse", core)
    core = re.sub(r"\b(backend|frontend) (?:engineering|development)\b", r"\1", core)
    core = re.sub(
        r"^(?:software )?(backend|frontend) (?:developer|engineer)$", r"software engineer \1", core
    )
    # Move a known occupational phrase as a unit. Never sort arbitrary title words.
    match = re.fullmatch(
        r"(.+) (software engineer|registered nurse|mechanical engineer|data analyst)", core
    )
    return f"{match[2]} {match[1]}" if match else core


def requested_role(r: HiringRequest) -> str:
    wanted = occupation_key(title(r.occupation)[0])
    if wanted == "software engineer" and any(
        norm(c) in {"backend", "back end"} for c in r.constraints
    ):
        return "software engineer backend"
    return wanted


def backend_duties(text: str) -> bool:
    if re.match(r"\s*(?:we|our (?:team|company)|the company)\b", text, re.I):
        return False
    return bool(
        re.search(
            r"\b(?:build|design|develop|implement|maintain|operate|write|deploy)\w*\b"
            r"[^.;!?]{0,55}\b(?:back[ -]?end|server[ -]?side|microservices?|(?:rest(?:ful)? |web )?apis?)\b",
            text,
            re.I,
        )
        and not re.search(
            r"\b(?:no|not|without|never|partner with|collaborate with|consume|integrate with)\b"
            r"[^.;!?]{0,50}\b(?:back[ -]?end|server[ -]?side|apis?|microservices?)\b",
            text,
            re.I,
        )
    )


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
    wanted = requested_role(r)
    grade = r"\b(?:i{1,3}|iv|v)\b"
    if not re.search(grade, wanted):
        core = re.sub(r"\b(engineer|developer|nurse|analyst|builder) " + grade, r"\1", core)
    core = occupation_key(core)
    # Strip a trailing tool list only when the remaining occupation matches exactly.
    parts = re.split(r"\s+[–—-]\s+|[|(]", p.title, maxsplit=1)
    if len(parts) == 2 and parts[1].strip(" )"):
        # A delimited specialty can precede the occupation in the request.
        reordered = parts[1].strip(" )") + " " + parts[0]
        if occupation_key(title(reordered)[0]) == wanted:
            core = wanted
    if len(parts) == 2 and occupation_key(title(parts[0])[0]) == wanted:
        labels = re.split(r"[,/|&]", parts[1].rstrip(") "))
        if all(any(pat.fullmatch(label.strip()) for pat in PATTERNS.values()) for label in labels):
            core = wanted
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
        if norm(constraint) in {"backend", "back end"} and core == "software engineer backend":
            continue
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
    if wanted == "software engineer backend":
        if core in {"software engineer frontend", "frontend", "pmo"}:
            return result("irrelevant", "The advertised role is outside backend development.")
        if re.search(
            r"\b(?:(?:only|exclusively|solely|strictly|purely) (?:front end|frontend|ui)|"
            r"(?:this is a|role is|position is) (?:front end|frontend|ui) (?:role|position|development)|"
            r"(?:front end|frontend|ui) (?:development |work )?only|"
            r"(?:no|not a) (?:backend|back end|server side) (?:role|work|duties|development|responsibilities|involvement))\b",
            norm(p.description),
        ):
            return result("uncertain", "The stated duties conflict with backend development.")
    if wanted == core and (not r.seniority or r.seniority == level):
        return result(
            "confirmed",
            "The title explicitly identifies backend engineering."
            if wanted == "software engineer backend"
            else "The title matches the requested occupation or a verified equivalent.",
        )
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
    if not p.description:
        return result("uncertain", "The title alone is inconclusive and duties are unavailable.")
    return result("uncertain", "Review occupational duties and seniority in context")
