"""Unit tests for the navigation helpers in scraper.py (no browser needed)."""

import unittest

from myunc_scraper import scraper


class FakeLocator:
    def __init__(self, visible=False, on_hover=None, on_click=None, wait_visible=False):
        self.visible = visible
        self.on_hover = on_hover
        self.on_click = on_click
        self.wait_visible = wait_visible
        self.clicks = 0
        self.hovers = 0
        self.evaluated = []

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
    def __init__(self, locators, content_failures=0):
        self._locators = locators
        self.content_failures = content_failures
        self.content_calls = 0
        self.waits = []

    def locator(self, selector):
        return self._locators[selector]

    def wait_for_timeout(self, ms):
        self.waits.append(ms)

    def wait_for_load_state(self, state):
        return None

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


if __name__ == "__main__":
    unittest.main()
