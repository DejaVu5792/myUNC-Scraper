"""Unit tests for TUI CLI command hints."""

import contextlib
import io
import unittest

from myunc_scraper import cli


class BuildCliCommandTests(unittest.TestCase):
    def test_basic_flag(self):
        self.assertEqual(
            cli.build_cli_command("--oes-available"),
            "myunc-scraper --oes-available",
        )

    def test_options_are_quoted(self):
        command = cli.build_cli_command(
            "--oes-block-sched",
            options={
                "prospectus": "/tmp/my prospectus.csv",
                "year_level": "Second Year",
                "semester": "2nd Semester",
            },
        )
        self.assertEqual(
            command,
            "myunc-scraper --oes-block-sched --prospectus '/tmp/my prospectus.csv' "
            "--year-level 'Second Year' --semester '2nd Semester'",
        )

    def test_empty_options_are_skipped(self):
        self.assertEqual(
            cli.build_cli_command("--oes-available", options={"depts": ""}),
            "myunc-scraper --oes-available",
        )

    def test_headful_is_appended(self):
        self.assertEqual(
            cli.build_cli_command("--schedule", headful=True),
            "myunc-scraper --schedule --headful",
        )


class DeptShorteningTests(unittest.TestCase):
    def test_known_departments_use_short_codes(self):
        self.assertEqual(
            cli.short_dept_name("School of Computer and Information Sciences"),
            "SCIS",
        )
        self.assertEqual(cli.short_dept_name("School of Engineering"), "CEA")
        self.assertEqual(cli.short_dept_name("School of Nursing"), "CON")

    def test_unknown_department_keeps_name(self):
        self.assertEqual(cli.short_dept_name("College of Law"), "College of Law")

    def test_short_codes_are_idempotent(self):
        self.assertEqual(cli.short_dept_name("SCIS"), "SCIS")

    def test_single_department_keeps_full_name(self):
        self.assertEqual(
            cli.format_depts(["School of Computer and Information Sciences"]),
            "School of Computer and Information Sciences",
        )

    def test_multiple_departments_use_short_codes(self):
        self.assertEqual(
            cli.format_depts(
                [
                    "School of Computer and Information Sciences",
                    "School of Social Sciences",
                ]
            ),
            "SCIS,CAS",
        )

    def test_duplicate_codes_are_removed(self):
        self.assertEqual(
            cli.format_depts(
                [
                    "School of Computer and Information Sciences",
                    "Computer Studies Department",
                ]
            ),
            "SCIS",
        )

    def test_empty_list(self):
        self.assertEqual(cli.format_depts([]), "")


class PrintCliHintTests(unittest.TestCase):
    def tearDown(self):
        cli.TUI_MODE = False

    def test_prints_only_in_tui_mode(self):
        cli.TUI_MODE = True
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.print_cli_hint("myunc-scraper --schedule")
        self.assertIn("$ myunc-scraper --schedule", output.getvalue())

    def test_silent_outside_tui_mode(self):
        cli.TUI_MODE = False
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.print_cli_hint("myunc-scraper --schedule")
        self.assertEqual(output.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
