"""Unit tests for block schedule parsing helpers."""

import unittest

import pandas as pd

from myunc_scraper.block_sched_gen import (
    DAY_NAMES,
    _dedupe_slots,
    parse_subject_position,
    short_semester,
    short_year,
    split_days,
)


class ParseSubjectPositionTests(unittest.TestCase):
    def test_reads_year_and_semester_from_code(self):
        cases = {
            "BCS221L": (2, 2),
            "BCS214L": (2, 1),
            "ACT224L": (2, 2),
            "BIT111L": (1, 1),
            "MATH111g": (1, 1),
            "EE3110g": (3, 1),
            "BSID213": (2, 1),
            "arch226g": (2, 2),
        }
        for code, expected in cases.items():
            with self.subTest(code=code):
                self.assertEqual(parse_subject_position(code), expected)

    def test_ignores_section_suffix(self):
        self.assertEqual(parse_subject_position("BCS221L-OCa"), (2, 2))

    def test_returns_none_when_semester_digit_is_not_1_or_2(self):
        # Summer codes use 0 as the semester digit and differ per program.
        codes = [
            "EE301g",
            "EE401g",
            "CE301g",
            "CE400g",
            "CE4018",
            "CpE2018",
            "CpE202g",
            "CpE301g",
            "CpE302g",
            "ECE301g",
            "BSID401",
        ]
        for code in codes:
            with self.subTest(code=code):
                self.assertIsNone(parse_subject_position(code))

    def test_returns_none_for_codes_without_a_position(self):
        codes = ["GEC-EM-OCa", "PATHFIT1", "NSTP1K", "RPH", "BIT-SPE2-OBa", "CDD7b-OTa", "", None]
        for code in codes:
            with self.subTest(code=code):
                self.assertIsNone(parse_subject_position(code))


class SplitDaysTests(unittest.TestCase):
    def test_single_days(self):
        for day in ["M", "T", "W", "F", "S"]:
            with self.subTest(day=day):
                self.assertEqual(split_days(day), [day])

    def test_two_letter_days(self):
        self.assertEqual(split_days("TH"), ["TH"])
        self.assertEqual(split_days("SN"), ["SN"])
        self.assertEqual(split_days("SU"), ["SN"])

    def test_day_combinations(self):
        cases = {
            "MWF": ["M", "W", "F"],
            "TTH": ["T", "TH"],
            "MTH": ["M", "TH"],
            "SNF": ["SN", "F"],
            "SN,B": ["SN"],
            "  MWF  ": ["M", "W", "F"],
            "": [],
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(split_days(value), expected)

    def test_sunday_name(self):
        self.assertEqual(DAY_NAMES["SN"], "Sunday")


class ShortPeriodTests(unittest.TestCase):
    def test_year_shorthand(self):
        cases = {
            "First Year": "1",
            "2nd Year": "2",
            "Third Year": "3",
            "4": "4",
            "Fifth Year": "5",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(short_year(value), expected)

    def test_semester_shorthand(self):
        cases = {
            "First Semester": "1",
            "2nd Semester": "2",
            "2": "2",
            "Summer": "3",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(short_semester(value), expected)

    def test_unknown_values_are_kept(self):
        self.assertEqual(short_year("Unknown"), "Unknown")
        self.assertEqual(short_semester("Unknown"), "Unknown")


class DedupeSlotsTests(unittest.TestCase):
    def _row(self, **overrides):
        row = {
            "code": "3016",
            "course_no": "BCS221L-OCa",
            "block": "BCS A",
            "title": "Database Management (Info Mgt) 2",
            "day": "F",
            "start": "05:30PM",
            "end": "08:30PM",
            "room": "JH-28",
            "teacher": "TEACHER",
            "start_hours": 17.5,
            "end_hours": 20.5,
        }
        row.update(overrides)
        return row

    def test_merges_duplicate_slots_and_combines_rooms(self):
        df = pd.DataFrame([
            self._row(room="JH-27", teacher="A"),
            self._row(room="JH-31", teacher="B"),
        ])
        result = _dedupe_slots(df)
        self.assertEqual(len(result), 1)
        self.assertEqual(result.iloc[0]["room"], "JH-27, JH-31")
        self.assertEqual(result.iloc[0]["teacher"], "A, B")

    def test_keeps_distinct_slots(self):
        df = pd.DataFrame([
            self._row(day="M"),
            self._row(day="F"),
        ])
        self.assertEqual(len(_dedupe_slots(df)), 2)

    def test_empty_dataframe(self):
        self.assertTrue(_dedupe_slots(pd.DataFrame()).empty)


if __name__ == "__main__":
    unittest.main()
