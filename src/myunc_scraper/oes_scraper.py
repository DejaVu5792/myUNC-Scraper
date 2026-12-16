"""Playwright-based scraper for oes.unc.edu.ph"""

import os
import csv
import requests
from playwright.sync_api import sync_playwright, Page, Browser, Frame
from playwright_stealth import Stealth
from bs4 import BeautifulSoup

from .config import load_env, CHROME_PROFILE_DIR, AVAILABLE_SUBJECTS_CSV
from .departments import dept_keyword
from .scraper import goto_with_retry

load_env()

OES_BASE_URL = "https://oes.unc.edu.ph/OES/Enrollment/Register.aspx"
def get_flaresolverr_session_info(url: str) -> tuple[list[dict] | None, str | None]:
    flaresolverr_url = os.getenv("FLARESOLVERR_URL")
    if not flaresolverr_url:
        return None, None
    
    # Normalize URL: make sure it has /v1 at the end
    flaresolverr_url = flaresolverr_url.rstrip("/")
    if not flaresolverr_url.endswith("/v1"):
        flaresolverr_url = f"{flaresolverr_url}/v1"
        
    print(f"Querying FlareSolverr (session) at {flaresolverr_url} for {url}...")
    session_id = None
    try:
        res_create = requests.post(flaresolverr_url, json={"cmd": "sessions.create"}, timeout=20)
        res_create.raise_for_status()
        session_id = res_create.json().get("session")
        if not session_id:
            print(f"Warning: Failed to create FlareSolverr session: {res_create.text}")
            return None, None
            
        payload = {
            "cmd": "request.get",
            "url": url,
            "session": session_id,
            "maxTimeout": 60000
        }
        response = requests.post(flaresolverr_url, json=payload, timeout=70)
        response.raise_for_status()
        data = response.json()
        if data.get("status") == "ok":
            solution = data.get("solution", {})
            cookies = solution.get("cookies", [])
            ua = solution.get("userAgent")
            print(f"Successfully obtained {len(cookies)} cookies and user-agent from FlareSolverr session.")
            return cookies, ua
        else:
            print(f"FlareSolverr returned status: {data.get('status')} - {data.get('message')}")
    except Exception as e:
        print(f"Warning: Failed to use FlareSolverr session: {e}")
    finally:
        if session_id:
            try:
                requests.post(flaresolverr_url, json={"cmd": "sessions.destroy", "session": session_id}, timeout=10)
            except Exception as destroy_err:
                print(f"Warning: Failed to destroy FlareSolverr session {session_id}: {destroy_err}")
    return None, None

import subprocess
import tempfile
import socket
import time

def is_port_open(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) == 0

class StealthBrowserSession:
    def __init__(self, playwright, headless=True, target_url=None):
        self.playwright = playwright
        self.headless = headless
        self.target_url = target_url
        self.proc = None
        self.browser = None
        # Set a persistent user data directory (state dir, not exports)
        self.user_data_dir = str(CHROME_PROFILE_DIR)
        
    def __enter__(self):
        os.makedirs(self.user_data_dir, exist_ok=True)
        
        # 1. Query FlareSolverr first to get cookies and User-Agent if configured (only in headless mode)
        cookies, ua = None, None
        if self.target_url and self.headless:
            cookies, ua = get_flaresolverr_session_info(self.target_url)
            
        # 2. Check if we should connect using Sock Puppet Browser
        use_puppetbrowser = os.getenv("USE_PUPPETBROWSER", "false").lower() in ("true", "1", "yes")
        if use_puppetbrowser:
            puppetbrowser_url = os.getenv("PUPPETBROWSER_URL", "ws://localhost:3000")
            params = []
            if self.headless:
                params.append("--window-size=1920,1080")
            else:
                params.append("--window-size=1024,768")
                params.append("headful=true")
            if params:
                separator = "&" if "?" in puppetbrowser_url else "?"
                puppetbrowser_url += separator + "&".join(params)
                
            print(f"Connecting to remote Sock Puppet Browser at {puppetbrowser_url}...")
            self.browser = self.playwright.chromium.connect_over_cdp(endpoint_url=puppetbrowser_url)
            if ua:
                context = self.browser.new_context(user_agent=ua)
            else:
                context = self.browser.contexts[0] if self.browser.contexts else self.browser.new_context()
                
            if cookies:
                playwright_cookies = []
                for c in cookies:
                    playwright_cookies.append({
                        "name": c["name"],
                        "value": c["value"],
                        "domain": c["domain"],
                        "path": c["path"],
                        "expires": c.get("expiry", -1),
                        "httpOnly": c.get("httpOnly", False),
                        "secure": c.get("secure", False),
                        "sameSite": c.get("sameSite", "Lax")
                    })
                context.add_cookies(playwright_cookies)
            return self.browser, context
            
        # 3. Otherwise, spawn local Chromium process
        port = 9222
        for p in range(9222, 9250):
            if not is_port_open(p):
                port = p
                break
                
        cmd = [
            "chromium",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={self.user_data_dir}",
            "--no-sandbox",
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage"
        ]
        if self.headless:
            cmd.append("--headless=new")
            cmd.append("--window-size=1920,1080")
        else:
            # In headed mode, use a standard layout size (1024x768) to ensure all elements render properly
            cmd.append("--window-size=1024,768")
            cmd.append("--window-position=0,0")
        if not ua and self.headless:
            ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        if ua:
            cmd.append(f"--user-agent={ua}")
            
        print(f"Spawning standalone Chromium on port {port} (headless={self.headless}, profile={self.user_data_dir})...")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        
        # Wait for the debugging port to become active
        for _ in range(40):
            if is_port_open(port):
                break
            time.sleep(0.5)
        else:
            print("Warning: Standalone Chromium did not start in time. Falling back to default Playwright launch.")
            try:
                self.proc.terminate()
            except:
                pass
            self.browser = self.playwright.chromium.launch(headless=self.headless)
            cookies, ua = None, None
            if self.target_url and self.headless:
                cookies, ua = get_flaresolverr_session_info(self.target_url)
            if not ua and self.headless:
                ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            if ua:
                context = self.browser.new_context(user_agent=ua)
            else:
                context = self.browser.new_context()
            if cookies:
                playwright_cookies = []
                for c in cookies:
                    playwright_cookies.append({
                        "name": c["name"],
                        "value": c["value"],
                        "domain": c["domain"],
                        "path": c["path"],
                        "expires": c.get("expiry", -1),
                        "httpOnly": c.get("httpOnly", False),
                        "secure": c.get("secure", False),
                        "sameSite": c.get("sameSite", "Lax")
                    })
                context.add_cookies(playwright_cookies)
            return self.browser, context
            
        self.browser = self.playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        if ua:
            context = self.browser.new_context(user_agent=ua)
        else:
            context = self.browser.contexts[0] if self.browser.contexts else self.browser.new_context()
        
        if cookies:
            playwright_cookies = []
            for c in cookies:
                playwright_cookies.append({
                    "name": c["name"],
                    "value": c["value"],
                    "domain": c["domain"],
                    "path": c["path"],
                    "expires": c.get("expiry", -1),
                    "httpOnly": c.get("httpOnly", False),
                    "secure": c.get("secure", False),
                    "sameSite": c.get("sameSite", "Lax")
                })
            context.add_cookies(playwright_cookies)
            
        return self.browser, context

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.browser:
            try:
                self.browser.close()
            except:
                pass
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except:
                pass

