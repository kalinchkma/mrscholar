"""Small deterministic dev seed for UI work. Not used in production.

    python -m mrscholar_backend.seed_dev --data-dir X [--today YYYY-MM-DD]

Deadlines and first-seen times are fixed offsets from ``--today`` (default: today, UTC), so
the same day always yields the same data. Does nothing if the database already has
universities.
"""

import argparse
import secrets
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlmodel import Session, select

from .config import Settings
from .db import create_db_engine, init_db
from .models import (
    Opportunity,
    OpportunityDeadline,
    Paper,
    Professor,
    ProfessorPaper,
    Template,
    University,
)

UNIS = [
    ("https://ror.org/seed0001", "University of Oxford", "GB", "Oxford", "top"),
    ("https://ror.org/seed0002", "ETH Zurich", "CH", "Zurich", "top"),
    ("https://ror.org/seed0003", "University of Toronto", "CA", "Toronto", "top"),
    ("https://ror.org/seed0004", "University of Tartu", "EE", "Tartu", "mid"),
    ("https://ror.org/seed0005", "Tohoku University", "JP", "Sendai", "mid"),
]

# (title, type, uni index, fields, funding, fee, waiver, deadline offsets in days, seen days ago)
OPPS = [
    (
        "MSc Computer Science scholarship",
        "masters",
        0,
        ["Computer Science"],
        "full",
        75,
        False,
        [20],
        1,
    ),
    ("PhD in Machine Learning", "phd", 1, ["Computer Science", "AI/ML"], "full", 0, False, [10], 2),
    ("Robotics research assistant", "ra", 1, ["Robotics"], "stipend", None, False, [45], 30),
    ("Postdoc in Quantum Computing", "postdoc", 2, ["Physics"], "full", 100, True, [90], 3),
    (
        "Summer research internship",
        "internship",
        2,
        ["Computer Science"],
        "stipend",
        0,
        False,
        [5],
        10,
    ),
    ("Exchange semester in Estonia", "exchange", 3, ["Engineering"], "partial", 0, False, [60], 40),
    (
        "Short course on data science",
        "short_course",
        3,
        ["Data Science"],
        "self_funded",
        30,
        False,
        [30],
        5,
    ),
    (
        "Undergraduate engineering scholarship",
        "undergrad",
        4,
        ["Engineering"],
        "tuition_only",
        50,
        True,
        [120],
        60,
    ),
    (
        "MEXT-style graduate scholarship",
        "scholarship",
        4,
        ["Robotics"],
        "full",
        None,
        False,
        [75, 150],
        4,
    ),
    (
        "MSc Data Science rolling intake",
        "masters",
        0,
        ["Data Science"],
        "partial",
        90,
        False,
        [],
        0,
    ),
]

PROFS = [
    (
        "Dr Ada Example",
        "Professor",
        "Computer Science",
        0,
        "accepting",
        ["machine learning", "vision"],
    ),
    ("Dr Ben Sample", "Associate Professor", "Robotics", 1, "likely", ["swarm robotics"]),
    ("Dr Chika Demo", "Assistant Professor", "Statistics", 2, "unknown", ["causal inference"]),
]

PAPERS = [
    ("10.0000/seed.1", "Learning visual features at scale", 2024, "Seed Conf", 120),
    ("10.0000/seed.2", "Swarm coordination with sparse signals", 2023, "Seed Journal", 45),
    ("10.0000/seed.3", "Causal discovery under drift", 2022, "Seed Letters", 12),
]


def seed(engine, today: date) -> bool:
    now = datetime(today.year, today.month, today.day, 12, 0)
    with Session(engine) as session:
        if session.exec(select(University).limit(1)).first() is not None:
            return False
        unis = []
        for ror, name, country, city, tier in UNIS:
            u = University(
                ror_id=ror,
                name=name,
                country=country,
                city=city,
                tier_overall=tier,
                created_at=now,
            )
            session.add(u)
            unis.append(u)
        session.flush()
        for title, typ, ui, fields, funding, fee, waiver, offsets, seen in OPPS:
            o = Opportunity(
                title=title,
                type=typ,
                university_id=unis[ui].id,
                country=unis[ui].country,
                fields=fields,
                funding_type=funding,
                app_fee_amount=fee,
                app_fee_currency="USD" if fee is not None else None,
                fee_waiver=waiver,
                official_url=f"https://example.org/opportunities/{len(title)}",
                first_seen=now - timedelta(days=seen),
            )
            session.add(o)
            session.flush()
            for off in offsets:
                session.add(
                    OpportunityDeadline(opportunity_id=o.id, date=today + timedelta(days=off))
                )
            if not offsets:
                session.add(OpportunityDeadline(opportunity_id=o.id, is_rolling=True))
        profs = []
        for name, pos, dept, ui, status, topics in PROFS:
            p = Professor(
                name=name,
                position=pos,
                department=dept,
                university_id=unis[ui].id,
                accepting_status=status,
                topics=topics,
            )
            session.add(p)
            profs.append(p)
        papers = []
        for doi, title, year, venue, cites in PAPERS:
            p = Paper(
                doi=doi,
                title=title,
                year=year,
                venue=venue,
                citations=cites,
                authors=["A. Example"],
            )
            session.add(p)
            papers.append(p)
        session.flush()
        for prof, paper in zip(profs, papers, strict=True):
            session.add(ProfessorPaper(professor_id=prof.id, paper_id=paper.id))
        session.add(
            Template(
                kind="professor_email",
                name="First contact",
                subject="Prospective student interested in {topic}",
                body="Dear {professor_name},\n\nI read {paper_title} and ...",
                built_in=True,
            )
        )
        session.commit()
    return True


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="seed_dev")
    p.add_argument("--data-dir", required=True, type=Path)
    p.add_argument("--today", type=date.fromisoformat, default=None)
    args = p.parse_args(argv)
    data_dir = args.data_dir.expanduser().resolve()
    engine = create_db_engine(Settings(data_dir=data_dir, token=secrets.token_hex(8)))
    init_db(engine)
    today = args.today or datetime.now(UTC).date()
    done = seed(engine, today)
    engine.dispose()
    print("seeded" if done else "database already has data; nothing done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
