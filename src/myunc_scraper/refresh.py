"""Optional OES available-subjects refresh for the tracker and slot checker.

When ``AUTO_REFRESH_OES`` is enabled, the departments to scan are inferred from
``available_subjects.csv`` (by looking up the selected subjects). If the cache
is unavailable, the normal ``--oes-available`` workflow runs, which prompts for
departments (or uses its default when non-interactive).
"""

from pathlib import Path

from .config import AVAILABLE_SUBJECTS_CSV, auto_refresh_oes
from .oes_scraper import (
    export_available_subjects_to_csv,
    scrape_oes_available_subjects,
)
from .slot_checker import departments_for_selectors, load_available_subjects
from .subject_tracker import get_required_subjects, matching_departments


def refresh_available_subjects(departments: list[str] | None = None) -> bool:
    """Scrape OES offerings and merge them into the available-subjects cache."""
    if departments:
        print(f"Refreshing OES available subjects for: {', '.join(departments)}")
    else:
        print("Refreshing OES available subjects (selecting departments)...")

    try:
        subjects = scrape_oes_available_subjects(departments=departments)
    except Exception as e:
        print(f"Warning: OES refresh failed: {e}")
        print("Continuing with the existing available-subjects cache.")
        return False

    if not subjects:
        print("Warning: OES refresh returned no subjects.")
        print("Continuing with the existing available-subjects cache.")
        return False

    try:
        path = export_available_subjects_to_csv(subjects)
    except Exception as e:
        print(f"Warning: could not save refreshed OES subjects: {e}")
        print("Continuing with the existing available-subjects cache.")
        return False

    if not path:
        print("Warning: could not save refreshed OES subjects.")
        print("Continuing with the existing available-subjects cache.")
        return False

    print(f"Refreshed OES available subjects: {path}")
    return True


def _departments_for_selectors(selectors: list[str]) -> list[str]:
    if not selectors or not Path(AVAILABLE_SUBJECTS_CSV).exists():
        return []
    try:
        df = load_available_subjects()
    except Exception as e:
        print(f"Warning: could not read available-subjects cache: {e}")
        return []
    return departments_for_selectors(df, selectors)


def _departments_for_period(
    prospectus_path: str, year_level: str, semester: str
) -> list[str]:
    if not Path(AVAILABLE_SUBJECTS_CSV).exists():
        return []
    try:
        required = get_required_subjects(prospectus_path, year_level, semester)
        avail_df = load_available_subjects()
    except Exception as e:
        print(f"Warning: could not infer OES departments from the cache: {e}")
        return []
    return matching_departments(required, avail_df)


def refresh_for_slot_checker(selectors: list[str]) -> bool:
    """Refresh only the departments of the selected subjects when possible."""
    if not auto_refresh_oes():
        return False
    departments = _departments_for_selectors(selectors)
    return refresh_available_subjects(departments or None)


def refresh_for_subject_tracker(
    prospectus_path: str, year_level: str, semester: str
) -> bool:
    """Refresh only the departments of the prospectus period when possible."""
    if not auto_refresh_oes():
        return False
    departments = _departments_for_period(prospectus_path, year_level, semester)
    return refresh_available_subjects(departments or None)
