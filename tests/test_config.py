"""Unit tests for run-mode detection."""

import tempfile
import unittest
from pathlib import Path

from myunc_scraper.config import _is_repo_checkout


class RepoCheckoutDetectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_detects_editable_checkout(self):
        package_dir = self.root / "src" / "myunc_scraper"
        package_dir.mkdir(parents=True)
        (self.root / "pyproject.toml").write_text("")

        self.assertTrue(_is_repo_checkout(package_dir))

    def test_site_packages_install_is_not_a_checkout(self):
        package_dir = self.root / "lib" / "python3.13" / "site-packages" / "myunc_scraper"
        package_dir.mkdir(parents=True)

        self.assertFalse(_is_repo_checkout(package_dir))

    def test_requires_pyproject(self):
        package_dir = self.root / "src" / "myunc_scraper"
        package_dir.mkdir(parents=True)

        self.assertFalse(_is_repo_checkout(package_dir))


if __name__ == "__main__":
    unittest.main()
