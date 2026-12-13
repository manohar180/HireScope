"""Synthetic research cases and a small credential-free verification entry point."""

import json
import sys
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from langgraph.types import Command

from .domain import MarketBrief, Page, Posting, Query
from .matching import norm
from .models import OfflineModel
from .providers import Attempts
from .report import markdown
from .workflow import create_graph, initial

AS_OF = datetime(2026, 12, 10, 12, tzinfo=UTC)
CASES = {
    "software": (
        "Senior Software Engineer",
        "Bengaluru",
        "in",
        "Build services using Python, Postgres and AWS. Java is not required.",
    ),
    "analyst": (
        "Data Analyst",
        "Bengaluru",
        "in",
        "Use SQL, PowerBI and MS Excel for financial reporting.",
    ),
    "mechanical": (
        "Mechanical Engineer",
        "Houston",
        "us",
        "Design components in SolidWorks and AutoCAD.",
    ),
    "nurse": (
        "Registered Nurse",
        "Toronto",
        "ca",
        "Provide triage, patient assessment and infection control. Registered nurse licence required.",
    ),
    "deployed": (
        "Forward Deployed Engineer",
        "Bengaluru",
        "in",
        "Build customer integrations with Python and REST APIs.",
    ),
    "driver": (
        "Truck Driver",
        "Dallas",
        "us",
        "Use load planning and communication skills to handle deliveries.",
    ),
    "niche": (
        "Organ Builder",
        "London",
        "gb",
        "Restore pipe organs. Coordinate with the workshop.",
    ),
    "empty": ("Marine Biologist", "London", "gb", "Review marine habitat observations."),
    "large": (
        "Senior Software Engineer",
        "Bengaluru",
        "in",
        "Develop systems with Python and PostgreSQL.",
    ),
    "ambiguous": ("Mechanical Engineer", "Houston", "us", "Design parts using AutoCAD."),
}


class FixtureJobs:
    source = "synthetic"

    def __init__(self, pages: dict[tuple[str, int, int], Page], default: Page | None = None):
        self.pages = pages
        self.default = default or Page(postings=[], total=0)
        self.calls: list[Query] = []

    def fetch(self, query: Query, operation: str) -> Page:
        self.calls.append(query)
        return self.pages.get((norm(query.title), query.days, query.page), self.default)


def fixture(case: str):
    role, location, country, body = CASES[case]

    def posting(i, name=role, city=location, description=body, **changes):
        data = dict(
            id=f"synthetic:{case}:{i}",
            provider="synthetic",
            title=name,
            location=city,
            country=country,
            description=description,
            employer=f"Example firm {i % 5 + 1}",
            created=(AS_OF - timedelta(days=(i % 9))).isoformat(),
            employment="full_time",
            contract="permanent",
            currency={"in": "INR", "us": "USD", "ca": "CAD", "gb": "GBP"}[country],
        )
        return Posting(**(data | changes))

    request = f"{role} in {location}"
    if case == "ambiguous":
        request = "Engineer in Texas"
    target = 30
    if case == "large":
        target = 250
        pages = {}
        variants = [(role, 30), (role.replace("Engineer", "Developer"), 30), (role, 60)]
        for j, (variant, days) in enumerate(variants):
            for page in (1, 2):
                offset = 100 * j + (page - 1) * 50
                pages[(norm(variant), days, page)] = Page(
                    postings=[posting(i) for i in range(offset, offset + 50)], total=100
                )
        return request, FixtureJobs(pages), target
    n = 1 if case == "niche" else 8
    ads = []
    for i in range(n):
        desc = body
        if case == "software":
            desc += f" Base salary: ₹{[10, 12, 14, 16, 18, 20, 22, 28][i]} LPA."
        if case in {"mechanical", "driver", "analyst"}:
            firms = 5 if case == "analyst" else 3
            ads.append(
                posting(
                    i,
                    description=desc,
                    employer=f"Example firm {i % firms + 1}",
                    created=(AS_OF - timedelta(days=3 * i + 1)).isoformat(),
                )
            )
        else:
            ads.append(posting(i, description=desc))
    if case == "analyst":
        ads[0] = posting(0, salary_min=50000, salary_max=65000, predicted=True, created="unknown")
        ads[1] = posting(1, description=body + " Advertised salary: EUR 60,000.")
    if case == "empty":
        ads = []
    ads.extend(
        [
            posting(1001, name="Recruiter", description=f"Hire {role} candidates."),
            posting(1002, city="Another City"),
            posting(1003, name="Business Analyst", description=f"Work with {role} colleagues."),
        ]
    )
    if case == "software":
        ads.extend(
            [
                posting(1004, name="Junior Software Engineer"),
                posting(1005, name="Software Test Engineer"),
                posting(1006, name="Engineering Manager"),
                posting(1007, name="Software Engineer Recruiter"),
            ]
        )
    if n and case != "empty":
        ads.append(ads[0])
    page = Page(postings=ads, total=len(ads))
    return request, FixtureJobs({(norm(role), 30, 1): page}), target


def run_case(case="software", *, review=False):
    original, jobs, target = fixture(case)
    graph = create_graph(OfflineModel(), jobs, Attempts(6))
    config = {
        "configurable": {"thread_id": uuid4().hex},
        "max_concurrency": 2,
        "recursion_limit": 90,
    }
    state = graph.invoke(initial(original, AS_OF, target=target, review=review), config)
    while pauses := state.get("__interrupt__"):
        pause = pauses[0]
        event = pause.value
        if event["kind"] == "clarify":
            answer = {"occupation": "Mechanical Engineer", "scope": "Houston"}
        elif event["kind"] == "plan":
            answer = {"approve": True}
        else:
            answer = {"approve": True, "operation": event["operation"]}
        state = graph.invoke(Command(resume={pause.id: answer}), config)
    return state


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Render a synthetic offline research case.")
    parser.add_argument("case", choices=CASES, nargs="?", default="software")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    state = run_case(args.case)
    if state.get("report"):
        brief = MarketBrief(**state["report"])
        print(brief.model_dump_json(indent=2) if args.json else markdown(brief))
    elif args.json:
        print(
            json.dumps(
                {
                    "provenance": "synthetic",
                    "outcome": state["outcome"],
                    "history": state["history"],
                    "limitations": state["limitations"],
                },
                indent=2,
            )
        )
    else:
        print(f"Synthetic research outcome: {state['outcome']}. " + " ".join(state["limitations"]))
