import json

from conftest import DOC, GA4, GTM, doc_request, make_capture, req
from gga import knowledge, pagechecks, pageanalysis

HTML = """<!doctype html><html lang="en"><head>
<title>Example Bank - Personal Banking, Loans, Accounts, Cards, Investment | Example Bank</title>
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=0">
<script type="application/ld+json">{"@context":"https://schema.org","@type":"BankOrCreditUnion","name":"Example"}</script>
<script type="application/ld+json">{ not json }</script>
</head><body>
<h1>One</h1><h3>Skipped a level</h3>
<a href="/x"><i class="icon"></i></a><a href="/y">Visible text</a><a href="/z" aria-label="Search"><i></i></a>
<button><svg></svg></button>
<img src="/a.png"><img src="/b.png" alt="B" width="10" height="10">
<video autoplay></video>
</body></html>"""

CSP = ("default-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline' 'unsafe-eval' cdn.vendor.com; "
       "script-src-elem 'self' jsonip.com www.googletagmanager.com; object-src 'none'")


def run(cap):
    an = pageanalysis.analyze(cap)
    return {f["check"]: f for f in pagechecks.findings(cap, an)}, an


def page(**kw):
    base = dict(html=HTML, lang="en", title="x", meta=[["description", "d" * 200], ["og:title", "t"]],
                links={"canonical": "https://shop.example.com/"},
                doc_headers={"strict-transport-security": "max-age=3600", "content-security-policy": CSP, "x-dispatcher": "d1",
                             "x-xss-protection": "1; mode=block", "server": "nginx/1.18.0"})
    base.update(kw)
    return make_capture([doc_request(), req(GTM, initiator_type="script", initiator_url=DOC, start=100),
                         req(GA4.format(en="page_view") + "&gcd=13l3l3l3l1l1", type="Ping", start=500, method="POST")], **base)


def test_decode_gcd_reads_the_five_signal_letters():
    assert pagechecks.decode_gcd("13l3l3l3l1l1") == {"ad_storage": "l", "analytics_storage": "l", "ad_user_data": "l", "ad_personalization": "l", "other": "l"}
    assert pagechecks.decode_gcd("garbage") == {}


def test_consent_mode_unset_without_a_consent_tool_is_a_warning():
    f, _ = run(page())
    assert f["Consent Mode state"]["status"] == "WARN" and "gcd=13l3l3l3l1l1" in f["Consent Mode state"]["detail"]


def test_consent_mode_with_real_defaults_passes():
    cap = page()
    cap["requests"][2]["url"] = cap["requests"][2]["url"].replace("13l3l3l3l1l1", "13p3p3p3p1p1")
    f, _ = run(cap)
    assert f["Consent Mode state"]["status"] == "PASS"


def test_weak_csp_hsts_and_disclosure_headers():
    f, _ = run(page())
    assert f["CSP strength"]["status"] == "WARN"
    assert "unsafe-eval" in f["CSP strength"]["detail"] and "unsafe-inline" in f["CSP strength"]["detail"]
    assert f["HSTS strength"]["status"] == "WARN"
    assert "x-dispatcher" in f["Server information headers"]["detail"] and "nginx/1.18.0" in f["Server information headers"]["detail"]
    assert f["Deprecated headers"]["status"] == "INFO"
    assert f["IP lookup services"]["status"] == "INFO" and "jsonip.com" in f["IP lookup services"]["detail"]


def test_strict_csp_with_nonce_passes():
    strict = "default-src 'self'; script-src 'nonce-abc' 'strict-dynamic'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'"
    f, _ = run(page(doc_headers={"content-security-policy": strict, "strict-transport-security": "max-age=63072000; includeSubDomains; preload"}))
    assert f["CSP strength"]["status"] == "PASS" and f["HSTS strength"]["status"] == "PASS"


def test_ip_lookup_call_is_a_warning():
    cap = page()
    cap["requests"].append(req("https://jsonip.com/", type="XHR"))
    f, _ = run(cap)
    assert f["IP lookup services"]["status"] == "WARN"


def test_seo_and_accessibility_findings_from_html():
    f, _ = run(page())
    assert f["Title tag"]["status"] == "WARN" and f["Meta description"]["status"] == "INFO"
    assert f["Open Graph tags"]["status"] == "WARN" and "og:image" in f["Open Graph tags"]["detail"]
    assert f["Structured data"]["status"] == "WARN" and "not valid JSON" in f["Structured data"]["detail"]
    assert f["Heading order"]["status"] == "INFO"
    assert f["Pinch-zoom allowed"]["status"] == "WARN"
    assert f["Image alt text"]["status"] == "WARN" and "1 of 2" in f["Image alt text"]["detail"]
    assert f["Unlabelled links and buttons"]["detail"].startswith("2 of 4")  # empty icon link and the empty button


