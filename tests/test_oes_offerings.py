"""Unit tests for reading the OES offerings department dropdown."""

import unittest

from myunc_scraper import oes_scraper


class FakeLocator:
    def __init__(self, frame):
        self.frame = frame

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


class FakeFrame:
    def __init__(self, options, evaluate_failures=0, wait_error=None):
        self.options = options
        self.evaluate_failures = evaluate_failures
        self.wait_error = wait_error
        self.evaluate_calls = 0
        self.wait_calls = []

    def locator(self, _selector):
        return FakeLocator(self)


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


if __name__ == "__main__":
    unittest.main()
