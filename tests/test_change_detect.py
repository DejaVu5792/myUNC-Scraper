"""Unit tests for transcript grade change detection."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from myunc_scraper import change_detect


def transcript_html(semesters: dict) -> str:
    """Build a minimal transcript page with semester labels and grade tables."""
    parts = []
    for semester, rows in semesters.items():
        body = "".join(
            "<tr>"
            f"<td>{index}</td><td>{code}</td><td>{title}</td>"
            f"<td>{mg}</td><td>{fg}</td><td>{credits}</td>"
            "</tr>"
            for index, (code, title, mg, fg, credits) in enumerate(rows, 1)
        )
        parts.append(
            f"<span>{semester}</span>"
            "<table>"
            "<tr><th>#</th><th>Code</th><th>Title</th>"
            "<th>MG</th><th>FG</th><th>Credits</th></tr>"
            f"{body}"
            "</table>"
        )
    return "".join(parts)


FIRST_SEM = "1st Sem. S/Y 2025-2026"
SECOND_SEM = "2nd Sem. S/Y 2025-2026"


class GradesChangeDetectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data_dir = Path(self.tmp.name)
        patcher = patch.object(change_detect, "DATA_DIR", self.data_dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_first_run_stores_full_baseline(self):
        html = transcript_html({FIRST_SEM: [("BCS111L", "Intro", "1.0", "", "3")]})

        self.assertTrue(change_detect.is_first_run_grades("transcript_grades"))
        changed, message = change_detect.generate_diff_grades("transcript_grades", html)

        self.assertFalse(changed)
        self.assertEqual(message, "")
        self.assertFalse(change_detect.is_first_run_grades("transcript_grades"))
        stored = change_detect.get_stored_content("transcript_grades")
        self.assertIn(FIRST_SEM, stored)
        self.assertIn("<span>", stored)

    def test_grades_do_not_write_hash_files(self):
        html = transcript_html({FIRST_SEM: [("BCS111L", "Intro", "1.0", "", "3")]})

        change_detect.generate_diff_grades("transcript_grades", html)

        self.assertTrue((self.data_dir / "transcript_grades.content").exists())
        self.assertFalse((self.data_dir / "transcript_grades.hash").exists())
        self.assertEqual(list(self.data_dir.glob("transcript_grades_*.hash")), [])

    def test_identical_second_run_is_clean(self):
        html = transcript_html({FIRST_SEM: [("BCS111L", "Intro", "1.0", "", "3")]})
        change_detect.generate_diff_grades("transcript_grades", html)

        changed, message = change_detect.generate_diff_grades("transcript_grades", html)

        self.assertFalse(changed)
        self.assertEqual(message, "")

    def test_changed_grade_is_detected(self):
        baseline = transcript_html({FIRST_SEM: [("BCS111L", "Intro", "1.0", "", "3")]})
        change_detect.generate_diff_grades("transcript_grades", baseline)
        updated = transcript_html({FIRST_SEM: [("BCS111L", "Intro", "1.0", "1.5", "3")]})

        changed, message = change_detect.generate_diff_grades("transcript_grades", updated)

        self.assertTrue(changed)
        self.assertIn("Intro", message)
        self.assertIn("1.5", message)

    def test_added_semester_is_detected(self):
        change_detect.generate_diff_grades(
            "transcript_grades",
            transcript_html({FIRST_SEM: [("BCS111L", "Intro", "1.0", "", "3")]}),
        )
        both = transcript_html(
            {
                FIRST_SEM: [("BCS111L", "Intro", "1.0", "", "3")],
                SECOND_SEM: [("BCS121L", "Programming", "1.2", "", "3")],
            }
        )

        changed, message = change_detect.generate_diff_grades("transcript_grades", both)

        self.assertTrue(changed)
        self.assertIn(SECOND_SEM, message)
        self.assertIn("Programming", message)

    def test_legacy_clean_baseline_refreshes_silently(self):
        html = transcript_html({FIRST_SEM: [("BCS111L", "Intro", "1.0", "", "3")]})
        # Older versions stored only the tables, without the semester labels.
        change_detect.store_content(
            "transcript_grades", change_detect.extract_grades_table(html)
        )

        changed, message = change_detect.generate_diff_grades("transcript_grades", html)

        self.assertFalse(changed)
        self.assertEqual(message, "")
        self.assertIn("<span>", change_detect.get_stored_content("transcript_grades"))

        updated = transcript_html({FIRST_SEM: [("BCS111L", "Intro", "1.0", "1.5", "3")]})
        changed, message = change_detect.generate_diff_grades("transcript_grades", updated)

        self.assertTrue(changed)
        self.assertIn("1.5", message)

    def test_evaluation_first_run_still_uses_hash(self):
        self.assertTrue(change_detect.is_first_run("evaluation_first_year"))

        change_detect.commit_update("evaluation_first_year", "<html></html>")

        self.assertFalse(change_detect.is_first_run("evaluation_first_year"))


def evaluation_html(rows: list[tuple]) -> str:
    """Build an evaluation page with one grade table.

    Each row is (code, title, grade, units, remarks).
    """
    body = "".join(
        '<tr class="tr-show">'
        f'<td class="td_size2">{code}</td>'
        f'<td class="td_size3">{title}</td>'
        f'<td class="td_size1 td-center">{grade}</td>'
        f'<td class="td_size1 td-center">{units}</td>'
        f'<td class="td_size1 td-center">{remarks}</td>'
        '<td class="td_size5"></td>'
        "</tr>"
        for code, title, grade, units, remarks in rows
    )
    return (
        "<html><body><table>"
        "<tr><th>Subject</th><th>Description</th><th>Grade</th>"
        "<th>Unit</th><th>Rem</th><th></th></tr>"
        f"{body}"
        "</table></body></html>"
    )


BASE_ROWS = [
    ("BIT211L", "Database Management 1", "", "3", "N"),
    ("BIT212L", "Web Development 1", "1.50", "3", "P"),
]


class EvaluationDiffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data_dir = Path(self.tmp.name)
        patcher = patch.object(change_detect, "DATA_DIR", self.data_dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _store(self, rows):
        change_detect.store_content("evaluation_second_year", evaluation_html(rows))

    def test_extracts_subject_rows(self):
        subjects = change_detect.extract_evaluation_subjects(evaluation_html(BASE_ROWS))

        self.assertEqual(
            subjects["BIT211L"],
            {
                "title": "Database Management 1",
                "grade": "",
                "units": "3",
                "remarks": "N",
            },
        )
        self.assertEqual(len(subjects), 2)

    def test_changed_grade_and_remarks(self):
        self._store(BASE_ROWS)
        updated = [BASE_ROWS[0], ("BIT212L", "Web Development 1", "1.75", "3", "P")]

        message = change_detect.generate_diff_evaluation(
            "evaluation_second_year", evaluation_html(updated)
        )

        self.assertIn("**Changed**", message)
        self.assertIn("Web Development 1 (BIT212L)", message)
        self.assertIn("1.50 → **1.75**", message)

    def test_new_subject(self):
        self._store(BASE_ROWS)
        updated = BASE_ROWS + [("BIT213L", "Object-Oriented Programming", "1.00", "4", "P")]

        message = change_detect.generate_diff_evaluation(
            "evaluation_second_year", evaluation_html(updated)
        )

        self.assertIn("**New Subjects**", message)
        self.assertIn("Object-Oriented Programming (BIT213L): **1.00** P", message)

    def test_removed_subject(self):
        self._store(BASE_ROWS)

        message = change_detect.generate_diff_evaluation(
            "evaluation_second_year", evaluation_html(BASE_ROWS[:1])
        )

        self.assertIn("**Removed Subjects**", message)
        self.assertIn("Web Development 1 (BIT212L)", message)

    def test_no_grade_changes_is_reported_plainly(self):
        self._store(BASE_ROWS)

        message = change_detect.generate_diff_evaluation(
            "evaluation_second_year", evaluation_html(BASE_ROWS)
        )

        self.assertEqual(message, "Evaluation page changed, but no subject grades changed.")

    def test_first_run_has_no_diff(self):
        message = change_detect.generate_diff_evaluation(
            "evaluation_second_year", evaluation_html(BASE_ROWS)
        )

        self.assertEqual(message, "No previous content to compare.")

    def test_missing_tables_is_reported(self):
        self._store(BASE_ROWS)

        message = change_detect.generate_diff_evaluation(
            "evaluation_second_year", "<html><body>no tables</body></html>"
        )

        self.assertIn("**Removed Subjects**", message)


if __name__ == "__main__":
    unittest.main()