def test_clean_page_passes_seo_checks():
    html = ('<html lang="en"><head><title>Home</title><meta name="viewport" content="width=device-width, initial-scale=1"></head>'
            '<body><h1>Hi</h1><h2>Sub</h2><a href="/">Home</a><img src="a.png" alt="a" width="1" height="1"></body></html>')
    meta = [["description", "A short description."], ["og:title", "t"], ["og:description", "d"], ["og:image", "i"], ["og:url", "u"]]
    f, _ = run(page(html=html, meta=meta, doc_headers={}))
    for c in ("Title tag", "Meta description", "Open Graph tags", "Heading structure", "Pinch-zoom allowed", "Image alt text", "Unlabelled links and buttons"):
        assert f[c]["status"] == "PASS", c


def test_datalayer_quality_checks():
    pushes = [{"v": {"event": "gtm.click"}}] * 7 + [{"v": {"event": "Select Card"}}, {"v": {"event": "cta_click", "email": "a@b.com"}},
                                                    {"v": {"event": "gtm.load"}}]
    f, _ = run(page(datalayer=pushes))
    assert f["dataLayer auto-event noise"]["status"] == "WARN"
    assert f["dataLayer event naming"]["status"] == "WARN" and "Select Card" in f["dataLayer event naming"]["detail"]
    assert f["dataLayer page context"]["status"] == "WARN"
    assert f["dataLayer personal data"]["status"] == "FAIL" and "email" in f["dataLayer personal data"]["detail"]


def test_datalayer_with_page_context_passes():
    f, _ = run(page(datalayer=[{"v": {"page_type": "home", "language": "en"}}, {"v": {"event": "cta_click"}}]))
    assert f["dataLayer page context"]["status"] == "PASS"
    assert f["dataLayer personal data"]["status"] == "PASS"


def test_malformed_input_never_raises_and_every_check_has_a_guide():
    for cap in (page(html=None, meta=None, links=None, datalayer=[{"v": None}, {}]), page(html="<<<>>><a><button>", doc_headers={})):
        f, _ = run(cap)
        for x in f.values():
            assert knowledge.guide(x["check"]), x["check"]
            assert x["status"] in {"PASS", "WARN", "FAIL", "INFO", "ERROR"}


def test_to_findings_includes_the_extra_checks():
    cap = page()
    names = {f["check"] for f in pageanalysis.to_findings(cap, pageanalysis.analyze(cap))}
    assert {"Consent Mode state", "CSP strength", "Title tag", "Pinch-zoom allowed"} <= names


def test_a_failing_group_is_reported_as_an_error_not_a_crash(monkeypatch):
    def boom(cap, an):
        raise RuntimeError("bad")
    monkeypatch.setattr(pagechecks, "GROUPS", [boom, pagechecks.check_seo])
    cap = page()
    out = pagechecks.findings(cap, pageanalysis.analyze(cap))
    assert any(x["check"] == "Extra page checks" and x["status"] == "ERROR" for x in out)
    assert any(x["check"] == "Title tag" for x in out)
    json.dumps(out)


def test_exact_live_dom_counts_win_over_the_saved_html():
    dom = dict(nodes=8564, imgs=535, imgsNoAlt=1, imgsNoDim=516, headings=[1] + [2] * 89 + [3] * 138, controls=300, unlabelled=170,
               autoplay=0, videos=3, ld=[], viewport="width=device-width")
    f, _ = run(page(dom=dom, html="<html></html>"))
    assert f["DOM size"]["status"] == "WARN" and "8564" in f["DOM size"]["detail"]
    assert f["Image dimensions"]["status"] == "WARN" and "516 of 535" in f["Image dimensions"]["detail"]
    assert f["Unlabelled links and buttons"]["status"] == "WARN" and f["Heading structure"]["status"] == "PASS"
    assert "minimum" not in f["Image alt text"]["detail"]


def test_counts_from_truncated_html_say_they_are_minimums():
    html = HTML + "<!-- " + "x" * 600_000 + " -->"
    f, _ = run(page(html=html))
    assert "minimum" in f["Image alt text"]["detail"]