def solve_turnstile_if_present(page: Page, timeout_sec: int = 20) -> bool:
    # Give it a moment to render
    page.wait_for_timeout(2000)
    
    # Check if we are on a "Just a moment..." page
    if "Just a moment" not in page.title():
        return True
        
    print("Cloudflare Turnstile challenge detected. Attempting bypass...")
    
    # Wait for turnstile frame to be available
    outer_frame = None
    for _ in range(timeout_sec):
        for frame in page.frames:
            if "challenges.cloudflare.com" in frame.url and (frame.parent_frame == page.main_frame or frame.parent_frame is None):
                outer_frame = frame
                break
        if outer_frame:
            break
        page.wait_for_timeout(1000)
        
    if not outer_frame:
        print("Turnstile frame not found. Waiting for automatic solve...")
        if "Just a moment" not in page.title():
            return True
        return False
        
    print(f"Found Turnstile frame: {outer_frame.url[:80]}...")
    page.wait_for_timeout(1500)

    # Try native Playwright locator first inside ANY challenges.cloudflare.com frame (handles nesting and async loading)
    clicked_native = False
    for attempt in range(10):
        for frame in page.frames:
            if "challenges.cloudflare.com" not in frame.url:
                continue
            for selector in ['input[type="checkbox"]', '#checkbox', '.ctp-checkbox-label', '.ctp-checkbox-container', '.checkbox', '#challenge-stage']:
                try:
                    loc = frame.locator(selector).first
                    if loc.count() > 0:
                        print(f"Found Turnstile checkbox in frame via selector '{selector}' on attempt {attempt+1}, clicking...")
                        loc.click(timeout=3000, force=True)
                        clicked_native = True
                        break
                except Exception:
                    pass
            if clicked_native:
                break
        if clicked_native:
            break
        page.wait_for_timeout(1000)

    if not clicked_native:
        # Get outer iframe element bounding box on main page
        iframe_box = None
        try:
            iframe_element = outer_frame.frame_element()
            if iframe_element:
                iframe_box = iframe_element.bounding_box()
        except Exception as e:
            print(f"Error getting Turnstile frame bounding box: {e}")
            
        if not iframe_box:
            print("Could not find Turnstile iframe element bounding box. Waiting for automatic solve...")
        else:
            # Try to resolve relative coordinates inside the innermost challenges frame
            js_find_cb = """
            () => {
                function findCheckbox(root) {
                    if (!root) return null;
                    const selectors = ['input[type="checkbox"]', '#checkbox', '[class*="checkbox"]', '#challenge-stage'];
                    for (const sel of selectors) {
                        const el = root.querySelector(sel);
                        if (el) return el;
                    }
                    const all = root.querySelectorAll('*');
                    for (let i = 0; i < all.length; i++) {
                        const el = all[i];
                        if (el.shadowRoot) {
                            const found = findCheckbox(el.shadowRoot);
                            if (found) return found;
                        }
                    }
                    return null;
                }
                const cb = findCheckbox(document);
                if (cb) {
                    const rect = cb.getBoundingClientRect();
                    return {
                        x: rect.left,
                        y: rect.top,
                        width: rect.width,
                        height: rect.height
                    };
                }
                return null;
            }
            """
            
            cb_rect = None
            active_frame = outer_frame
            for frame in page.frames:
                if "challenges.cloudflare.com" not in frame.url:
                    continue
                try:
                    res = frame.evaluate(js_find_cb)
                    if res:
                        cb_rect = res
                        active_frame = frame
                        break
                except:
                    pass
                    
            if cb_rect:
                # Calculate absolute coordinates
                click_x = iframe_box['x'] + cb_rect['x'] + cb_rect['width'] / 2
                click_y = iframe_box['y'] + cb_rect['y'] + cb_rect['height'] / 2
                
                print(f"Clicking Turnstile checkbox at page coordinates: ({click_x}, {click_y})")
                try:
                    page.mouse.move(click_x, click_y)
                    page.wait_for_timeout(300)
                    page.mouse.down()
                    page.wait_for_timeout(100)
                    page.mouse.up()
                except Exception as e:
                    print(f"Failed coordinate click: {e}")
            else:
                # Fallback click: click on the standard Turnstile checkbox position (x=45, y=centered)
                click_x = iframe_box['x'] + 45
                click_y = iframe_box['y'] + iframe_box['height'] / 2
                print(f"Could not resolve checkbox element in DOM. Trying fallback click at standard Turnstile checkbox coordinates: ({click_x}, {click_y})")
                try:
                    page.mouse.move(click_x, click_y)
                    page.wait_for_timeout(300)
                    page.mouse.down()
                    page.wait_for_timeout(100)
                    page.mouse.up()
                except Exception as e:
                    print(f"Failed fallback coordinate click: {e}")

    # Wait for solve (title change or success element)
    for _ in range(15):
        title = page.title()
        if "Just a moment" not in title:
            print("Solve confirmed: page title changed.")
            return True
            
        try:
            success_visible = turnstile_frame.evaluate("""() => {
                const div = document.querySelector('div[id="success"]');
                return div ? div.offsetParent !== null : false;
            }""")
            if success_visible:
                print("Solve confirmed: success element visible.")
                return True
        except:
            pass
            
        page.wait_for_timeout(1000)
        
    return "Just a moment" not in page.title()

