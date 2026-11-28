"""Unit tests for the CLI version flag."""

import contextlib
import io
import unittest
from unittest.mock import patch

from myunc_scraper import __version__
from myunc_scraper.cli import main


class VersionFlagTests(unittest.TestCase):
    def test_version_flags_print_package_version(self):
        for flag in ("-v", "--version"):
            with self.subTest(flag=flag):
                output = io.StringIO()
                with (
                    patch("sys.argv", ["myunc-scraper", flag]),
                    contextlib.redirect_stdout(output),
                    self.assertRaises(SystemExit) as exit_info,
                ):
                    main()
                self.assertEqual(exit_info.exception.code, 0)
                self.assertIn(__version__, output.getvalue())


if __name__ == "__main__":
    unittest.main()
