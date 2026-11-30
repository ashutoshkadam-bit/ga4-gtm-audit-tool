import json

from conftest import DOC, GA4, GTM, doc_request, make_capture, req
from gga import gtmjs, pageanalysis, query, workflow

CONTAINER_JS = 'window.x=1;var data = {"resource": {"version":"42","macros":[{"function":"__e"},{"function":"__v","vtp_name":"gtm.elementUrl"},' \
               '{"function":"__v","vtp_name":"user.id"},{"function":"__c","vtp_value":"G-TEST123456"},{"function":"__u","vtp_component":"HOST"}],' \
               '"tags":[{"function":"__googtag","vtp_tagId":"G-TEST123456","tag_id":1},{"function":"__gaawe","vtp_eventName":"purchase","tag_id":2},' \
               '{"function":"__html","vtp_html":"<script>fbq(\'init\',\'1234567890123\')<\\/script>","tag_id":3}],' \
               '"predicates":[{"function":"_eq","arg0":["macro",0],"arg1":"gtm.js"},{"function":"_eq","arg0":["macro",0],"arg1":"purchase"}],' \
               '"rules":[[["if",0],["add",0]],[["if",1],["add",1]]]},"runtime":[[50,"x"]]};'


def container():
    return gtmjs.parse_published(CONTAINER_JS, "GTM-TEST123")


def page(extra=(), **kw):
    reqs = [doc_request(), req(GTM, initiator_type="script", initiator_url=DOC, start=100), req(GA4.format(en="page_view"), type="Ping", start=500, method="POST"), *extra]
    return make_capture(reqs, **kw)


def build(cap, **kw):
    an = pageanalysis.analyze(cap)
    return workflow.build(cap, an, pageanalysis.to_findings(cap, an), **kw), an


def find(n, key):
    if n["key"] == key:
        return n
    for c in n["children"]:
        r = find(c, key)
        if r:
            return r
    return None


def test_published_container_is_read_into_tags_variables_and_events():
    c = container()
    assert c["version"] == "42" and c["counts"]["tags"] == 3
    assert {t["label"] for t in c["tags"]} >= {"Google tag", "GA4 Event", "Custom HTML"}
    assert [v["label"] for v in c["system_variables"]] == ["Event", "Data Layer Variable"]  # Event and gtm.* are system defined
    assert any(v["detail"] == "user.id" for v in c["variables"])
    assert c["events"] == ["gtm.js", "purchase"] and "G-TEST123456" in c["ids"]["ga4"] and "1234567890123" in c["ids"]["fbq"]
    assert next(t for t in c["tags"] if t["detail"] == "purchase")["events"] == ["purchase"]


def test_unreadable_container_does_not_crash():
    c = gtmjs.parse_published("garbage", "GTM-X")
    assert c["notes"] and c["tags"] == []
    assert gtmjs.parse_published('"resource": {"macros": [', "GTM-X")["notes"]


def test_api_version_gives_names_and_built_in_variables():
    v = dict(containerVersionId="7", name="Live", builtInVariable=[dict(type="pageUrl"), dict(type="clickText")],
             trigger=[dict(triggerId="1", name="All Pages", type="pageview")], variable=[dict(name="User ID", type="v", parameter=[dict(key="name", value="user.id")])],
             tag=[dict(name="GA4 config", type="googtag", firingTriggerId=["1"], parameter=[dict(key="tagId", value="G-AAAAAAAAAA")], paused=True)])
    c = gtmjs.from_api(v, "GTM-API1")
    assert [s["label"] for s in c["system_variables"]] == ["Page URL", "Click Text"]
    assert c["tags"][0]["triggers"] == ["All Pages"] and c["tags"][0]["paused"] and c["datalayer_vars"] == ["user.id"]


def test_tree_has_every_section_in_order_and_flags_a_healthy_page():
    root, _ = build(page(gtm_runtime=["GTM-TEST123"]), containers={"GTM-TEST123": container()})
    keys = [c["key"] for c in root["children"]]
    assert keys[:3] == ["page", "health", "tags"] and {"ga4", "vendors", "datalayer", "network", "security", "console", "privacy", "performance", "findings"} <= set(keys)
    assert find(root, "health")["status"] == "PASS"
    gtm = find(root, "gtm_GTM-TEST123")
    assert {c["key"] for c in gtm["children"]} >= {"c_sysvars", "c_vars", "c_triggers", "c_tags", "c_ids", "c_declared"}
    assert find(root, "ga4_G-TEST123456")["status"] in ("PASS", "INFO")