def launch_browser(playwright, target_url=None):
    # Backward compatibility fallback
    browser = playwright.chromium.launch(headless=True)
    user_agent = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
    context = browser.new_context(user_agent=user_agent)
    return browser, context

def create_page(context) -> Page:
    page = context.new_page()
    
    def on_console(msg):
        if msg.type in ("warning", "verbose"):
            return
        text_lower = msg.text.lower()
        if "[dom]" in text_lower or "autocomplete" in text_lower:
            return
        if "failed to load resource" in text_lower or "status of 404" in text_lower:
            return
        print(f"Browser Console {msg.type}: {msg.text}")
        
    def on_response(res):
        if res.status >= 400:
            if res.status == 404:
                return
            print(f"Network Error: {res.status} {res.url}")

    page.on("console", on_console)
    page.on("pageerror", lambda err: print(f"Browser Page Error: {err}"))
    page.on("response", on_response)
    return page

def login_oes(page: Page) -> None:
    username = os.getenv("UNC_OES_EMAIL")
    password = os.getenv("UNC_OES_PASSWORD")
    if not username or not password:
        raise ValueError("UNC_OES_EMAIL and UNC_OES_PASSWORD must be set in .env or ~/.config/myUNC-Scraper/config.env")

    # Diagnostic prints
    try:
        print(f"Browser User-Agent: {page.evaluate('navigator.userAgent')}")
        print("Active Cookies:")
        for c in page.context.cookies():
            print(f"  {c['name']}: {c['value'][:15]}... ({c['domain']})")
    except Exception as diag_err:
        print(f"Failed loading diagnostics: {diag_err}")

    # domcontentloaded + selector waits below avoid Turnstile/load stalls
    goto_with_retry(page, OES_BASE_URL, ready_selector='//*[@id="nav-login-tab2"]')
    
    # Solve Turnstile if present
    solve_turnstile_if_present(page)

    # Wait for the login tab to become visible (handles redirect/load delay after solving Turnstile)
    page.locator('//*[@id="nav-login-tab2"]').wait_for(state="visible", timeout=25000)

    # Click to continue with enrollment tab
    page.locator('//*[@id="nav-login-tab2"]').click()
    
    # Wait for the email input field to become visible (handles tab fade-in animation)
    page.locator('//*[@id="enrollmentHolder_txtEmailLogin"]').wait_for(state="visible", timeout=10000)
    
    # Use XPaths provided
    page.locator('//*[@id="enrollmentHolder_txtEmailLogin"]').fill(username)
    page.locator('//*[@id="enrollmentHolder_txtPasswordLogin"]').fill(password)
    page.locator('//*[@id="enrollmentHolder_btnLogin"]').click()
    try:
        # Wait up to 15 seconds for the page to navigate away from the login register URL
        page.wait_for_url(lambda url: "Register.aspx" not in url, timeout=15000)
    except Exception as e:
        print(f"Warning: Login redirect did not complete within timeout: {e}")
    page.wait_for_load_state("networkidle")

