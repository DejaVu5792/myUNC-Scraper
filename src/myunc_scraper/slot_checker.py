"""Check OES subject tallies and notify when a slot becomes available.

The tally column in ``available_subjects.csv`` looks like ``37/40`` (enrolled /
capacity). A subject is considered full only when every row for it is full, so
a block with an open lab slot still counts as having a slot available.

Notifications are edge-triggered: a subject with open slots is announced once,
and is announced again only after it has been seen full in a later run.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .change_detect import get_stored_content, store_content
from .config import AVAILABLE_SUBJECTS_CSV
from .notify import send_notification

TALLY_RE = re.compile(r"^\s*(\d+)\s*/\s*(\d+)\s*$")
STATE_KEY = "slot_checker_state"
REQUIRED_COLUMNS = [
    "dept",
    "code",
    "course_no",
    "unit",
    "title",
    "schedule",
    "type",
    "room",
    "teacher",
    "tally",
]


@dataclass(frozen=True)
class SlotRow:
    """One OES offering row (a lecture, lab, or other meeting)."""

    schedule: str
    type: str
    room: str
    teacher: str
    enrolled: int
    capacity: int

    @property
    def is_full(self) -> bool:
        return self.capacity <= 0 or self.enrolled >= self.capacity

    @property
    def slots_left(self) -> int:
        return max(self.capacity - self.enrolled, 0)


@dataclass
class SubjectSlots:
    """A subject (course_no) with all of its OES offering rows."""

    key: str
    course_no: str
    codes: list[str] = field(default_factory=list)
    title: str = ""
    dept: str = ""
    rows: list[SlotRow] = field(default_factory=list)

    @property
    def label(self) -> str:
        name = self.course_no or (self.codes[0] if self.codes else self.key)
        if self.title:
            name = f"{name} - {self.title}"
        if self.codes:
            name = f"{name} ({', '.join(self.codes)})"
        return name

    @property
    def is_full(self) -> bool:
        return bool(self.rows) and all(row.is_full for row in self.rows)

    @property
    def is_open(self) -> bool:
        return bool(self.rows) and any(not row.is_full for row in self.rows)

    @property
    def open_rows(self) -> list[SlotRow]:
        return [row for row in self.rows if not row.is_full]


def parse_tally(tally: str) -> tuple[int, int] | None:
    """Parse ``"37/40"`` into ``(37, 40)``; return None when unparseable."""
    match = TALLY_RE.match(str(tally))
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def _clean(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if pd.isna(value):
            return ""
        if value.is_integer():
            return str(int(value))
    return str(value).strip()


def load_available_subjects(path: str | Path | None = None) -> pd.DataFrame:
    """Load the OES available-subjects CSV with normalized, string columns."""
    csv_path = Path(path) if path is not None else Path(AVAILABLE_SUBJECTS_CSV)
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    df.columns = [column.strip().lower() for column in df.columns]
    for column in REQUIRED_COLUMNS:
        if column not in df.columns:
            df[column] = ""
    return df


def _slot_row(row) -> SlotRow | None:
    tally = parse_tally(_clean(row.get("tally")))
    if tally is None:
        return None
    enrolled, capacity = tally
    return SlotRow(
        schedule=_clean(row.get("schedule")),
        type=_clean(row.get("type")),
        room=_clean(row.get("room")),
        teacher=_clean(row.get("teacher")),
        enrolled=enrolled,
        capacity=capacity,
    )


def resolve_subjects(
    df: pd.DataFrame, selectors: list[str]
) -> tuple[list[SubjectSlots], list[str]]:
    """Resolve course_no or class-code selectors into grouped subjects.

    A class code can be reused across programs, so a code that matches several
    course numbers resolves to all of them. Returns ``(subjects, missing)``
    where ``missing`` contains selectors that matched no row.
    """
    course_lookup: dict[str, list[int]] = {}
    code_lookup: dict[str, list[int]] = {}
    for idx, row in df.iterrows():
        course_no = _clean(row.get("course_no"))
        code = _clean(row.get("code"))
        if course_no:
            course_lookup.setdefault(course_no.lower(), []).append(idx)
        if code:
            code_lookup.setdefault(code.lower(), []).append(idx)

    groups: dict[str, dict] = {}
    seen_rows: dict[str, set[int]] = {}
    missing: list[str] = []

    for selector in selectors:
        wanted = str(selector).strip()
        if not wanted:
            continue
        lookup_key = wanted.lower()
        indices = course_lookup.get(lookup_key)
        if not indices:
            indices = code_lookup.get(lookup_key)
        if not indices:
            missing.append(wanted)
            continue

        for idx in indices:
            row = df.loc[idx]
            course_no = _clean(row.get("course_no"))
            code = _clean(row.get("code"))
            key = course_no.lower() if course_no else f"code:{code.lower()}"
            if key not in groups:
                groups[key] = {
                    "course_no": course_no,
                    "codes": [],
                    "title": _clean(row.get("title")),
                    "dept": _clean(row.get("dept")),
                    "rows": [],
                }
                seen_rows[key] = set()
            if idx in seen_rows[key]:
                continue
            seen_rows[key].add(idx)

            group = groups[key]
            if code and code not in group["codes"]:
                group["codes"].append(code)
            slot_row = _slot_row(row)
            if slot_row is not None:
                group["rows"].append(slot_row)

    subjects = [
        SubjectSlots(
            key=key,
            course_no=group["course_no"],
            codes=group["codes"],
            title=group["title"],
            dept=group["dept"],
            rows=group["rows"],
        )
        for key, group in groups.items()
    ]
    return subjects, missing


def departments_for_selectors(df: pd.DataFrame, selectors: list[str]) -> list[str]:
    """Return the departments that the selected subjects belong to."""
    subjects, _ = resolve_subjects(df, selectors)
    return list(
        dict.fromkeys(subject.dept for subject in subjects if subject.dept)
    )


def subject_choices(df: pd.DataFrame) -> list[tuple[str, str]]:
    """Return ``(course_no_or_key, label)`` pairs for interactive selection."""
    choices: list[tuple[str, str]] = []
    seen: set[str] = set()
    for _, row in df.iterrows():
        course_no = _clean(row.get("course_no"))
        code = _clean(row.get("code"))
        key = course_no.lower() if course_no else f"code:{code.lower()}"
        if key in seen:
            continue
        seen.add(key)
        selector = course_no or code
        if not selector:
            continue
        title = _clean(row.get("title"))
        label = selector
        if title:
            label = f"{label} - {title}"
        if code and course_no:
            label = f"{label} ({code})"
        choices.append((selector, label))

    choices.sort(key=lambda item: item[1].lower())
    return choices


def evaluate_slots(
    subjects: list[SubjectSlots], previous_state: dict[str, str]
) -> tuple[dict[str, str], list[SubjectSlots]]:
    """Update notification state and return ``(new_state, newly_open)``.

    ``notified`` means the subject was already announced while open.
    ``full`` resets the subject, so the next open run announces it again.
    """
    new_state = dict(previous_state)
    newly_open: list[SubjectSlots] = []

    for subject in subjects:
        if not subject.rows:
            continue
        if subject.is_full:
            new_state[subject.key] = "full"
            continue

        if new_state.get(subject.key) != "notified":
            newly_open.append(subject)
        new_state[subject.key] = "notified"

    return new_state, newly_open


def _format_row(row: SlotRow) -> str:
    details = []
    if row.schedule:
        details.append(row.schedule)
    if row.type:
        details.append(f"[{row.type}]")
    if row.room:
        details.append(row.room)
    if row.teacher:
        details.append(row.teacher)
    prefix = " ".join(details)

    status = f"{row.enrolled}/{row.capacity}"
    if row.is_full:
        status = f"{status} (FULL)"
    else:
        status = f"{status} ({row.slots_left} slot(s) left)"
    return f"    {prefix}: {status}" if prefix else f"    {status}"


def format_subject_block(subject: SubjectSlots) -> str:
    """Format one subject and its offering rows for console/notification output."""
    lines = [f"{'OPEN' if subject.is_open else 'FULL'}: {subject.label}"]
    if subject.rows:
        lines.extend(_format_row(row) for row in subject.rows)
    else:
        lines.append("    Tally unavailable")
    return "\n".join(lines)


def format_report(subjects: list[SubjectSlots], missing: list[str]) -> str:
    open_subjects = [subject for subject in subjects if subject.is_open]
    full_subjects = [subject for subject in subjects if subject.is_full]
    unknown = [subject for subject in subjects if not subject.rows]

    lines = [
        "=== Slot Checker Report ===",
        (
            f"Checked {len(subjects)} subject(s): "
            f"{len(open_subjects)} open, {len(full_subjects)} full"
        ),
    ]

    if open_subjects:
        lines.append("")
        lines.extend(format_subject_block(subject) for subject in open_subjects)

    if full_subjects:
        lines.append("")
        lines.extend(format_subject_block(subject) for subject in full_subjects)

    if unknown:
        lines.append("")
        lines.extend(format_subject_block(subject) for subject in unknown)

    if missing:
        lines.append("")
        lines.append("Not found in available_subjects.csv:")
        lines.extend(f"    - {selector}" for selector in missing)

    return "\n".join(lines)


def parse_subject_selectors(values: list[str] | None) -> list[str]:
    """Split space/comma-separated ``--subjects`` values and deduplicate."""
    selectors: list[str] = []
    for value in values or []:
        for part in str(value).split(","):
            part = part.strip()
            if part and part not in selectors:
                selectors.append(part)
    return selectors


def _load_state() -> dict[str, str]:
    raw = get_stored_content(STATE_KEY)
    if not raw:
        return {}
    try:
        state = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(state, dict):
        return {}
    return {
        str(key): str(value) for key, value in state.items() if isinstance(value, str)
    }


def _store_state(state: dict[str, str]) -> None:
    store_content(
        STATE_KEY,
        json.dumps(state, indent=2, sort_keys=True),
    )


def run_slot_checker(
    selectors: list[str],
    avail_path: str | Path | None = None,
) -> bool:
    """Check the selected subjects and notify about newly opened slots."""
    if not selectors:
        print("No subjects to check. Pass one or more course numbers or class codes.")
        return False

    csv_path = (
        Path(avail_path) if avail_path is not None else Path(AVAILABLE_SUBJECTS_CSV)
    )
    if not csv_path.exists():
        print(
            f"Error: {csv_path} does not exist. "
            "Run 'myunc-scraper --oes-available' first to refresh OES tallies."
        )
        return False

    df = load_available_subjects(csv_path)
    subjects, missing = resolve_subjects(df, selectors)
    if not subjects:
        print("None of the requested subjects were found in available_subjects.csv.")
        if missing:
            print("Not found: " + ", ".join(missing))
        return False

    state, newly_open = evaluate_slots(subjects, _load_state())
    _store_state(state)

    print(format_report(subjects, missing))

    if newly_open:
        title = (
            f"Slot Available: {newly_open[0].course_no}"
            if len(newly_open) == 1
            else f"Slots Available: {len(newly_open)} subjects"
        )
        message = "Slot Checker found open slots!\n\n" + "\n\n".join(
            format_subject_block(subject) for subject in newly_open
        )
        send_notification(
            title=title,
            message=message,
            priority=5,
            markdown=False,
        )
    else:
        print("\nNo new open slots to notify.")

    return True
