"""Department short codes and matching helpers shared by the CLI and OES scraper."""

# (short code, keyword in the dropdown's display text)
DEPT_SHORT_CODES = (
    ("SCIS", "COMPUTER"),
    ("CAS", "SOCIAL"),
    ("CEA", "ENGINEERING"),
    ("CBA", "BUSINESS"),
    ("COED", "TEACHER"),
    ("CON", "NURSING"),
    ("CCJE", "CRIMINAL"),
    ("NSTP", "NSTP"),
)

# Extra spellings accepted by --depts, mapped to the canonical short code.
DEPT_ALIASES = {
    "SCIS": "SCIS",
    "CAS": "CAS",
    "CEA": "CEA",
    "EN": "CEA",
    "ENG": "CEA",
    "ENGINEERING": "CEA",
    "CBA": "CBA",
    "COED": "COED",
    "CON": "CON",
    "CCJE": "CCJE",
    "NSTP": "NSTP",
}

DEPT_KEYWORDS = {code: keyword for code, keyword in DEPT_SHORT_CODES}


def short_dept_name(dept: str) -> str:
    """Map a department display name to its short code, if known."""
    upper = dept.upper()
    for code, keyword in DEPT_SHORT_CODES:
        if keyword in upper:
            return code
    return dept


def dept_keyword(name: str) -> str | None:
    """Return the dropdown keyword for a short code or alias, if known."""
    code = DEPT_ALIASES.get(name.upper())
    if code is None:
        return None
    return DEPT_KEYWORDS[code]
