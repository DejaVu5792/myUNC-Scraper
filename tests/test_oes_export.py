"""Unit tests for exporting available subjects to CSV."""

import contextlib
import csv
import io
import tempfile
import unittest
from pathlib import Path

from myunc_scraper.oes_scraper import export_available_subjects_to_csv

KEYS = ["dept", "code", "course_no", "unit", "title", "schedule", "type", "room", "teacher", "tally"]


def subject(**overrides):
    row = {
        "dept": "D1",
        "code": "100",
        "course_no": "ABC111-Xa",
        "unit": "3",
        "title": "Old Title",
        "schedule": "08:00AM-09:00AM  M",
        "type": "A",
        "room": "R1",
        "teacher": "T1",
        "tally": "1/40",
    }
    row.update(overrides)
    return row


class ExportAvailableSubjectsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "available_subjects.csv")

    def tearDown(self):
        self.tmp.cleanup()

    def write_existing(self, rows):
        with open(self.path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=KEYS)
            writer.writeheader()
            writer.writerows(rows)

    def export(self, subjects):
        with contextlib.redirect_stdout(io.StringIO()):
            export_available_subjects_to_csv(subjects, output_path=self.path)

    def read_rows(self):
        with open(self.path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def test_replaces_stale_rows_for_rescraped_code(self):
        self.write_existing([subject(), subject(schedule="09:00AM-10:00AM  W")])
        self.export([subject(title="New Title", schedule="01:00PM-02:00PM  F", room="R9")])

        rows = self.read_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "New Title")
        self.assertEqual(rows[0]["schedule"], "01:00PM-02:00PM  F")
        self.assertEqual(rows[0]["room"], "R9")

    def test_keeps_rows_for_codes_not_in_scrape(self):
        self.write_existing([subject(code="300", title="Untouched")])
        self.export([subject(code="100")])

        codes = {row["code"] for row in self.read_rows()}
        self.assertEqual(codes, {"100", "300"})

    def test_updates_fields_for_matching_slot(self):
        self.write_existing([subject(tally="1/40")])
        self.export([subject(tally="5/40")])

        rows = self.read_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["tally"], "5/40")


if __name__ == "__main__":
    unittest.main()
