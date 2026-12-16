"""Unit tests for prospectus matching used by the subject tracker."""

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from myunc_scraper import subject_tracker


def prospectus_df():
    return pd.DataFrame(
        [
            ["1st Year", "1st Semester", "BIT111", "Introduction to Computing"],
            ["2nd Year", "2nd Semester", "BIT221L", "Database Management (Info Mgt) 2"],
            ["2nd Year", "2nd Semester", "GEC-EM", "The Entrepreneurial Mind"],
            ["2nd Year", "1st Semester", "BIT211L", "Networking 1"],
        ],
        columns=["year level", "semester", "subject id", "subject description"],
    )


def avail_df():
    return pd.DataFrame(
        [
            ["SCIS", "3052", "BIT221L-OBa", "3", "Database Management (Info Mgt) 2", "06:00PM-08:00PM W", "A", "JH-22", "", "37/40"],
            ["SSNS", "1010", "GEC-EM-PJa", "3", "The Entrepreneurial Mind", "08:00AM-09:00AM M", "A", "R", "", "10/40"],
            ["SCIS", "3050", "BIT211L-OBa", "3", "Networking and Communications 1", "08:00AM-09:00AM M", "A", "R", "", "40/40"],
        ],
        columns=[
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
        ],
    )


class GetRequiredSubjectsTests(unittest.TestCase):
    def test_filters_and_normalizes_the_period(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prospectus.csv"
            prospectus_df().to_csv(path, index=False)

            required = subject_tracker.get_required_subjects(
                str(path), "Second Year", "2nd Semester"
            )

        self.assertEqual(
            [subject["subject id"] for subject in required],
            ["BIT221L", "GEC-EM"],
        )

    def test_unknown_period_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prospectus.csv"
            prospectus_df().to_csv(path, index=False)

            required = subject_tracker.get_required_subjects(
                str(path), "4th Year", "2nd Semester"
            )

        self.assertEqual(required, [])


class MatchingDepartmentTests(unittest.TestCase):
    def test_matches_by_title_and_course_no_prefix(self):
        required = [
            {"subject id": "BIT221L", "subject description": "Database Management (Info Mgt) 2"},
            {"subject id": "GEC-EM", "subject description": "The Entrepreneurial Mind"},
            {"subject id": "BIT211L", "subject description": "Networking 1"},
        ]

        self.assertEqual(
            subject_tracker.matching_departments(required, avail_df()),
            ["SCIS", "SSNS"],
        )

    def test_unmatched_subjects_are_skipped(self):
        required = [
            {"subject id": "NOPE", "subject description": "Missing Subject"},
        ]

        self.assertEqual(
            subject_tracker.matching_departments(required, avail_df()), []
        )


if __name__ == "__main__":
    unittest.main()