def get_enrolled_subjects(page: Page) -> str:
    # Prematriculation tab
    page.locator('//*[@id="fco"]').click()
    page.wait_for_load_state("networkidle")
    
    # Wait for the table container link and click it to load the enrolled subjects table
    cart_counter = page.locator('//*[@id="enrollmentHolder_imgCartCounter"]')
    cart_counter.wait_for(state="attached", timeout=10000)
    cart_counter.click()
    
    # Wait for the cart table to load and become visible
    page.locator('#cart').wait_for(state="visible", timeout=15000)
    
    return page.content()

def scrape_oes_enrolled_schedule() -> str:
    headless = os.getenv("HEADLESS", "true").lower() == "true"
    with sync_playwright() as p:
        session = StealthBrowserSession(p, headless=headless, target_url=OES_BASE_URL)
        with session as (browser, context):
            page = create_page(context)
            login_oes(page)
            html = get_enrolled_subjects(page)
            return html

def parse_available_subjects(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", id="offerings")
    subjects = []
    if not table:
        return subjects
    
    rows = table.find_all("tr")[1:] # skip header
    last_code = ""
    last_course_no = ""
    last_unit = ""
    last_title = ""
    last_type = ""
    last_tally = ""
    
    for row in rows:
        cells = row.find_all(["td", "th"])
        if len(cells) < 9:
            continue
        
        # Format based on OEShtml/subjectselection.txt
        # Code  Course No       Unit    Title   Schedule        Type    Room    Teacher Tally
        code_input = cells[0].find("input")
        code = code_input.get("value", "").strip() if code_input else cells[0].get_text(strip=True)
        course_no = cells[1].get_text(strip=True)
        unit = cells[2].get_text(strip=True)
        title = cells[3].get_text(strip=True)
        schedule = cells[4].get_text(strip=True)
        type_str = cells[5].get_text(strip=True)
        room = cells[6].get_text(strip=True)
        teacher = cells[7].get_text(strip=True)
        tally = cells[8].get_text(strip=True)
        
        if not code:
            code = last_code
        else:
            last_code = code
            
        if not course_no:
            course_no = last_course_no
        else:
            last_course_no = course_no
            
        if not unit:
            unit = last_unit
        else:
            last_unit = unit
            
        if not title:
            title = last_title
        else:
            last_title = title
            
        if not type_str:
            type_str = last_type
        else:
            last_type = type_str
            
        if not tally:
            tally = last_tally
        else:
            last_tally = tally
            
        if course_no or title:
            subjects.append({
                "code": code,
                "course_no": course_no,
                "unit": unit,
                "title": title,
                "schedule": schedule,
                "type": type_str,
                "room": room,
                "teacher": teacher,
                "tally": tally
            })
    return subjects

def dismiss_modals(page: Page, timeout: int = 2000) -> bool:
    """Dismiss any visible Bootstrap modal/backdrop that would intercept clicks.

    OES shows a reminder modal (e.g. #mdlEnrlReminder) on the Request page. It is
    created with data-backdrop="static", so it never closes on its own and blocks
    every click on the page underneath.
    """
    dismissed = False
    try:
        modals = page.locator("div.modal.show, div.modal.in, div[role='dialog'].modal")
        for i in range(modals.count()):
            modal = modals.nth(i)
            try:
                if not modal.is_visible():
                    continue
            except Exception:
                continue

            print("Visible modal detected, attempting to dismiss it...")
            for sel in (
                '[data-dismiss="modal"]',
                '[data-bs-dismiss="modal"]',
                'button.close',
                '.modal-footer button',
                '.modal-footer input[type="button"]',
                'button:has-text("OK")',
                'button:has-text("Ok")',
                'button:has-text("Close")',
                'button:has-text("Continue")',
                'button:has-text("Proceed")',
                'input[value="OK"]',
                'input[value="Ok"]',
                'input[value="Close"]',
            ):
                try:
                    btn = modal.locator(sel).first
                    if btn.count() > 0 and btn.is_visible():
                        btn.click(timeout=timeout)
                        dismissed = True
                        break
                except Exception:
                    continue
    except Exception as e:
        print(f"Warning while dismissing modals: {e}")

    # Force-hide anything left (Bootstrap 3/4/5 markup) so the backdrop stops
    # intercepting pointer events even if the modal has no usable close button.
    try:
        forced = page.evaluate(
            """
            () => {
                let changed = false;
                document.querySelectorAll('.modal.show, .modal.in').forEach((m) => {
                    if (window.jQuery) { try { window.jQuery(m).modal('hide'); } catch (e) {} }
                    m.classList.remove('show', 'in');
                    m.style.display = 'none';
                    m.setAttribute('aria-hidden', 'true');
                    changed = true;
                });
                document.querySelectorAll('.modal-backdrop').forEach((b) => { b.remove(); changed = true; });
                if (document.body) {
                    document.body.classList.remove('modal-open');
                    document.body.style.overflow = '';
                    document.body.style.paddingRight = '';
                }
                return changed;
            }
            """
        )
        dismissed = dismissed or bool(forced)
    except Exception as e:
        print(f"Warning while force-hiding modals: {e}")

    if dismissed:
        try:
            page.wait_for_timeout(300)
        except Exception:
            pass
    return dismissed


def safe_click(page: Page, locator, timeout: int = 5000, attempts: int = 3) -> bool:
    """Click a locator, dismissing any modal that intercepts pointer events first."""
    for attempt in range(attempts):
        dismiss_modals(page, timeout=min(timeout, 2000))
        try:
            locator.click(timeout=timeout)
            return True
        except Exception as e:
            if attempt == attempts - 1:
                print(f"Click failed after {attempts} attempts: {e}")
            else:
                print(f"Click attempt {attempt + 1} failed ({str(e).splitlines()[0]}), retrying...")
            try:
                page.wait_for_timeout(500)
            except Exception:
                pass
    return False


def select_take_subject_option(page: Page, timeout: int = 5000) -> bool:
    """Helper to find and select the 'Take Subject' or 'Request' option in the radio list."""
    dismiss_modals(page, timeout=2000)
    try:
        # Wait up to 2 seconds for a label containing rbtListReqType to be attached
        try:
            page.locator('label[for*="rbtListReqType"]').first.wait_for(state="attached", timeout=2000)
        except Exception:
            pass

        # Inspect all labels on the page
        locator = page.locator('label')
        count = locator.count()
        for i in range(count):
            lbl = locator.nth(i)
            text = lbl.inner_text().strip().lower()
            for_attr = lbl.get_attribute("for") or ""
            if "rbtlistreqtype" in for_attr.lower():
                if "take subject" in text or "request" in text:
                    print(f"Found request option label: '{lbl.inner_text()}' (for='{for_attr}'), clicking...")
                    if safe_click(page, lbl, timeout=timeout):
                        return True
                    
        # Text-only fallback: only search for specific options, never search for generic "Request" to avoid header links
        for label_text in ["Take Subject", "Requesting of Subject", "Requesting of Subjects"]:
            lbl = page.get_by_text(label_text, exact=False)
            if lbl.count() > 0:
                for idx in range(lbl.count()):
                    item = lbl.nth(idx)
                    if item.is_visible():
                        print(f"Found visible text element '{label_text}', clicking...")
                        if safe_click(page, item, timeout=timeout):
                            return True
    except Exception as e:
        print(f"Warning in select_take_subject_option: {e}")
    
    # Ultimate fallback to label_3
    try:
        if safe_click(page, page.locator('label[for="enrollmentHolder_rbtListReqType_3"]'), timeout=timeout):
            return True
    except:
        pass
    return False

def get_offerings_frame(page: Page) -> Frame:
    """Return the offerings iframe's frame, re-acquiring it from the page."""
    page.wait_for_selector("#enrollmentHolder_ifrOfferings", timeout=15000)
    iframe_handle = page.query_selector("#enrollmentHolder_ifrOfferings")
    if not iframe_handle:
        raise RuntimeError("Could not find the Offerings iframe")

    frame = iframe_handle.content_frame()
    if not frame:
        raise RuntimeError("Could not find the Offerings iframe content")
    return frame


def _with_retries(page: Page, description: str, action, attempts: int = 4):
    """Run ``action`` a few times, tolerating destroyed execution contexts.

    The offerings iframe performs ASP.NET postbacks, which can destroy the
    current execution context mid-read. Each retry re-acquires state.
    """
    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            return action()
        except Exception as e:
            last_error = e
            print(
                f"Warning: could not {description} "
                f"(attempt {attempt}/{attempts}): {e}"
            )
            if attempt < attempts:
                try:
                    page.wait_for_timeout(1000 * attempt)
                except Exception:
                    pass

    raise last_error or RuntimeError(f"Could not {description}")


def read_department_options(
    page: Page, attempts: int = 4
) -> tuple[Frame, list[tuple[str, str]]]:
    """Read the offerings iframe's department dropdown.

    Read all option values in one JS call so a postback cannot invalidate the
    elements halfway through, and re-acquire the frame on each attempt.
    """

    def read_options():
        frame = get_offerings_frame(page)
        options_locator = frame.locator("#enrollmentHolder_cboDept option")
        options_locator.first.wait_for(state="attached", timeout=15000)
        raw_options = options_locator.evaluate_all(
            "options => options.map(o => [o.value, (o.textContent || '').trim()])"
        )

        options = []
        for value, text in raw_options:
            if value and value not in ("-", "0") and text:
                options.append((" ".join(text.split()), value))

        if not options:
            raise RuntimeError("OES department dropdown is empty")
        return frame, options

    return _with_retries(
        page, "read OES department options", read_options, attempts
    )


def select_offering_department(
    page: Page, dept_val: str, attempts: int = 4
) -> None:
    """Select a department in the offerings iframe, retrying after postbacks."""

    def select():
        frame = get_offerings_frame(page)
        frame.select_option("#enrollmentHolder_cboDept", value=dept_val)
        frame.wait_for_load_state("networkidle")
        page.wait_for_timeout(2000)  # Wait for the AJAX postback to complete

    _with_retries(
        page,
        f"select department value {dept_val}",
        select,
        attempts,
    )


def scrape_letter_subjects(
    page: Page, index: int, attempts: int = 3
) -> list[dict]:
    """Click a letter filter and parse the list, retrying after postbacks."""

    def scrape():
        frame = get_offerings_frame(page)
        letter_locator = frame.locator(
            f"#enrollmentHolder_rptLinks_lnkLetter_{index}"
        )
        if letter_locator.count() == 0:
            return []
        letter_locator.click()
        frame.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)  # Give the list a moment to load
        return parse_available_subjects(frame.content())

    return _with_retries(
        page, f"scrape letter index {index}", scrape, attempts
    )


