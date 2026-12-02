"""Records a journey for you: the tool drives a real browser through steps you write in plain words and saves the whole session as a HAR recording.

That recording is then read exactly like one you upload, so search, add to cart, checkout and thank-you pages can be audited without leaving the tool.

Steps, one per line (anything else is ignored with a note):
    open https://example.com/            (a bare address also works)
    click Add to cart                    (a button or link by its visible text; css=.selector for a CSS selector)
    type css=#email = test@example.com   (fills a field with a TEST value you supply. Never use a real password.)
    press Enter
    wait 3                               (seconds, up to 20)
    scroll
    accept cookies                       (clicks a common accept button)

The tool never submits payment details on its own and only follows the steps you wrote. Every address is checked so the browser cannot be pointed at a private network.
"""
import json
import os
import re
import tempfile
import time

from . import evidence, log, pagecapture, site

MAX_STEPS = 40
TOTAL_SECONDS = 150
ACCEPT_TEXTS = ("accept all", "accept", "allow all", "i agree", "agree", "got it", "ok")


def parse_steps(text):
    """Turns the written steps into [(verb, arg)] and a list of notes about lines that were not understood."""
    steps, notes = [], []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^(open|go to|visit|goto)\s+(\S+)$", line, re.I)
        if m:
            steps.append(("open", m.group(2)))
        elif re.match(r"^https?://\S+$|^[\w.-]+\.[a-z]{2,}(/\S*)?$", line, re.I):
            steps.append(("open", line))
        elif re.match(r"^click\s+.+", line, re.I):
            steps.append(("click", line.split(None, 1)[1].strip()))
        elif re.match(r"^type\s+.+=.+", line, re.I):
            target, _, value = line.split(None, 1)[1].partition("=")
            steps.append(("type", (target.strip(), value.strip())))
        elif re.match(r"^press\s+\S+", line, re.I):
            steps.append(("press", line.split(None, 1)[1].strip()))
        elif re.match(r"^wait(\s+\d+)?$", line, re.I):
            n = re.findall(r"\d+", line)
            steps.append(("wait", min(20, int(n[0])) if n else 2))
        elif re.match(r"^scroll", line, re.I):
            steps.append(("scroll", ""))
        elif re.match(r"^accept( cookies)?$", line, re.I):
            steps.append(("accept", ""))
        else:
            notes.append(f"Line not understood and skipped: {line[:60]}")
    if len(steps) > MAX_STEPS:
        notes.append(f"Only the first {MAX_STEPS} steps are used.")
        steps = steps[:MAX_STEPS]
    return steps, notes


def parse_session(data):
    """A saved login for the recorded browser, so pages behind a sign-in can be audited without the tool ever seeing a password.
    Accepts a Playwright storage state ({"cookies": [...], "origins": [...]}, made with `npx playwright codegen --save-storage=auth.json URL` after you sign in)
    or a plain cookie export (a list of cookies from a browser extension). Returns (state dict, note). Raises ValueError for anything else."""
    try:
        raw = json.loads(data.decode("utf-8-sig") if isinstance(data, bytes) else data)
    except (ValueError, UnicodeDecodeError):
        raise ValueError("The saved session is not valid JSON.") from None
    cookies = raw.get("cookies") if isinstance(raw, dict) else raw
    origins = raw.get("origins", []) if isinstance(raw, dict) else []
    if not isinstance(cookies, list) or not all(isinstance(c, dict) for c in cookies):
        raise ValueError("The saved session should hold a list of cookies.")
    out = []
    for c in cookies[:500]:
        name, value = c.get("name"), c.get("value")
        dom = c.get("domain") or ""
        if not name or value is None or not (dom or c.get("url")):
            continue
        ck = dict(name=str(name), value=str(value), path=c.get("path") or "/", secure=bool(c.get("secure")), httpOnly=bool(c.get("httpOnly", c.get("httponly", False))))
        if dom:
            ck["domain"] = dom
        else:
            ck["url"] = c["url"]
        exp = c.get("expires", c.get("expirationDate"))
        if isinstance(exp, (int, float)) and exp > 0:
            ck["expires"] = exp
        ss = str(c.get("sameSite", "")).lower()
        ck["sameSite"] = {"strict": "Strict", "lax": "Lax", "none": "None", "no_restriction": "None"}.get(ss, "Lax")
        out.append(ck)
    if not out:
        raise ValueError("No usable cookies were found in the saved session.")
    return dict(cookies=out, origins=origins if isinstance(origins, list) else []), f"Using a saved login session with {len(out)} cookie(s). It is used only inside the recording browser and not kept."


