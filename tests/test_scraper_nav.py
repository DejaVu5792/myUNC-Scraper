"""Unit tests for the navigation helpers in scraper.py (no browser needed)."""

import os
import unittest
from unittest.mock import patch

from myunc_scraper import scraper


class FakeLocator:
    def __init__(self, visible=False, on_hover=None, on_click=None, wait_visible=False, count_value=None):
        self.visible = visible
        self.on_hover = on_hover
        self.on_click = on_click
        self.wait_visible = wait_visible
        self.count_value = count_value
        self.clicks = 0
        self.hovers = 0
        self.evaluated = []

    def count(self):
        if self.count_value is not None:
            return self.count_value
        return 1 if self.visible else 0

    def is_visible(self):
        return self.visible

    def hover(self):
        self.hovers += 1
        if self.on_hover:
            self.on_hover()

    def wait_for(self, state, timeout=None):
        if state == "visible" and not self.visible and not self.wait_visible:
            raise TimeoutError("not visible")

    def click(self):
        self.clicks += 1
        if self.on_click:
            self.on_click()

    def evaluate(self, script):
        self.evaluated.append(script)


class FakePage:
    def __init__(self, locators, content_failures=0, goto_failures=0, title_text=""):
        self._locators = locators
        self.content_failures = content_failures
        self.content_calls = 0
        self.waits = []
        self.goto_failures = goto_failures
        self.goto_calls = []
        self._title = title_text
        self.fills = []
        self.selects = []
        self.clicks = []
        self.load_state_calls = []

    def title(self):
        return self._title

    def goto(self, url, wait_until=None, timeout=None):
        self.goto_calls.append((url, wait_until, timeout))
        if len(self.goto_calls) <= self.goto_failures:
            raise TimeoutError("Page.goto: Timeout 30000ms exceeded.")

    def locator(self, selector):
        return self._locators[selector]

    def fill(self, selector, value):
        self.fills.append((selector, value))

    def select_option(self, selector, label=None):
        self.selects.append((selector, label))

    def click(self, selector):
        self.clicks.append(selector)

    def wait_for_timeout(self, ms):
        self.waits.append(ms)

    def wait_for_load_state(self, state, timeout=None):
        self.load_state_calls.append((state, timeout))

    def content(self):
        self.content_calls += 1
        if self.content_calls <= self.content_failures:
            raise RuntimeError(
                "Page.content: Unable to retrieve content because the page is navigating"
            )
        return "<html>ok</html>"


class SafeContentTests(unittest.TestCase):
    def test_returns_content_immediately(self):
        page = FakePage({})
        self.assertEqual(scraper._safe_content(page), "<html>ok</html>")
        self.assertEqual(page.content_calls, 1)

    def test_retries_while_navigating(self):
        page = FakePage({}, content_failures=3)
        self.assertEqual(scraper._safe_content(page), "<html>ok</html>")
        self.assertEqual(page.content_calls, 4)

    def test_raises_after_last_retry(self):
        page = FakePage({}, content_failures=99)
        with self.assertRaises(RuntimeError):
            scraper._safe_content(page, retries=3)
        self.assertEqual(page.content_calls, 3)


class OpenAccountSubmenuTests(unittest.TestCase):
    def _page(self, target, account):
        return FakePage({scraper.XPATH_MY_ACCOUNT: account, scraper.XPATH_TRANSCRIPT: target})

    def test_visible_target_is_clicked_without_hover(self):
        target = FakeLocator(visible=True)
        account = FakeLocator()
        scraper._open_account_submenu(self._page(target, account), scraper.XPATH_TRANSCRIPT)
        self.assertEqual(target.clicks, 1)
        self.assertEqual(target.hovers, 0)
        self.assertEqual(account.clicks, 0)

    def test_hover_reveals_hidden_target(self):
        account = FakeLocator()
        target = FakeLocator(on_hover=None)

        def reveal():
            target.visible = True

        account.on_hover = reveal
        scraper._open_account_submenu(self._page(target, account), scraper.XPATH_TRANSCRIPT)
        self.assertEqual(account.hovers, 1)
        self.assertEqual(target.clicks, 1)

    def test_click_parent_reveals_target(self):
        target = FakeLocator()
        account = FakeLocator()

        def reveal():
            target.visible = True

        account.on_click = reveal
        scraper._open_account_submenu(self._page(target, account), scraper.XPATH_TRANSCRIPT)
        self.assertEqual(account.clicks, 1)
        self.assertEqual(target.clicks, 1)

    def test_last_resort_clicks_from_dom(self):
        target = FakeLocator()
        account = FakeLocator()
        scraper._open_account_submenu(self._page(target, account), scraper.XPATH_TRANSCRIPT)
        self.assertEqual(target.clicks, 0)
        self.assertEqual(target.evaluated, ["el => el.click()"])


