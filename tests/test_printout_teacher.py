"""Unit tests for matching printout subjects to OES teachers."""

import unittest
from unittest.mock import patch

import pandas as pd

from myunc_scraper import printout_parser


def avail_df(rows):
    df = pd.DataFrame(
        rows,
        columns=["dept", "code", "course_no", "unit", "title", "schedule", "type", "room", "teacher", "tally"],
    )
    df.columns = [c.strip().lower() for c in df.columns]
    return df


class FindTeachersTests(unittest.TestCase):
    def test_matches_exact_course_no(self):
        df = avail_df(
            [
                ["SCIS", "3101", "BIT211L-OBb", "3", "DBMS", "06:30PM-08:30PM  M", "A", "VR5", "", "40/40"],
                ["SCIS", "3101", "BIT211L-OBb", "3", "DBMS", "11:00AM-02:00PM  S", "B", "JH-28", "DANILA, MARIA ARKA", "40/40"],
            ]
        )

        self.assertEqual(
            printout_parser.find_teachers(df, "BIT211L-OBb"), ["DANILA, MARIA ARKA"]
        )

    def test_falls_back_to_class_code_when_title_matches(self):
        df = avail_df(
            [["SCIS", "3042", "ACT213L-OAa", "4", "Object-Oriented Programming", "08:00AM-09:00AM  M", "A", "R", "DELA CRUZ, JUAN", "1/40"]]
        )

        self.assertEqual(
            printout_parser.find_teachers(
                df, "UNKNOWN-XX", code="3042", title="Object-Oriented Programming"
            ),
            ["DELA CRUZ, JUAN"],
        )

    def test_class_code_with_different_title_is_rejected(self):
        # Class codes get reused across periods, so a code-only match can point
        # at a completely different subject.
        df = avail_df(
            [["SCIS", "3042", "BIT122L-OBd", "3", "Intermediate Programming", "05:30PM-07:30PM TH", "A", "VR1", "DIMACULANGAN, MCLYN", "0/40"]]
        )

        self.assertEqual(
            printout_parser.find_teachers(
                df, "ACT213L-OAa", code="3042", title="Object-Oriented Programming"
            ),
            [],
        )

    def test_schedule_match_is_listed_first(self):
        df = avail_df(
            [
                ["SCIS", "1", "BIT212L-OBb", "3", "Web", "06:30PM-08:30PM  T", "A", "VR7", "TEACHER B", "1/40"],
                ["SCIS", "1", "BIT212L-OBb", "3", "Web", "02:00PM-05:00PM  S", "B", "JH-23", "TEACHER A", "1/40"],
            ]
        )

        teachers = printout_parser.find_teachers(
            df, "BIT212L-OBb", schedule_texts=["02:00PM-05:00PM S"]
        )

        self.assertEqual(teachers, ["TEACHER A", "TEACHER B"])

    def test_dedupes_repeated_teachers(self):
        df = avail_df(
            [
                ["SCIS", "1", "BIT212L-OBb", "3", "Web", "08:00AM-09:00AM  M", "A", "R1", "MARQUEZ, MARVIN", "1/40"],
                ["SCIS", "1", "BIT212L-OBb", "3", "Web", "10:00AM-11:00AM  W", "B", "R2", "MARQUEZ, MARVIN", "1/40"],
            ]
        )

        self.assertEqual(
            printout_parser.find_teachers(df, "BIT212L-OBb"), ["MARQUEZ, MARVIN"]
        )

    def test_no_match_returns_empty(self):
        df = avail_df([["SCIS", "1", "BIT212L-OBb", "3", "Web", "08:00AM-09:00AM  M", "A", "R", "X", "1/40"]])

        self.assertEqual(printout_parser.find_teachers(df, "NOPE-XX", code="9"), [])

    def test_missing_data_returns_empty(self):
        self.assertEqual(printout_parser.find_teachers(None, "BIT212L-OBb"), [])
        self.assertEqual(printout_parser.find_teachers(pd.DataFrame(), "BIT212L-OBb"), [])


class GenerateIcsDescriptionTests(unittest.TestCase):
    def setUp(self):
        self.parsed = {
            "metadata": {
                "name": "TEST STUDENT",
                "course": "BSIT",
                "level": "Second Year",
                "semester": "1st Sem",
                "sy": "2026-2027",
                "sy_start": 2026,
            },
            "subjects": [
                {
                    "code": "3101",
                    "course_no": "BIT211L-OBb",
                    "subject": "Database Management (Info Mgt) 1",
                    "units": "3",
                    "schedules": [{"schedule": "11:00AM-02:00PM S", "room": "JH-28"}],
                }
            ],
        }

    def _generate(self, tmp_path, df):
        with (
            patch.object(printout_parser, "load_available_subjects_df", return_value=df),
            patch.object(
                printout_parser,
                "get_semester_dates",
                return_value=(printout_parser.datetime.date(2026, 8, 5), printout_parser.datetime.date(2026, 12, 25)),
            ),
        ):
            return printout_parser.generate_ics_schedule(self.parsed, str(tmp_path))

    def test_teacher_replaces_units(self):
        import tempfile
        from pathlib import Path

        df = avail_df(
            [["SCIS", "3101", "BIT211L-OBb", "3", "DBMS", "11:00AM-02:00PM  S", "B", "JH-28", "DANILA, MARIA ARKA", "40/40"]]
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self._generate(Path(tmp) / "s.ics", df)
            content = Path(path).read_text()

        # Commas are escaped by the ICS serializer.
        self.assertIn("DESCRIPTION:Course No: BIT211L-OBb\\nTeacher: DANILA\\, MARIA ARKA", content)
        self.assertNotIn("Units", content)

    def test_units_kept_without_match(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            path = self._generate(Path(tmp) / "s.ics", None)
            content = Path(path).read_text()

        self.assertIn("DESCRIPTION:Course No: BIT211L-OBb\\nUnits: 3", content)


if __name__ == "__main__":
    unittest.main()
