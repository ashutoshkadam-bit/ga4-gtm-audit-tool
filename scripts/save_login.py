"""Saves a login for the audit tool without the tool ever seeing your password.

    python scripts/save_login.py https://www.example.com/login

A real browser window opens. Sign in yourself (including any code or captcha). When you are done, come back to this window and press Enter.
The session (cookies and local storage) is written to login-session.json. Upload that file under "Saved login session" in Audit anything,
and the journey recorder will visit the pages behind the sign-in as you. Delete the file when you are finished: anyone who has it can act as you.
Use a test account where you can.
"""
import sys

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("Playwright is not installed. Run:  pip install playwright   then   python -m playwright install chromium")

url = sys.argv[1] if len(sys.argv) > 1 else "about:blank"
out = sys.argv[2] if len(sys.argv) > 2 else "login-session.json"
with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    ctx = browser.new_context(viewport=None)
    page = ctx.new_page()
    page.goto(url)
    input("Sign in in the browser window, then press Enter here to save the session... ")
    ctx.storage_state(path=out)
    browser.close()
print(f"Saved {out}. Upload it in the tool, and delete it when you are done.")
