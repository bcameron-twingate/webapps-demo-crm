"""Deterministic fake companies. Domains are `.example` and phones are 555-01xx."""

import random
from datetime import UTC, datetime, timedelta

from swampsales.models import INDUSTRIES, CompanyIn

PREFIXES = (
    "Gator",
    "Bayou",
    "Swamp",
    "Marsh",
    "Cypress",
    "Delta",
    "Mangrove",
    "Everglade",
    "Reptile",
    "Snapjaw",
    "Lily Pad",
    "Heron",
    "Muddy Water",
    "Spanish Moss",
    "Croc",
    "Tidewater",
    "Backwater",
    "Bullfrog",
    "Sawgrass",
    "Moonlit Bog",
)
SUFFIXES = (
    "Logistics",
    "Analytics",
    "Robotics",
    "Foods",
    "Labs",
    "Systems",
    "Partners",
    "Holdings",
    "Dynamics",
    "Networks",
    "Outfitters",
    "Works",
    "Ventures",
    "Health",
)
PLACES = (
    ("New Orleans", "US"),
    ("Miami", "US"),
    ("Tampa", "US"),
    ("Houston", "US"),
    ("Savannah", "US"),
    ("Charleston", "US"),
    ("Austin", "US"),
    ("Seattle", "US"),
    ("Vancouver", "CA"),
    ("Victoria", "CA"),
    ("Toronto", "CA"),
    ("Montreal", "CA"),
    ("London", "GB"),
    ("Dublin", "IE"),
    ("Amsterdam", "NL"),
    ("Berlin", "DE"),
    ("Paris", "FR"),
    ("Lisbon", "PT"),
    ("Stockholm", "SE"),
    ("Sydney", "AU"),
    ("Brisbane", "AU"),
    ("Auckland", "NZ"),
    ("Singapore", "SG"),
    ("Tokyo", "JP"),
    ("São Paulo", "BR"),
)
OWNERS = (
    "Ally Gator",
    "Croc O. Dile",
    "Marsh Mallow",
    "Bayou Bill",
    "Cypress Hill",
    "Lily Padd",
)
FIRST_NAMES = (
    "Avery",
    "Jordan",
    "Riley",
    "Morgan",
    "Casey",
    "Quinn",
    "Harper",
    "Rowan",
    "Sage",
    "Emerson",
    "Finley",
    "Skyler",
    "Dakota",
    "Reese",
    "Parker",
    "Hayden",
)
LAST_NAMES = (
    "Fenwick",
    "Bramble",
    "Holloway",
    "Marsh",
    "Delacroix",
    "Thibodeaux",
    "Reed",
    "Brooks",
    "Fontaine",
    "Hebert",
    "Lowry",
    "Calloway",
    "Pruitt",
    "Dunmore",
    "Ashby",
    "Kincaid",
)
STAGE_WEIGHTS = (
    ("Prospect", 25),
    ("Qualified", 20),
    ("Proposal", 18),
    ("Negotiation", 12),
    ("Won", 15),
    ("Lost", 10),
)
NOTES = (
    "Champion is enthusiastic; procurement is slow.",
    "Asked about zero trust access for contractors.",
    "Replacing a legacy VPN this year.",
    "Budget approved for Q3. Needs a security review.",
    "Intro via a partner. Follow up after their offsite.",
    "Interested in per-app access for internal tools.",
    "Competitive deal; pricing is the main concern.",
    "",
)


def _slug(name: str) -> str:
    return "".join(c for c in name.lower().replace(" ", "-") if c.isalnum() or c == "-")


def generate_companies(
    count: int, seed: int = 42, now: datetime | None = None
) -> list[tuple[CompanyIn, str, str]]:
    """`count` fake companies as (data, created_at, updated_at). Same seed, same output."""
    rng = random.Random(seed)
    now = now or datetime.now(UTC)
    stages = [s for s, _ in STAGE_WEIGHTS]
    weights = [w for _, w in STAGE_WEIGHTS]
    used: set[str] = set()
    out: list[tuple[CompanyIn, str, str]] = []
    while len(out) < count:
        name = f"{rng.choice(PREFIXES)} {rng.choice(SUFFIXES)}"
        if name in used:
            name = f"{name} {rng.choice(('Group', 'Co', 'Inc', 'Ltd', 'LLC'))}"
            if name in used:
                continue
        used.add(name)
        slug = _slug(name)
        city, country = rng.choice(PLACES)
        employees = int(
            rng.choice((12, 25, 40, 80, 150, 300, 600, 1200, 2500, 6000)) * rng.uniform(0.7, 1.4)
        )
        first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
        created = now - timedelta(days=rng.randint(30, 365), minutes=rng.randint(0, 1440))
        updated = created + timedelta(days=rng.randint(0, max(0, (now - created).days)))
        data = CompanyIn(
            name=name,
            industry=rng.choice(INDUSTRIES),
            website=f"https://{slug}.example",
            hq_city=city,
            hq_country=country,
            employees=employees,
            annual_revenue=employees * rng.randint(80, 400) * 1000,
            deal_stage=rng.choices(stages, weights)[0],
            deal_value=round(employees * rng.randint(40, 220), -2),
            account_owner=rng.choice(OWNERS),
            contact_name=f"{first} {last}",
            contact_email=f"{first.lower()}.{last.lower()}@{slug}.example",
            contact_phone=f"+1-555-01{rng.randint(0, 99):02d}",
            notes=rng.choice(NOTES),
        )
        out.append(
            (
                data,
                created.isoformat(timespec="seconds"),
                min(updated, now).isoformat(timespec="seconds"),
            )
        )
    return out
