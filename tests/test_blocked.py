"""A site that refuses automated visits: nothing is scored, and a site owner's allowlist key lets the audit in without reaching third parties."""
import http.server
import threading

import pytest
from streamlit.testing.v1 import AppTest

from conftest import ROOT
from gga import pagecapture, workflow


def test_blocked_result_shows_routes_and_no_score(monkeypatch):
    monkeypatch.delenv("GGA_REDIRECT_URI", raising=False)
    page = dict(url="https://shop.example/", limited=False, blocked="The site answered with HTTP 403. What follows may differ.", root=None, findings=[], cap=None, an=None, containers={})
    plan = dict(lines=["x"], scopes=["page"], urls=[page["url"]], accounts=[], gtm_ids=[], ga4_ids=[], device="desktop", consent=False, focus="", lens="media")
    at = AppTest.from_file(str(ROOT) + "/views/ask.py", default_timeout=120)
    at.session_state["ask_result"] = dict(plan=plan, pages=[page], containers=None, ga4=None, account=None, notes=[], when="now", evidence=None, lens="media")
    at.run()
    assert not at.exception
    assert any("refused this automated visit" in w.value for w in at.warning)
    assert not [b for b in at.button if "Build" in (b.label or "")]


@pytest.mark.browser
def test_allowlist_key_opens_the_site_and_stays_off_third_parties(browser_ready):
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            port = self.server.server_port
            if self.headers.get("Host", "").startswith("localhost"):  # stands in for a third party
                seen.append(self.headers.get("x-audit-key"))
                self.send_response(200)
                self.end_headers()
                return
            ok = self.headers.get("x-audit-key") == "k1"
            self.send_response(200 if ok else 403)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write((f'<title>Shop</title><img src="http://localhost:{port}/p.gif">' if ok else "<title>Access Denied</title>").encode())

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_port}/"
        refused = pagecapture.capture(url, wait_s=2, scroll=False, allow_private=True)
        allowed = pagecapture.capture(url, wait_s=2, scroll=False, allow_private=True, audit_key="k1")
    finally:
        srv.shutdown()
    assert workflow.bot_block(refused) and not workflow.bot_block(allowed)
    assert allowed["title"] == "Shop" and seen and set(seen) == {None}
