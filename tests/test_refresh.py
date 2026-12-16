"""Unit tests for the optional OES auto-refresh."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from myunc_scraper import refresh
from myunc_scraper.config import auto_refresh_oes


class AutoRefreshOptionTests(unittest.TestCase):
    def test_enabled_values(self):
        for value in ("1", "true", "yes", "on", " TRUE "):
            with self.subTest(value=value), patch.dict(
                os.environ, {"AUTO_REFRESH_OES": value}
            ):
                self.assertTrue(auto_refresh_oes())

    def test_disabled_values(self):
        for value in ("false", "0", "no", ""):
            with self.subTest(value=value), patch.dict(
                os.environ, {"AUTO_REFRESH_OES": value}
            ):
                self.assertFalse(auto_refresh_oes())


class RefreshAvailableSubjectsTests(unittest.TestCase):
    def test_scrapes_then_exports(self):
        rows = [{"course_no": "BIT221L-OBa"}]
        with (
            patch.object(
                refresh,
                "scrape_oes_available_subjects",
                return_value=rows,
            ) as scrape,
            patch.object(
                refresh,
                "export_available_subjects_to_csv",
                return_value="/tmp/available_subjects.csv",
            ) as export,
        ):
            result = refresh.refresh_available_subjects(["SCIS"])

        self.assertTrue(result)
        scrape.assert_called_once_with(departments=["SCIS"])
        export.assert_called_once_with(rows)

    def test_no_scraped_rows_returns_false(self):
        with (
            patch.object(
                refresh, "scrape_oes_available_subjects", return_value=[]
            ),
            patch.object(refresh, "export_available_subjects_to_csv") as export,
        ):
            result = refresh.refresh_available_subjects(["SCIS"])

        self.assertFalse(result)
        export.assert_not_called()

    def test_scrape_error_returns_false(self):
        with patch.object(
            refresh,
            "scrape_oes_available_subjects",
            side_effect=RuntimeError("browser failed"),
        ):
            self.assertFalse(refresh.refresh_available_subjects(["SCIS"]))

    def test_export_error_returns_false(self):
        with (
            patch.object(
                refresh,
                "scrape_oes_available_subjects",
                return_value=[{"course_no": "X"}],
            ),
            patch.object(
                refresh,
                "export_available_subjects_to_csv",
                side_effect=OSError("disk full"),
            ),
        ):
            self.assertFalse(refresh.refresh_available_subjects(["SCIS"]))


class RefreshForSlotCheckerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "available_subjects.csv"
        self.cache.write_text("course_no\nBIT221L-OBa\n")

    def test_infers_departments_from_the_cache(self):
        with (
            patch.object(refresh, "auto_refresh_oes", return_value=True),
            patch.object(refresh, "AVAILABLE_SUBJECTS_CSV", self.cache),
            patch.object(
                refresh, "load_available_subjects", return_value=object()
            ),
            patch.object(
                refresh,
                "departments_for_selectors",
                return_value=["SCIS", "SSNS"],
            ),
            patch.object(
                refresh, "refresh_available_subjects", return_value=True
            ) as refresh_mock,
        ):
            result = refresh.refresh_for_slot_checker(["BIT221L-OBa"])

        self.assertTrue(result)
        refresh_mock.assert_called_once_with(["SCIS", "SSNS"])

    def test_missing_cache_uses_the_normal_workflow(self):
        missing = Path(self.tmp.name) / "missing.csv"
        with (
            patch.object(refresh, "auto_refresh_oes", return_value=True),
            patch.object(refresh, "AVAILABLE_SUBJECTS_CSV", missing),
            patch.object(
                refresh, "refresh_available_subjects", return_value=False
            ) as refresh_mock,
        ):
            result = refresh.refresh_for_slot_checker(["BIT221L-OBa"])

        self.assertFalse(result)
        refresh_mock.assert_called_once_with(None)

    def test_disabled_option_does_nothing(self):
        with (
            patch.object(refresh, "auto_refresh_oes", return_value=False),
            patch.object(refresh, "refresh_available_subjects") as refresh_mock,
        ):
            result = refresh.refresh_for_slot_checker(["BIT221L-OBa"])

        self.assertFalse(result)
        refresh_mock.assert_not_called()


class RefreshForSubjectTrackerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "available_subjects.csv"
        self.cache.write_text("course_no\nBIT221L-OBa\n")

    def test_infers_departments_from_the_period(self):
        required = [{"subject id": "BIT221L", "subject description": "DBMS 2"}]
        with (
            patch.object(refresh, "auto_refresh_oes", return_value=True),
            patch.object(refresh, "AVAILABLE_SUBJECTS_CSV", self.cache),
            patch.object(
                refresh, "get_required_subjects", return_value=required
            ),
            patch.object(
                refresh, "load_available_subjects", return_value=object()
            ),
            patch.object(
                refresh, "matching_departments", return_value=["SCIS"]
            ),
            patch.object(
                refresh, "refresh_available_subjects", return_value=True
            ) as refresh_mock,
        ):
            result = refresh.refresh_for_subject_tracker(
                "prospectus/it_prospectus.csv", "2", "2"
            )

        self.assertTrue(result)
        refresh_mock.assert_called_once_with(["SCIS"])

    def test_missing_cache_uses_the_normal_workflow(self):
        missing = Path(self.tmp.name) / "missing.csv"
        with (
            patch.object(refresh, "auto_refresh_oes", return_value=True),
            patch.object(refresh, "AVAILABLE_SUBJECTS_CSV", missing),
            patch.object(
                refresh, "refresh_available_subjects", return_value=False
            ) as refresh_mock,
        ):
            result = refresh.refresh_for_subject_tracker(
                "prospectus/it_prospectus.csv", "2", "2"
            )

        self.assertFalse(result)
        refresh_mock.assert_called_once_with(None)


if __name__ == "__main__":
    unittest.main()
