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


if __name__ == "__main__":
    unittest.main()