def get_available_subjects(page: Page, departments: list[str] = None) -> list[dict]:
    # Navigate to the Request page directly to avoid menu-navigation state bugs
    request_url = "https://oes.unc.edu.ph/OES/Enrollment/Request.aspx"
    if page.url != request_url:
        print(f"Navigating directly to Request page: {request_url}")
        goto_with_retry(page, request_url, wait_until="load")
        try:
            page.wait_for_load_state("networkidle")
        except Exception:
            pass
    print(f"Request Tab Loaded URL: {page.url}")
    dismiss_modals(page)
    
    # Check if we are on intermediate wizard pages (like Registration-Application.aspx or Registration-PersonalInformation.aspx)
    for step in range(5):
        if "Request.aspx" in page.url:
            break
            
        current_url = page.url
        print(f"Intermediate step page detected: {current_url}")
        dismiss_modals(page)
        
        # If we are on Registration-Application.aspx, select the "Take Subject" option if visible
        if "Registration-Application.aspx" in current_url:
            select_take_subject_option(page, timeout=3000)
                
        # Try to click any "Next", "Confirm", or "Save" button to proceed
        clicked_next = False
        
        # Wait up to 3 seconds for proceed buttons to become visible/ready
        try:
            page.locator('#enrollmentHolder_btnNext2, #enrollmentHolder_btnNext, #enrollmentHolder_btnSave, #enrollmentHolder_btnConfirm').first.wait_for(state="visible", timeout=3000)
        except Exception:
            pass
            
        for selector in ['#enrollmentHolder_btnNext2', '#enrollmentHolder_btnNext', '#enrollmentHolder_btnSave', '#enrollmentHolder_btnConfirm', 'input[value*="Next"]', 'input[value*="NEXT"]', 'button:has-text("Next")', 'button:has-text("NEXT")', 'input[value*="Confirm"]', 'button:has-text("Confirm")']:
            try:
                loc = page.locator(selector).first
                if loc.count() > 0 and loc.is_visible():
                    print(f"Found step proceed button '{selector}', clicking...")
                    if not safe_click(page, loc, timeout=5000):
                        continue
                    page.wait_for_load_state("networkidle")
                    clicked_next = True
                    break
            except:
                pass
                
        if not clicked_next or page.url == current_url:
            print("No new step proceed action found or url didn't change.")
            break

    # Now we are on Request.aspx (or as close as we can get)
    if "Request.aspx" in page.url:
        # Select the "Take Subject" radio button on Request.aspx if needed
        select_take_subject_option(page, timeout=5000)
            
        # Wait for jQuery/window.$ to be defined to prevent "$ is not defined" page script errors
        try:
            page.wait_for_function("typeof window.jQuery !== 'undefined' && typeof window.$ !== 'undefined'", timeout=5000)
        except Exception as e:
            print(f"Warning: jQuery did not load in time: {e}")

        print("Type of SelectRequestType before click:", page.evaluate("typeof SelectRequestType"))
        
        # Click NEXT button on Request.aspx (this has onclick="SelectRequestType();")
        try:
            next_btn = page.locator('button[onclick="SelectRequestType();"]').first
            if not safe_click(page, next_btn, timeout=5000):
                print("Failed clicking NEXT on Request page after retries.")
        except Exception as e:
            print(f"Failed clicking NEXT on Request page: {e}")
            
        page.wait_for_load_state("networkidle")
        dismiss_modals(page)
        print(f"After Request page NEXT Click URL: {page.url}")
    
    # View course offerings
    clicked_offerings = False
    try:
        offerings_btn = page.get_by_role("button", name="View course offerings")
        if offerings_btn.count() > 0:
            clicked_offerings = safe_click(page, offerings_btn, timeout=10000)
    except Exception as e:
        print(f"Could not locate 'View course offerings' by role: {e}")

    if not clicked_offerings:
        # Fallback: click by visible text in case the button role/name changed
        fallback = page.locator(
            'button:has-text("View course offerings"), '
            'input[value*="View course offerings"], '
            'a:has-text("View course offerings")'
        ).first
        try:
            if fallback.count() > 0:
                clicked_offerings = safe_click(page, fallback, timeout=10000)
        except Exception as e:
            print(f"Could not locate 'View course offerings' fallback: {e}")

    if not clicked_offerings:
        raise RuntimeError("Could not click 'View course offerings' button")
    page.wait_for_load_state("networkidle")

    import sys
    import inquirer
    from inquirer.themes import BlueComposure

    frame, options = read_department_options(page)

    print("Available department options in dropdown:")
    for text, val in options:
        print(f"  - {text} (Value: {val})")

    selected_depts = []
    if departments:
        # Resolve departments list
        import re
        for d in departments:
            d_upper = d.upper()
            matched_val = None
            
            # 1. Exact value match
            for text, val in options:
                if val.upper() == d_upper:
                    matched_val = val
                    break
            if matched_val:
                selected_depts.append(matched_val)
                continue
                
            # 2. Exact text match
            for text, val in options:
                if text.upper() == d_upper:
                    matched_val = val
                    break
            if matched_val:
                selected_depts.append(matched_val)
                continue
                
            # 3. Known short codes/aliases
            keyword = dept_keyword(d)
            if keyword:
                for text, val in options:
                    if keyword in text.upper():
                        matched_val = val
                        break
            if matched_val:
                selected_depts.append(matched_val)
                continue
                
            # 4. Word-level substring match (to avoid short codes matching inside other words)
            for text, val in options:
                words = [w.strip() for w in re.split(r'\W+', text.upper()) if w.strip()]
                if d_upper in words:
                    matched_val = val
                    break
            if matched_val:
                selected_depts.append(matched_val)
                continue
                
            # 5. Fallback substring match for queries of length >= 3
            if len(d_upper) >= 3:
                for text, val in options:
                    if d_upper in text.upper():
                        matched_val = val
                        break
            if matched_val:
                selected_depts.append(matched_val)
                continue
                
            print(f"Warning: Could not match department input '{d}' to any dropdown option.")

    # If not provided, or resolved to empty, try to prompt/default
    if not selected_depts:
        if sys.stdin.isatty():
            questions = [
                inquirer.Checkbox(
                    "depts",
                    message="Select departments to scan (Space to toggle, Enter to confirm)",
                    choices=options,
                    carousel=True,
                )
            ]
            try:
                answers = inquirer.prompt(questions, theme=BlueComposure())
                if answers and answers.get("depts"):
                    selected_depts = answers["depts"]
            except Exception as pe:
                print(f"Prompt error: {pe}")
        
        # If still empty (e.g. non-interactive or prompt skipped/cancelled)
        if not selected_depts:
            if options:
                selected_depts = [options[0][1]]
                print(f"Defaulting to scan first department: {options[0][0]} (Value: {options[0][1]}).")

    all_subjects = []
    
    # Process each selected department
    for dept_val in selected_depts:
        # Find the text of the department
        dept_text = next((text for text, val in options if val == dept_val), dept_val)
        print(f"\nScanning department: {dept_text} (Value: {dept_val})...")
        
        try:
            select_offering_department(page, dept_val)
        except Exception as e:
            print(f"Error selecting dept {dept_text}: {e}")
            continue

        # Wait for the first letter link to ensure the list is loaded inside the iframe
        try:
            frame = get_offerings_frame(page)
            frame.locator('#enrollmentHolder_rptLinks_lnkLetter_0').wait_for(state="attached", timeout=10000)
        except Exception as e:
            print(f"Could not find the letter links for subject filtering inside the iframe for {dept_text}.")

        # Iterate through A-Z (0-25) inside the iframe
        for i in range(26):
            letter = chr(ord('A') + i)
            try:
                subjects = scrape_letter_subjects(page, i)
                # Add department info to each subject
                for subject in subjects:
                    subject["dept"] = dept_text
                print(f"[{dept_text}] Scraped {len(subjects)} subjects for letter {letter}")
                all_subjects.extend(subjects)
            except Exception as e:
                print(f"Error scraping letter {letter} for {dept_text}: {e}")

    return all_subjects