def _locator(page, target):
    if target.lower().startswith("css="):
        return page.locator(target[4:]).first
    return page.get_by_text(target, exact=False).first


def record(text, progress=lambda m: None, session=None):
    """Runs the steps in a browser and returns (har result from evidence.analyze_har, notes). Raises pagecapture.BrowserUnavailable or ValueError.
    session is an optional saved login from parse_session()."""
    steps, notes = parse_steps(text)
    if not steps or steps[0][0] != "open":
        raise ValueError("Start with an address to open, for example: open https://www.example.com/")
    from playwright.sync_api import sync_playwright
    fd, har_path = tempfile.mkstemp(suffix=".har")
    os.close(fd)
    extra = dict(storage_state=session) if session else {}
    t0 = time.time()
    try:
        with sync_playwright() as p:
            browser = ctx = None
            remote = pagecapture.remote_browser_url()
            if remote:  # the admin's remote browser service, when this server has no browser of its own
                try:
                    browser = p.chromium.connect_over_cdp(remote, timeout=30000)
                    ctx = browser.new_context(record_har_path=har_path, record_har_content="omit", viewport=dict(width=1366, height=900), locale="en-US", **extra)
                    progress("Using the remote browser service")
                except Exception as e:  # noqa: BLE001
                    log.exception("journey_remote_failed", e)
                    browser = ctx = None
            if ctx is None:
                browser = pagecapture.launch_browser(p)
                ctx = browser.new_context(record_har_path=har_path, record_har_content="omit", viewport=dict(width=1366, height=900), locale="en-US", **extra)
            page = ctx.new_page()
            for i, (verb, arg) in enumerate(steps, 1):
                if time.time() - t0 > TOTAL_SECONDS:
                    notes.append(f"Stopped at step {i}: the time limit of {TOTAL_SECONDS} seconds was reached.")
                    break
                try:
                    if verb == "open":
                        url = site.normalize(arg)
                        site.check_public(url)
                        progress(f"Step {i}: opening {url}")
                        page.goto(url, wait_until="load", timeout=40000)
                        page.wait_for_timeout(3500)
                    elif verb == "click":
                        progress(f"Step {i}: clicking {arg}")
                        _locator(page, arg).click(timeout=8000)
                        page.wait_for_timeout(3000)
                    elif verb == "type":
                        progress(f"Step {i}: typing into {arg[0]}")
                        _locator(page, arg[0]).fill(arg[1], timeout=8000)
                    elif verb == "press":
                        page.keyboard.press(arg)
                        page.wait_for_timeout(2500)
                    elif verb == "wait":
                        page.wait_for_timeout(int(arg) * 1000)
                    elif verb == "scroll":
                        for _ in range(6):
                            page.mouse.wheel(0, 900)
                            page.wait_for_timeout(300)
                    elif verb == "accept":
                        done = False
                        for t in ACCEPT_TEXTS:
                            try:
                                loc = page.get_by_role("button", name=re.compile(rf"^\s*{re.escape(t)}", re.I)).first
                                if loc.count() and loc.is_visible():
                                    loc.click(timeout=2500)
                                    done = True
                                    break
                            except Exception:  # noqa: BLE001
                                continue
                        if not done:
                            notes.append(f"Step {i}: no cookie accept button was found.")
                        page.wait_for_timeout(2500)
                except site.BlockedAddress as e:
                    notes.append(f"Step {i}: address not allowed ({e}).")
                    break
                except Exception as e:  # noqa: BLE001
                    notes.append(f"Step {i} ({verb} {arg if isinstance(arg, str) else arg[0]}) did not work: {str(e).splitlines()[0][:90]}")
            ctx.close()
            browser.close()
        with open(har_path, "rb") as f:
            data = f.read()
    finally:
        try:
            os.remove(har_path)
        except OSError:
            pass
    log.event("journey_recorded", steps=len(steps), bytes=len(data))
    return evidence.analyze_har(data, "recorded-journey.har"), notes
