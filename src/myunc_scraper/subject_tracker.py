import json
import os

import pandas as pd

from .block_sched_gen import normalize_semester, normalize_year, titles_match
from .change_detect import get_stored_content, store_content
from .config import AVAILABLE_SUBJECTS_CSV, load_env
from .notify import send_notification

load_env()


def _text(value) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip()


def get_required_subjects(prospectus_path, year_level, semester) -> list[dict]:
    """Return the prospectus subjects for a year level and semester."""
    prop_df = pd.read_csv(prospectus_path)

    # Filter prospectus for the specified period (normalized to avoid mismatch)
    period_prop = prop_df[
        (prop_df['year level'].apply(normalize_year) == normalize_year(year_level))
        & (prop_df['semester'].apply(normalize_semester) == normalize_semester(semester))
    ]
    return period_prop[['subject id', 'subject description']].to_dict('records')


def find_matching_row(required, avail_df):
    """Return the first available-subjects row matching a prospectus subject."""
    desc = _text(required.get('subject description'))
    subj_id = _text(required.get('subject id'))

    for _, row in avail_df.iterrows():
        title = _text(row.get('title'))
        course_no = _text(row.get('course_no'))
        if titles_match(desc, title) or (subj_id and course_no.startswith(subj_id)):
            return row
    return None


def matching_departments(required_subjects, avail_df) -> list[str]:
    """Return the departments that the prospectus subjects appear in."""
    depts = []
    for req in required_subjects:
        row = find_matching_row(req, avail_df)
        if row is None:
            continue
        dept = _text(row.get('dept'))
        if dept and dept not in depts:
            depts.append(dept)
    return depts


def track_subjects_for_period(year_level, semester, prospectus_path, avail_path=None):
    if avail_path is None:
        avail_path = str(AVAILABLE_SUBJECTS_CSV)
    if not os.path.exists(avail_path):
        print(f"Error: {avail_path} does not exist. Please export OES available subjects to CSV first.")
        return False
        
    avail_df = pd.read_csv(avail_path)
    required_subjects = get_required_subjects(prospectus_path, year_level, semester)

    if not required_subjects:
        print(f"No subjects found in prospectus for {year_level} - {semester}.")
        return False

    tracker_key = f"tracker_{os.path.basename(prospectus_path)}_{year_level}_{semester}".replace(' ', '_').replace('.csv', '')
    old_available_str = get_stored_content(tracker_key)
    old_available = json.loads(old_available_str) if old_available_str else []
    
    unavailable = []
    available_reqs = []
    available_subjects = []
    newly_available = []
    
    print(f"\nTracking subjects for {year_level} - {semester}...")
    
    for req in required_subjects:
        subj_id = _text(req.get('subject id'))

        # Match by title, or by subject id against the course_no prefix.
        if find_matching_row(req, avail_df) is not None:
            available_reqs.append(req)
            available_subjects.append(subj_id)
            if old_available_str is not None and subj_id not in old_available:
                newly_available.append(req)
        else:
            unavailable.append(req)
            
    # Save the new baseline
    store_content(tracker_key, json.dumps(available_subjects))
    
    total_required = len(required_subjects)
    unavailable_count = len(unavailable)
    
    print("\n=== Subject Tracker Report ===")
    print(f"Total required subjects: {total_required}")
    print(f"Available: {len(available_reqs)}")
    print(f"Not yet available: {unavailable_count}")
    
    msg_lines = [
        f"Subject Tracker Report for {os.path.basename(prospectus_path)}",
        f"Period: {year_level} - {semester}",
        f"Total required: {total_required}",
        f"Available: {len(available_reqs)}",
        f"Not yet available: {unavailable_count}"
    ]
    
    if available_reqs:
        print("\nAvailable subjects:")
        msg_lines.append("\nAvailable subjects:")
        for a in available_reqs:
            line = f"~ {a['subject id']}: {a['subject description']}"
            print(line)
            msg_lines.append(line)
    
    if newly_available:
        print("\nNewly available subjects!")
        msg_lines.append("\nNewly available subjects!")
        for u in newly_available:
            line = f"+ {u['subject id']}: {u['subject description']}"
            print(line)
            msg_lines.append(line)

    if unavailable_count > 0:
        print("\nSubjects not yet available:")
        msg_lines.append("\nSubjects not yet available:")
        for u in unavailable:
            line = f"- {u['subject id']}: {u['subject description']}"
            print(line)
            msg_lines.append(line)
            
    report_message = "\n".join(msg_lines)
    
    priority = 3
    if newly_available:
        priority = 5
        title_prefix = "Newly Available Subjects!"
    else:
        title_prefix = "Subject Tracker"
    
    send_notification(
        title=f"{title_prefix}: {unavailable_count} subjects missing",
        message=report_message,
        priority=priority,
        markdown=False
    )
    
    return True
