"""Conservative labels extracted from explicit fields in public postings."""

import re
from datetime import UTC, datetime
from typing import TypedDict


class TextMetadata(TypedDict):
    role_category: str | None
    seniority: str | None
    experience_min_years: float | None
    visa_sponsorship: bool | None
    relocation: str | None
    english_level: str | None


ROLE_WORDS = {
    "Engineering": ("engineer", "developer", "programmer", "architect"),
    "Data": ("data scientist", "data analyst", "data engineer", "machine learning"),
    "Design": ("designer", "design lead", "ux ", "ui "),
    "Product": ("product manager", "product owner"),
    "Sales": ("sales", "account executive", "business development"),
    "Marketing": ("marketing", "growth manager"),
    "Operations": ("operations", "logistics"),
}


def posting_date(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        cleaned = value.strip().removesuffix(" UTC").replace("Z", "+00:00")
        try:
            date = datetime.fromisoformat(cleaned)
        except ValueError:
            date = datetime.strptime(cleaned, "%m/%d/%Y")
    except ValueError:
        return None
    return date.replace(tzinfo=UTC) if date.tzinfo is None else date.astimezone(UTC)


def explicit_country_code(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        name = value.strip()
        if re.fullmatch(r"[A-Za-z]{2}", name):
            return (name.upper(),)
        names = {
            "australia": "AU",
            "austria": "AT",
            "belgium": "BE",
            "brazil": "BR",
            "canada": "CA",
            "colombia": "CO",
            "czech republic": "CZ",
            "denmark": "DK",
            "finland": "FI",
            "france": "FR",
            "germany": "DE",
            "india": "IN",
            "ireland": "IE",
            "italy": "IT",
            "japan": "JP",
            "mexico": "MX",
            "netherlands": "NL",
            "new zealand": "NZ",
            "norway": "NO",
            "poland": "PL",
            "portugal": "PT",
            "singapore": "SG",
            "south africa": "ZA",
            "spain": "ES",
            "sweden": "SE",
            "switzerland": "CH",
            "united arab emirates": "AE",
            "united kingdom": "GB",
            "uk": "GB",
            "united states": "US",
            "united states of america": "US",
            "usa": "US",
        }
        if code := names.get(name.lower()):
            return (code,)
    return ()


def text_metadata(title: str, description: str | None) -> TextMetadata:
    title_lower = title.lower()
    body = description or ""
    category = next(
        (name for name, words in ROLE_WORDS.items() if any(word in title_lower for word in words)),
        None,
    )
    seniority = next(
        (
            name
            for name, pattern in (
                ("intern", r"\b(?:intern|internship)\b"),
                ("junior", r"\b(?:junior|entry.level)\b"),
                ("principal", r"\bprincipal\b"),
                ("staff", r"\bstaff\b"),
                ("senior", r"\b(?:senior|sr\.)\b"),
                ("lead", r"\blead\b"),
            )
            if re.search(pattern, title_lower)
        ),
        None,
    )
    experience = re.search(
        r"\b(?:at least|minimum of|minimum)?\s*(\d{1,2})(?:\s*[-–]\s*\d{1,2})?\+?\s+years?"
        r"\s+(?:of\s+)?(?:relevant\s+|professional\s+)?experience\b",
        body,
        re.I,
    )
    if re.search(r"\b(?:no|without|unable to provide)\s+(?:visa\s+)?sponsorship\b", body, re.I):
        sponsorship = False
    elif re.search(r"\b(?:visa sponsorship (?:available|provided)|will sponsor)\b", body, re.I):
        sponsorship = True
    else:
        sponsorship = None
    if re.search(
        r"\b(?:relocation (?:assistance|support|package) "
        r"(?:provided|available|offered)|we (?:offer|provide) relocation)\b",
        body,
        re.I,
    ):
        relocation = "offered"
    elif re.search(
        r"\b(?:no relocation (?:assistance|support|package)|"
        r"relocation (?:is )?not (?:provided|available|offered))\b",
        body,
        re.I,
    ):
        relocation = "not offered"
    else:
        relocation = None
    english = re.search(
        r"\b(?:English\s+(?:proficiency|level)\s+(?:of\s+)?(A[12]|B[12]|C[12])|(A[12]|B[12]|C[12])\s+English)\b",
        body,
        re.I,
    )
    english_level = (
        next((group.upper() for group in english.groups() if group), None) if english else None
    )
    return {
        "role_category": category,
        "seniority": seniority,
        "experience_min_years": float(experience.group(1)) if experience else None,
        "visa_sponsorship": sponsorship,
        "relocation": relocation,
        "english_level": english_level,
    }