def test_container_that_downloaded_but_did_not_start_is_flagged():
    root, _ = build(page(gtm_runtime=[]))
    assert find(root, "gtm_GTM-TEST123")["status"] == "WARN" and find(root, "health")["status"] == "WARN"


def test_declared_ga4_id_without_a_hit_is_flagged():
    c = container()
    c["ids"]["ga4"] = ["G-TEST123456", "G-NEVERSENT01"]
    root, _ = build(page(), containers={"GTM-TEST123": c})
    assert find(root, "c_declared")["status"] == "WARN"


def test_csp_violations_blocked_requests_and_policy_gaps_are_reported():
    csp = {"content-security-policy": "default-src 'self'; script-src 'self' https://www.googletagmanager.com"}
    blocked = req("https://www.google-analytics.com/g/collect?v=2&tid=G-TEST123456&en=page_view", type="Ping", status=None, error="net::ERR_BLOCKED_BY_CLIENT", start=700)
    blocked["blocked_reason"] = "csp"
    cap = page([blocked], doc_headers=csp, csp=[dict(directive="connect-src", blocked="https://www.google-analytics.com/g/collect", source=DOC, disposition="enforce")])
    root, an = build(cap)
    sec = find(root, "security")
    assert sec["status"] == "WARN" and find(root, "csp_violations")["status"] == "WARN"
    assert find(root, "csp_gaps") and any("google-analytics.com" in r[0] for r in find(root, "csp_gaps")["table"]["rows"])
    f = {x["check"]: x for x in workflow.extra_findings(cap, an)}
    assert f["CSP violations"]["status"] == "WARN" and f["Tracking requests failing"]["status"] == "FAIL"


def test_failures_are_grouped_by_cause_and_tracking_failures_stand_out():
    cap = page([req("https://bad.example.net/x.js", status=None, error="net::ERR_NAME_NOT_RESOLVED", start=800),
                req("https://shop.example.com/missing.png", type="Image", status=404, start=810),
                req("https://shop.example.com/api", type="XHR", status=503, start=820)])
    root, _ = build(cap)
    titles = [c["title"] for c in find(root, "failures")["children"]]
    assert any("DNS" in t for t in titles) and any("4xx" in t for t in titles) and any("5xx" in t for t in titles)
    assert workflow.failure_cause(req(DOC, status=200)) == ""
    assert workflow.failure_cause(req(DOC, status=None, error="net::ERR_ABORTED")) == ""


def test_csp_parser_and_host_matching():
    p = workflow.parse_csp("default-src 'self'; script-src 'self' *.google.com https://www.googletagmanager.com; img-src *")
    assert workflow.host_allowed(p, "script-src", "www.googletagmanager.com", "a.com") is True
    assert workflow.host_allowed(p, "script-src", "maps.google.com", "a.com") is True
    assert workflow.host_allowed(p, "script-src", "evil.com", "a.com") is False
    assert workflow.host_allowed(p, "connect-src", "x.com", "a.com") is False  # falls back to default-src
    assert workflow.host_allowed(p, "img-src", "x.com", "a.com") is True
    assert workflow.host_allowed({}, "script-src", "x.com", "a.com") is None


def test_datalayer_section_has_events_commands_keys_and_the_full_timeline():
    dl = [dict(t=10, v={"event": "page_ready", "user": {"id": 1}}), dict(t=20, v=["config", "G-TEST123456", {"send_page_view": False}]),
          dict(t=30, v={"event": "purchase", "ecommerce": {"items": [{"item_id": "a"}]}}, pre=False)]
    root, _ = build(page(datalayer=dl))
    d = find(root, "datalayer")
    assert [c["key"] for c in d["children"]] == ["dl_events", "dl_gtag", "dl_ecom", "dl_keys", "dl_timeline"]
    assert len(find(root, "dl_timeline")["table"]["rows"]) == 3


def test_focus_words_move_that_section_first():
    cap = page()
    an = pageanalysis.analyze(cap)
    root = workflow.build(cap, an, focus=["security", "network"])
    assert [c["key"] for c in root["children"]][:3] == ["page", "security", "network"]


def test_exports_cover_the_whole_tree_and_escape_html():
    cap = page(title="<script>x</script>")
    root, _ = build(cap, containers={"GTM-TEST123": container()})
    html_ = workflow.to_html(root, dict(when="today")).decode()
    assert "<script>x</script>" not in html_.split("<h1>")[0] and "Full audit of" in html_ and "Search this report" in html_
    md = workflow.to_markdown(root)
    assert "System defined" in md and "Google Tag Manager container GTM-TEST123" in md
    rows = workflow.to_rows(root)
    assert rows[0]["level"] == 0 and any(r["path"].count(" > ") >= 3 for r in rows)
    json.dumps(workflow.to_rows(root))


