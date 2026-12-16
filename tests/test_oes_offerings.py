"""Unit tests for reading and driving the OES offerings iframe."""

import unittest
from unittest import mock

from myunc_scraper import oes_scraper


class FakeLocator:
    def __init__(self, frame, selector=""):
        self.frame = frame
        self.selector = selector

    @property
    def first(self):
        return self

    def wait_for(self, state=None, timeout=None):
        self.frame.wait_calls.append((state, timeout))
        if self.frame.wait_error:
            raise self.frame.wait_error

    def evaluate_all(self, _script):
        self.frame.evaluate_calls += 1
        if self.frame.evaluate_calls <= self.frame.evaluate_failures:
            raise RuntimeError(
                "Execution context was destroyed, most likely because of a navigation"
            )
        return self.frame.options

    def count(self):
        self.frame.count_calls += 1
        return self.frame.letter_count

    def click(self):
        self.frame.click_calls += 1
        if self.frame.click_failures > 0:
            self.frame.click_failures -= 1
            raise RuntimeError("Execution context was destroyed")


class FakeFrame:
    def __init__(
        self,
        options=None,
        evaluate_failures=0,
        wait_error=None,
        letter_count=1,
        click_failures=0,
        html="<html></html>",
    ):
        self.options = options or []
        self.evaluate_failures = evaluate_failures
        self.wait_error = wait_error
        self.letter_count = letter_count
        self.click_failures = click_failures
        self.html = html
        self.evaluate_calls = 0
        self.wait_calls = []
        self.count_calls = 0
        self.click_calls = 0
        self.selected = []
        self.load_wait_calls = 0
        self.content_calls = 0

    def locator(self, selector):
        return FakeLocator(self, selector)

    def select_option(self, selector, value=None):
        if self.click_failures > 0:
            self.click_failures -= 1
            raise RuntimeError("Execution context was destroyed")
        self.selected.append((selector, value))

    def wait_for_load_state(self, _state=None):
        self.load_wait_calls += 1

    def content(self):
        self.content_calls += 1
        return self.html


class FakeHandle:
    def __init__(self, frame):
        self.frame = frame

    def content_frame(self):
        return self.frame


class FakePage:
    def __init__(self, frame):
        self.frame = frame
        self.timeouts = []

    def wait_for_selector(self, _selector, timeout=None):
        return None

    def query_selector(self, _selector):
        return FakeHandle(self.frame)

    def wait_for_timeout(self, ms):
        self.timeouts.append(ms)


class ReadDepartmentOptionsTests(unittest.TestCase):
    def test_retries_after_execution_context_is_destroyed(self):
        frame = FakeFrame(
            options=[["1", "SCHOOL OF COMPUTER AND INFORMATION SCIENCES"]],
            evaluate_failures=1,
        )
        page = FakePage(frame)

        returned_frame, options = oes_scraper.read_department_options(page)

        self.assertIs(returned_frame, frame)
        self.assertEqual(
            options,
            [("SCHOOL OF COMPUTER AND INFORMATION SCIENCES", "1")],
        )
        self.assertEqual(frame.evaluate_calls, 2)
        self.assertEqual(page.timeouts, [1000])

    def test_filters_placeholder_options_and_normalizes_whitespace(self):
        frame = FakeFrame(
            options=[
                ["-", "Select"],
                ["0", "None"],
                ["", "Empty value"],
                ["2", "  School   of Business  "],
                ["3", ""],
            ]
        )
        page = FakePage(frame)

        _, options = oes_scraper.read_department_options(page)

        self.assertEqual(options, [("School of Business", "2")])

    def test_raises_after_all_attempts_fail(self):
        frame = FakeFrame(options=[], evaluate_failures=99)
        page = FakePage(frame)

        with self.assertRaises(RuntimeError):
            oes_scraper.read_department_options(page, attempts=2)

        self.assertEqual(frame.evaluate_calls, 2)


class SelectOfferingDepartmentTests(unittest.TestCase):
    def test_selects_department(self):
        frame = FakeFrame()
        page = FakePage(frame)

        oes_scraper.select_offering_department(page, "1")

        self.assertEqual(
            frame.selected, [("#enrollmentHolder_cboDept", "1")]
        )
        self.assertEqual(frame.load_wait_calls, 1)

    def test_retries_after_execution_context_is_destroyed(self):
        frame = FakeFrame(click_failures=1)
        page = FakePage(frame)

        oes_scraper.select_offering_department(page, "2")

        self.assertEqual(
            frame.selected, [("#enrollmentHolder_cboDept", "2")]
        )
        # Retry backoff, then the postback wait from the successful attempt.
        self.assertEqual(page.timeouts, [1000, 2000])


class ScrapeLetterSubjectsTests(unittest.TestCase):
    def test_missing_letter_link_returns_empty(self):
        frame = FakeFrame(letter_count=0)
        page = FakePage(frame)

        self.assertEqual(oes_scraper.scrape_letter_subjects(page, 5), [])
        self.assertEqual(frame.click_calls, 0)
        self.assertEqual(frame.content_calls, 0)

    def test_clicks_letter_and_returns_parsed_subjects(self):
        frame = FakeFrame(html="<table></table>")
        page = FakePage(frame)

        with mock.patch.object(
            oes_scraper, "parse_available_subjects", return_value=[{"x": 1}]
        ) as parse:
            subjects = oes_scraper.scrape_letter_subjects(page, 3)

        self.assertEqual(subjects, [{"x": 1}])
        parse.assert_called_once_with("<table></table>")
        self.assertEqual(frame.click_calls, 1)
        self.assertEqual(frame.load_wait_calls, 1)

    def test_retries_after_execution_context_is_destroyed(self):
        frame = FakeFrame(click_failures=1)
        page = FakePage(frame)

        with mock.patch.object(
            oes_scraper, "parse_available_subjects", return_value=[]
        ):
            oes_scraper.scrape_letter_subjects(page, 0)

        self.assertEqual(frame.click_calls, 2)
        # Retry backoff, then the list-load wait from the successful attempt.
        self.assertEqual(page.timeouts, [1000, 1000])


if __name__ == "__main__":
    unittest.main()