def fetch_oes_announcement_text() -> str:
    """Scrape the OES page and return the inner text of the News/Announcements tab pane."""
    headless = os.getenv("HEADLESS", "true").lower() == "true"
    with sync_playwright() as p:
        session = StealthBrowserSession(p, headless=headless, target_url=OES_BASE_URL)
        with session as (browser, context):
            page = create_page(context)
            print(f"Navigating to {OES_BASE_URL} to fetch announcements...")
            goto_with_retry(page, OES_BASE_URL, ready_selector='//*[@id="nav-anncment-tab"]')
            solve_turnstile_if_present(page)

            # The announcements are server-rendered in the tab pane; clicking
            # the tab only reveals them, so a failed click is not fatal.
            annc_tab = page.locator('//*[@id="nav-anncment-tab"]')
            try:
                annc_tab.wait_for(state="visible", timeout=25000)
                annc_tab.click()
            except Exception as e:
                print(f"Warning: could not open announcements tab: {e}")

            # Get the text of the tab panel (id="nav-anncment")
            pane = page.locator('#nav-anncment')
            pane.wait_for(state="attached", timeout=10000)
            return pane.inner_text()


def scrape_oes_available_subjects(departments: list[str] = None) -> list[dict]:
    headless = os.getenv("HEADLESS", "true").lower() == "true"
    with sync_playwright() as p:
        session = StealthBrowserSession(p, headless=headless, target_url=OES_BASE_URL)
        with session as (browser, context):
            page = create_page(context)
            login_oes(page)
            return get_available_subjects(page, departments=departments)