def test_container_only_report_without_a_page():
    root = workflow.build_containers({"GTM-TEST123": container()})
    assert find(root, "gtm_GTM-TEST123") and find(root, "c_tags")["table"]["rows"]


def test_page_that_failed_to_load_still_builds():
    cap = make_capture([], nav_error="the page did not finish loading in time", status=None)
    an = pageanalysis.analyze(cap)
    root = workflow.build(cap, an, pageanalysis.to_findings(cap, an))
    assert root["children"][0]["status"] == "FAIL"
    assert workflow.extra_findings(cap, an) == []


# ---------------------------------------------------------------- the search bar
def test_query_finds_pages_ids_topics_and_device():
    p = query.parse("Audit https://www.example.com/shop fully, GTM-ABC1234 and G-ABCDE12345 on mobile; show CSP blocks and network errors and the dataLayer")
    assert p["urls"] == ["https://www.example.com/shop"] and p["gtm_ids"] == ["GTM-ABC1234"] and p["ga4_ids"] == ["G-ABCDE12345"]
    assert p["device"] == "mobile" and p["full"] and {"security", "network", "datalayer"} <= set(p["focus"])
    assert p["scopes"] == ["page"] and not p["empty"]


def test_query_accepts_a_bare_domain_but_not_file_names():
    assert query.parse("check example.co.uk")["urls"] == ["https://example.co.uk"]
    assert query.parse("why is gtm.js and analytics.js slow, e.g. today")["urls"] == []


def test_query_container_and_ga4_without_a_url():
    p = query.parse("is GTM-ABC1234 ok")
    assert p["scopes"] == ["container"]
    p = query.parse("why does G-ABCDE12345 get no purchase events")
    assert p["scopes"] == ["ga4"] and "ga4" in p["focus"]
    assert query.parse("audit property 123456789")["property_ids"] == ["123456789"]


def test_query_account_audits():
    p = query.parse('audit all gtm containers for accounts "Rustomjee", 5th Quarter')
    assert "account" in p["scopes"] and p["only"] == "gtm" and "Rustomjee" in p["accounts"]
    p = query.parse("audit everything in all my ga4 properties")
    assert p["scopes"] == ["account"] and p["only"] == "ga4" and p["accounts"] == []


def test_query_with_nothing_actionable_is_empty():
    assert query.parse("")["empty"] and query.parse("hello there")["empty"]


# ---------------------------------------------------------------- bot protection and browser identity
def test_bot_challenge_pages_are_reported_not_hidden():
    cap = make_capture([doc_request(status=403)], status=403, title="Just a moment...", doc_headers={"server": "cloudflare", "cf-mitigated": "challenge"})
    an = pageanalysis.analyze(cap)
    f = {x["check"]: x for x in workflow.extra_findings(cap, an)}
    assert f["Bot protection"]["status"] == "WARN" and "Cloudflare" in f["Bot protection"]["detail"]
    assert workflow.bot_block(page()) == ""


def test_user_agent_never_says_headless_and_hints_match():
    from gga import pagecapture
    ua = pagecapture.realistic_user_agent("131.0.6778.33", "Mozilla/5.0 HeadlessChrome/131")
    assert "Headless" not in ua and "Chrome/131" in ua
    own = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.6723.58 Safari/537.36"
    assert pagecapture.realistic_user_agent("131.0", own) == own
    meta = pagecapture.ua_metadata(own)
    assert meta["platform"] == "macOS" and meta["brands"][1]["version"] == "130" and not meta["mobile"]


def test_own_chrome_can_only_be_reached_on_this_computer():
    import pytest
    from gga import pagecapture
    with pytest.raises(pagecapture.BrowserUnavailable):
        pagecapture.capture("https://example.com", attach_url="http://203.0.113.5:9222")


def test_remote_browser_address_comes_only_from_the_admin_secret(monkeypatch):
    from gga import pagecapture
    monkeypatch.delenv("GGA_REMOTE_BROWSER", raising=False)
    assert pagecapture.remote_browser_url() == ""
    monkeypatch.setenv("GGA_REMOTE_BROWSER", " wss://browser.example/?token=x ")
    assert pagecapture.remote_browser_url() == "wss://browser.example/?token=x"