class GotoWithRetryTests(unittest.TestCase):
    def test_succeeds_first_try_with_domcontentloaded(self):
        page = FakePage({})

        scraper.goto_with_retry(page, "https://example.com/")

        self.assertEqual(
            page.goto_calls, [("https://example.com/", "domcontentloaded", 60_000)]
        )

    def test_retries_until_success(self):
        page = FakePage({}, goto_failures=2)

        scraper.goto_with_retry(page, "https://example.com/")

        self.assertEqual(len(page.goto_calls), 3)

    def test_continues_when_ready_selector_present_despite_timeout(self):
        page = FakePage(
            {scraper.LOGIN_USERNAME_SELECTOR: FakeLocator(count_value=1)},
            goto_failures=99,
        )

        scraper.goto_with_retry(
            page, "https://example.com/", ready_selector=scraper.LOGIN_USERNAME_SELECTOR
        )

        self.assertEqual(len(page.goto_calls), 1)

    def test_continues_on_turnstile_page_despite_timeout(self):
        page = FakePage({}, goto_failures=99, title_text="Just a moment...")

        scraper.goto_with_retry(page, "https://example.com/")

        self.assertEqual(len(page.goto_calls), 1)

    def test_raises_after_exhausting_attempts(self):
        page = FakePage({}, goto_failures=99)

        with self.assertRaises(TimeoutError):
            scraper.goto_with_retry(page, "https://example.com/", attempts=2)

        self.assertEqual(len(page.goto_calls), 2)

    def test_wait_until_is_configurable(self):
        page = FakePage({})

        scraper.goto_with_retry(page, "https://example.com/", wait_until="load")

        self.assertEqual(page.goto_calls[0][1], "load")


class LoginTests(unittest.TestCase):
    def test_login_retries_navigation_then_fills_form(self):
        # count_value=0: form absent after the first (timed-out) navigation,
        # so the helper retries; visible=True lets the post-solve wait pass.
        username_locator = FakeLocator(visible=True, count_value=0)
        page = FakePage(
            {scraper.LOGIN_USERNAME_SELECTOR: username_locator}, goto_failures=1
        )

        with (
            patch.dict(
                os.environ, {"UNC_USERNAME": "user", "UNC_PASSWORD": "pass"}
            ),
            patch.object(scraper, "solve_turnstile_if_present", return_value=True) as solve,
        ):
            scraper.login(page)

        # First goto timed out (form not present yet in the fake), retry worked.
        self.assertEqual(len(page.goto_calls), 2)
        self.assertEqual(page.goto_calls[0][1], "domcontentloaded")
        solve.assert_called_once_with(page)
        self.assertEqual(
            page.fills,
            [
                (scraper.LOGIN_USERNAME_SELECTOR, "user"),
                (scraper.LOGIN_PASSWORD_SELECTOR, "pass"),
            ],
        )
        self.assertEqual(page.selects, [("#ddlLoginAs", "Student")])
        self.assertEqual(page.clicks, [scraper.LOGIN_BUTTON_SELECTOR])
        self.assertEqual(page.load_state_calls, [("domcontentloaded", 30_000)])


if __name__ == "__main__":
    unittest.main()
