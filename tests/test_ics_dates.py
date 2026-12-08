"""Unit tests for semester date parsing from OES announcements."""

import unittest
from datetime import date

from myunc_scraper.ics_gen import (
    get_semester_dates,
    parse_start_date_from_announcement,
    semester_number,
)

# Text as shown in the OES News/Announcements tab (inner_text of #nav-anncment).
SECOND_SEM_ANNOUNCEMENT = """Date posted:
11/16/2026
ENROLLMENT TIMELINE
2nd SEMESTER 2026-2027
 Early Enrollment (for Readmits and New Students)            : Nov 16, 2026
 Regular Enrollment                                          : Nov 26, 2026 - Dec 8, 2026
 1st Day of Classes                                          : Dec 9, 2026"""

FIRST_SEM_ANNOUNCEMENT = """Date posted:
07/10/2026
ENROLLMENT TIMELINE
1st SEMESTER 2026-2027
 Early Enrollment                                            : Jul 10, 2026
 Regular Enrollment                                          : Jul 20, 2026 - Aug 3, 2026
 1st Day of Classes                                          : Aug 5, 2026"""

BOTH_SEMESTERS = FIRST_SEM_ANNOUNCEMENT + "\n\n" + SECOND_SEM_ANNOUNCEMENT


class SemesterNumberTests(unittest.TestCase):
    def test_labels(self):
        cases = {
            "1st Sem": 1,
            "First Semester": 1,
            "2nd Sem": 2,
            "Second Semester": 2,
            "Summer": 3,
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(semester_number(value), expected)


class ParseStartDateTests(unittest.TestCase):
    def test_parses_second_semester(self):
        self.assertEqual(
            parse_start_date_from_announcement(SECOND_SEM_ANNOUNCEMENT, "2nd Sem", 2027),
            date(2026, 12, 9),
        )

    def test_parses_first_semester(self):
        self.assertEqual(
            parse_start_date_from_announcement(FIRST_SEM_ANNOUNCEMENT, "1st Sem", 2026),
            date(2026, 8, 5),
        )

    def test_picks_the_matching_section(self):
        self.assertEqual(
            parse_start_date_from_announcement(BOTH_SEMESTERS, "1st Sem", 2026),
            date(2026, 8, 5),
        )
        self.assertEqual(
            parse_start_date_from_announcement(BOTH_SEMESTERS, "2nd Sem", 2027),
            date(2026, 12, 9),
        )

    def test_missing_semester_section_returns_none(self):
        self.assertIsNone(
            parse_start_date_from_announcement(SECOND_SEM_ANNOUNCEMENT, "1st Sem", 2026)
        )

    def test_uses_only_date_without_headings(self):
        text = "Announcement\n1st Day of Classes : Aug 5, 2026"
        self.assertEqual(
            parse_start_date_from_announcement(text, "2nd Sem", 2027),
            date(2026, 8, 5),
        )

    def test_default_year_when_date_has_none(self):
        text = "2nd SEMESTER\n1st Day of Classes : Jan 5"
        self.assertEqual(
            parse_start_date_from_announcement(text, "2nd Sem", 2027),
            date(2027, 1, 5),
        )

    def test_html_markup_is_stripped(self):
        text = (
            "<h4>ENROLLMENT TIMELINE</h4><strong>2nd SEMESTER 2026-2027</strong>"
            "<pre>Regular Enrollment : Nov 26, 2026 - Dec 8, 2026<br/>"
            "1st Day of Classes : Dec 9, 2026</pre>"
        )
        self.assertEqual(
            parse_start_date_from_announcement(text, "2nd Sem", 2027),
            date(2026, 12, 9),
        )


class GetSemesterDatesFallbackTests(unittest.TestCase):
    def test_first_semester_fallback(self):
        self.assertEqual(
            get_semester_dates(2025, "1st Sem"),
            (date(2025, 8, 1), date(2025, 12, 25)),
        )

    def test_second_semester_fallback(self):
        self.assertEqual(
            get_semester_dates(2025, "2nd Sem"),
            (date(2026, 1, 1), date(2026, 5, 29)),
        )

    def test_summer_fallback(self):
        self.assertEqual(
            get_semester_dates(2025, "Summer"),
            (date(2026, 6, 1), date(2026, 7, 31)),
        )


if __name__ == "__main__":
    unittest.main()
