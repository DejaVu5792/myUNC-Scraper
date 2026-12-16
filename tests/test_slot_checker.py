"""Unit tests for the OES slot checker."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from myunc_scraper import slot_checker

COLUMNS = [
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
]


def avail_df(rows):
    df = pd.DataFrame(rows, columns=COLUMNS)
    df.columns = [column.strip().lower() for column in df.columns]
    return df


def open_rows():
    return [
        ["SCIS", "3052", "BIT221L-OBa", "3", "DBMS 2", "06:00PM-08:00PM W", "A", "JH-22", "DE GUZMAN, JAKE", "37/40"],
        ["SCIS", "3052", "BIT221L-OBa", "3", "DBMS 2", "11:00AM-02:00PM S", "B", "JH-28", "DANILA, MARIA ARKA", "38/40"],
    ]


def full_rows():
    return [
        ["SCIS", "3056", "BIT222L-OBa", "3", "Web Development 2", "08:30AM-10:30AM W", "A", "JH-32", "CASIMERO, DANNY BOY", "40/40"],
        ["SCIS", "3056", "BIT222L-OBa", "3", "Web Development 2", "08:00AM-11:00AM M", "B", "JH-23", "", "40/40"],
    ]


class ParseTallyTests(unittest.TestCase):
    def test_parses_enrolled_and_capacity(self):
        self.assertEqual(slot_checker.parse_tally("37/40"), (37, 40))

    def test_parses_with_whitespace(self):
        self.assertEqual(slot_checker.parse_tally(" 0 / 40 "), (0, 40))

    def test_rejects_unparseable_values(self):
        for value in ("", "(1)", "abc", "40"):
            self.assertIsNone(slot_checker.parse_tally(value))


class ResolveSubjectsTests(unittest.TestCase):
    def setUp(self):
        self.df = avail_df(open_rows() + full_rows())

    def test_resolves_by_course_no(self):
        subjects, missing = slot_checker.resolve_subjects(self.df, ["BIT221L-OBa"])

        self.assertEqual(missing, [])
        self.assertEqual(len(subjects), 1)
        self.assertEqual(subjects[0].course_no, "BIT221L-OBa")
        self.assertEqual(len(subjects[0].rows), 2)
        self.assertEqual(subjects[0].codes, ["3052"])

    def test_resolves_by_class_code(self):
        subjects, missing = slot_checker.resolve_subjects(self.df, ["3056"])

        self.assertEqual(missing, [])
        self.assertEqual(len(subjects), 1)
        self.assertEqual(subjects[0].course_no, "BIT222L-OBa")
        self.assertTrue(subjects[0].is_full)

    def test_course_no_and_matching_code_are_deduplicated(self):
        subjects, _ = slot_checker.resolve_subjects(
            self.df, ["BIT221L-OBa", "3052"]
        )

        self.assertEqual(len(subjects), 1)
        self.assertEqual(len(subjects[0].rows), 2)

    def test_reports_missing_selectors(self):
        subjects, missing = slot_checker.resolve_subjects(self.df, ["NOPE-123"])

        self.assertEqual(subjects, [])
        self.assertEqual(missing, ["NOPE-123"])

    def test_reused_class_code_resolves_to_every_course(self):
        df = avail_df(
            [
                ["CAS", "1005", "NSTP2K-NQa", "3", "NSTP 2", "07:00AM-11:00AM SN", "A", "SC-101", "", "1/40"],
                ["CAS", "1005", "PSY2-NQa", "3", "Psych Stats", "02:30PM-05:30PM TTH", "B", "AMS314", "", "40/40"],
            ]
        )

        subjects, missing = slot_checker.resolve_subjects(df, ["1005"])

        self.assertEqual(missing, [])
        self.assertEqual(
            {subject.course_no for subject in subjects},
            {"NSTP2K-NQa", "PSY2-NQa"},
        )


class SubjectStateTests(unittest.TestCase):
    def test_one_open_row_keeps_subject_open(self):
        df = avail_df(
            [
                ["SCIS", "1", "BIT221L-OBa", "3", "DBMS 2", "06:00PM-08:00PM W", "A", "JH-22", "", "40/40"],
                ["SCIS", "1", "BIT221L-OBa", "3", "DBMS 2", "11:00AM-02:00PM S", "B", "JH-28", "", "39/40"],
            ]
        )
        subject = slot_checker.resolve_subjects(df, ["BIT221L-OBa"])[0][0]

        self.assertFalse(subject.is_full)
        self.assertTrue(subject.is_open)
        self.assertEqual(len(subject.open_rows), 1)

    def test_all_rows_full_makes_subject_full(self):
        subject = slot_checker.resolve_subjects(
            avail_df(full_rows()), ["BIT222L-OBa"]
        )[0][0]

        self.assertTrue(subject.is_full)
        self.assertFalse(subject.is_open)

    def test_subject_without_tally_is_unknown(self):
        df = avail_df(
            [["SCIS", "1", "X1-OBa", "3", "Unknown", "08:00AM-09:00AM M", "A", "R", "", ""]]
        )
        subject = slot_checker.resolve_subjects(df, ["X1-OBa"])[0][0]

        self.assertEqual(subject.rows, [])
        self.assertFalse(subject.is_full)
        self.assertFalse(subject.is_open)


class EvaluateSlotsTests(unittest.TestCase):
    def setUp(self):
        self.open_subject = slot_checker.resolve_subjects(
            avail_df(open_rows()), ["BIT221L-OBa"]
        )[0][0]
        self.full_subject = slot_checker.resolve_subjects(
            avail_df(full_rows()), ["BIT222L-OBa"]
        )[0][0]

    def test_first_open_run_notifies(self):
        state, newly_open = slot_checker.evaluate_slots(
            [self.open_subject], {}
        )

        self.assertEqual(newly_open, [self.open_subject])
        self.assertEqual(state[self.open_subject.key], "notified")

    def test_repeated_open_run_does_not_notify(self):
        state = {self.open_subject.key: "notified"}
        new_state, newly_open = slot_checker.evaluate_slots(
            [self.open_subject], state
        )

        self.assertEqual(newly_open, [])
        self.assertEqual(new_state[self.open_subject.key], "notified")

    def test_full_run_resets_the_subject(self):
        state, newly_open = slot_checker.evaluate_slots(
            [self.full_subject], {self.full_subject.key: "notified"}
        )

        self.assertEqual(newly_open, [])
        self.assertEqual(state[self.full_subject.key], "full")

    def test_open_after_full_notifies_again(self):
        state = {self.open_subject.key: "full"}
        new_state, newly_open = slot_checker.evaluate_slots(
            [self.open_subject], state
        )

        self.assertEqual(newly_open, [self.open_subject])
        self.assertEqual(new_state[self.open_subject.key], "notified")

    def test_state_for_other_subjects_is_preserved(self):
        state = {"some-other-subject": "notified"}
        new_state, _ = slot_checker.evaluate_slots([self.open_subject], state)

        self.assertEqual(new_state["some-other-subject"], "notified")


class SubjectChoicesTests(unittest.TestCase):
    def test_choices_include_course_no_code_and_title(self):
        choices = slot_checker.subject_choices(avail_df(open_rows()))

        self.assertEqual(len(choices), 1)
        value, label = choices[0]
        self.assertEqual(value, "BIT221L-OBa")
        self.assertIn("BIT221L-OBa", label)
        self.assertIn("3052", label)
        self.assertIn("DBMS 2", label)


class DepartmentsForSelectorsTests(unittest.TestCase):
    def test_returns_unique_departments(self):
        df = avail_df(
            [
                ["SCIS", "3052", "BIT221L-OBa", "3", "DBMS 2", "06:00PM-08:00PM W", "A", "JH-22", "", "37/40"],
                ["SSNS", "1010", "GEC-EM-PJa", "3", "Entrepreneurial Mind", "08:00AM-09:00AM M", "A", "R", "", "10/40"],
                ["SCIS", "3056", "BIT222L-OBa", "3", "Web Dev 2", "08:30AM-10:30AM W", "A", "JH-32", "", "40/40"],
            ]
        )

        self.assertEqual(
            slot_checker.departments_for_selectors(
                df, ["BIT221L-OBa", "GEC-EM-PJa", "3056"]
            ),
            ["SCIS", "SSNS"],
        )

    def test_unknown_selector_has_no_departments(self):
        df = avail_df(open_rows())

        self.assertEqual(
            slot_checker.departments_for_selectors(df, ["NOPE-123"]), []
        )


class ParseSelectorsTests(unittest.TestCase):
    def test_splits_commas_and_deduplicates(self):
        self.assertEqual(
            slot_checker.parse_subject_selectors(
                ["BIT221L-OBa,3052", "BIT221L-OBa", " 3056 "]
            ),
            ["BIT221L-OBa", "3052", "3056"],
        )

    def test_empty_values_are_ignored(self):
        self.assertEqual(slot_checker.parse_subject_selectors(None), [])
        self.assertEqual(slot_checker.parse_subject_selectors(["", " , "]), [])


class RunSlotCheckerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.csv_path = Path(self.tmp.name) / "available_subjects.csv"
        self.state = {}

    def write_csv(self, rows):
        avail_df(rows).to_csv(self.csv_path, index=False)

    def fake_get_stored_content(self, name):
        return self.state.get(name)

    def fake_store_content(self, name, content):
        self.state[name] = content

    def run_checker(self, selectors):
        with (
            patch.object(
                slot_checker,
                "get_stored_content",
                side_effect=self.fake_get_stored_content,
            ),
            patch.object(
                slot_checker,
                "store_content",
                side_effect=self.fake_store_content,
            ),
            patch.object(
                slot_checker, "send_notification", return_value=True
            ) as notify,
        ):
            result = slot_checker.run_slot_checker(
                selectors, avail_path=self.csv_path
            )
        return result, notify

    def test_notifies_once_then_again_after_being_full(self):
        self.write_csv(open_rows())
        result, notify = self.run_checker(["BIT221L-OBa"])
        self.assertTrue(result)
        self.assertEqual(notify.call_count, 1)

        # Still open: no repeat notification.
        result, notify = self.run_checker(["3052"])
        self.assertTrue(result)
        self.assertEqual(notify.call_count, 0)

        # Full: no notification, but the subject is reset.
        self.write_csv(
            [
                ["SCIS", "3052", "BIT221L-OBa", "3", "DBMS 2", "06:00PM-08:00PM W", "A", "JH-22", "", "40/40"],
                ["SCIS", "3052", "BIT221L-OBa", "3", "DBMS 2", "11:00AM-02:00PM S", "B", "JH-28", "", "40/40"],
            ]
        )
        result, notify = self.run_checker(["3052"])
        self.assertTrue(result)
        self.assertEqual(notify.call_count, 0)
        stored = json.loads(self.state[slot_checker.STATE_KEY])
        self.assertEqual(stored["bit221l-oba"], "full")

        # Open again: notify again.
        self.write_csv(open_rows())
        result, notify = self.run_checker(["3052"])
        self.assertTrue(result)
        self.assertEqual(notify.call_count, 1)

    def test_notification_mentions_open_slots(self):
        self.write_csv(open_rows())
        _, notify = self.run_checker(["BIT221L-OBa"])

        args, kwargs = notify.call_args
        message = kwargs.get("message") or args[1]
        self.assertIn("BIT221L-OBa", message)
        self.assertIn("37/40", message)
        self.assertIn("3 slot(s) left", message)

    def test_unknown_subject_returns_false(self):
        self.write_csv(open_rows())
        result, notify = self.run_checker(["NOPE-123"])

        self.assertFalse(result)
        self.assertEqual(notify.call_count, 0)

    def test_missing_csv_returns_false(self):
        result, notify = self.run_checker(["BIT221L-OBa"])

        self.assertFalse(result)
        self.assertEqual(notify.call_count, 0)


if __name__ == "__main__":
    unittest.main()