def export_available_subjects_to_csv(subjects: list[dict], output_path: str = None) -> str:
    if output_path is None:
        output_path = str(AVAILABLE_SUBJECTS_CSV)
    if not subjects:
        print("No available subjects to export.")
        return ""
        
    # Ensure parent directory exists
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
        
    # Ensure every subject has a 'dept' key (fallback to empty string)
    for subject in subjects:
        if "dept" not in subject:
            subject["dept"] = ""
            
    keys = ["dept", "code", "course_no", "unit", "title", "schedule", "type", "room", "teacher", "tally"]
    
    # Load existing subjects if the file exists
    existing_subjects = []
    if os.path.exists(output_path):
        try:
            with open(output_path, 'r', newline='', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    # Filter only fields we care about to match key list
                    cleaned_row = {k: row.get(k, "") for k in keys}
                    existing_subjects.append(cleaned_row)
        except Exception as e:
            print(f"Warning: Could not read existing available subjects from {output_path}: {e}")

    # Use a dictionary to merge and deduplicate.
    # Unique key: (code, schedule, type, room)
    # A freshly scraped subject code replaces all of its previous rows, so a
    # changed schedule/room/type cannot leave stale duplicates behind. Rows for
    # codes not included in this scrape are kept (e.g. partial department exports).
    def subject_key(sub):
        return (
            str(sub.get("code", "")).strip(),
            str(sub.get("schedule", "")).strip(),
            str(sub.get("type", "")).strip(),
            str(sub.get("room", "")).strip()
        )

    scraped_codes = {str(sub.get("code", "")).strip() for sub in subjects}
    new_keys = {subject_key(sub) for sub in subjects}

    merged = {}
    removed_list = []

    for sub in existing_subjects:
        key = subject_key(sub)
        if key[0] in scraped_codes and key not in new_keys:
            removed_list.append(sub)
            continue
        merged[key] = sub

    added_list = []
    updated_list = []

    # Overwrite with newly scraped subjects (preserves updated fields and adds new rows)
    for sub in subjects:
        key = subject_key(sub)
        if key not in merged:
            added_list.append(sub)
        else:
            old_sub = merged[key]
            field_changes = {}
            for field in ["dept", "course_no", "unit", "title", "teacher", "tally"]:
                old_val = str(old_sub.get(field, "")).strip()
                new_val = str(sub.get(field, "")).strip()
                if old_val != new_val:
                    field_changes[field] = (old_val, new_val)
            if field_changes:
                updated_list.append((sub, field_changes))
        
        merged[key] = sub
        
    # Convert back to list, preserving order or sorting by dept, title, code, schedule
    def sort_key(s):
        return (
            s.get("dept", ""),
            s.get("title", ""),
            s.get("code", ""),
            s.get("schedule", "")
        )
        
    deduped_subjects = sorted(merged.values(), key=sort_key)
    
    with open(output_path, 'w', newline='', encoding='utf-8') as output_file:
        dict_writer = csv.DictWriter(output_file, fieldnames=keys)
        dict_writer.writeheader()
        dict_writer.writerows(deduped_subjects)
        
    print(f"Exported {len(deduped_subjects)} available subjects to {output_path} (merged new scrape, was {len(existing_subjects)} existing, {len(removed_list)} stale removed)")
    
    if added_list or updated_list or removed_list:
        print("\n--- Changes to Available Subjects CSV ---")
        if removed_list:
            print(f"Removed {len(removed_list)} stale subjects (replaced by latest OES data):")
            for sub in removed_list:
                print(f"  - [{sub.get('dept', '')}] {sub.get('code', '')} - {sub.get('course_no', '')} ({sub.get('title', '')}) | Schedule: {sub.get('schedule', '')} | Room: {sub.get('room', '')} | Teacher: {sub.get('teacher', '')} | Tally: {sub.get('tally', '')}")
        if added_list:
            print(f"Added {len(added_list)} new subjects:")
            for sub in added_list:
                print(f"  + [{sub.get('dept', '')}] {sub.get('code', '')} - {sub.get('course_no', '')} ({sub.get('title', '')}) | Schedule: {sub.get('schedule', '')} | Room: {sub.get('room', '')} | Teacher: {sub.get('teacher', '')} | Tally: {sub.get('tally', '')}")
        if updated_list:
            print(f"Updated {len(updated_list)} subjects:")
            for sub, field_changes in updated_list:
                changes_str = ", ".join(f"{field}: '{old}' -> '{new}'" for field, (old, new) in field_changes.items())
                print(f"  ~ {sub.get('code', '')} - {sub.get('course_no', '')} ({sub.get('title', '')}) | Schedule: {sub.get('schedule', '')} | Room: {sub.get('room', '')} | Changes: {changes_str}")
        print("-----------------------------------------\n")
    else:
        print("\n--- Changes to Available Subjects CSV ---")
        print("No changes detected.")
        print("-----------------------------------------\n")

    return output_path
