import json

from gga import consultant, deck, lenses


def R(url, post="", phase="load", status=200):
    return dict(url=url, post=post, phase=phase, status=status)


CAP = dict(requests=[
    R("https://www.facebook.com/tr/?id=111&ev=Purchase&cd[value]=10&cd[currency]=INR"),
    R("https://www.facebook.com/tr/?id=222&ev=Foo&eid=abc"),
    R("https://www.googleadservices.com/pagead/conversion/123/?label=xyz&value=5&currency_code=INR"),
    R("https://analytics.tiktok.com/api/v2/pixel/act", post=json.dumps(dict(event="CompletePayment", event_id="e1", pixel_code="TT1", properties=dict(value=1, currency="INR")))),
    R("https://js.appboycdn.com/web-sdk/4.0/braze.min.js"),
    R("https://api.segment.io/v1/t?email=a@b.com"),
    R("https://ct.pinterest.com/v3/?tid=9&event=checkout", status=500),
], cookies=[dict(name="_fbp"), dict(name="ajs_user_id")], datalayer=[dict(v=dict(event="purchase", user_id="u1"), t=1)])
AN = dict(page_host="x.com", hits=dict(ga4=[dict(en="purchase")]))
PAGES = [dict(url="https://x.com", cap=CAP, an=AN)]
EV = dict(events=[dict(events=[["page_view", "10"], ["purchase", "2"]], hosts=[], streams=[])])


def test_media_checks_read_real_platform_requests():
    la = lenses.analyze("media", PAGES, EV, {})
    c = {f["check"]: f for f in la["findings"]}
    assert c["Meta Purchase value and currency"]["status"] == "PASS"
    assert c["Meta event ID for deduplication"]["status"] == "WARN" and c["Meta pixel IDs"]["status"] == "WARN"
    assert c["Meta custom event names"]["status"] == "WARN"
    assert c["Google Ads transaction ID"]["status"] == "WARN"
    assert c["Google click ID cookie"]["status"] == "WARN"
    assert c["Media event coverage in export"]["status"] == "WARN"
    assert c["Media pixel requests failing"]["status"] == "WARN"
    assert {h["platform"] for h in lenses.media_hits(CAP)} >= {"Meta Pixel", "Google Ads", "TikTok Pixel", "Pinterest Tag"}


def test_clm_checks_and_identity():
    la = lenses.analyze("clm", PAGES, EV, {})
    c = {f["check"]: f for f in la["findings"]}
    assert c["Identity signal"]["status"] == "PASS"
    assert c["Personal data in CLM request URLs"]["status"] == "WARN"
    assert c["CLM event coverage in export"]["status"] == "WARN"
    assert c["CLM tools before consent"]["status"] == "WARN"


def test_lens_reports_filter_and_render():
    for lens in ("full", "media", "clm"):
        la = lenses.analyze(lens, PAGES, EV, {})
        F = [dict(scope="PAGE", account="", entity="x", entity_id="", check="Image alt text", status="WARN", detail="d")]
        doc = consultant.build(F, dict(url="https://x.com"), CAP, AN, {}, dict(lens=lens, lens_sections=la["sections"], lens_findings=la["findings"]))
        md = consultant.to_markdown(doc)
        assert ("Media team view" in md) == (lens in ("full", "media")) and ("CLM team view" in md) == (lens in ("full", "clm"))
        assert (("Image alt text" in {i["check"] for i in doc["issues"]}) == (lens == "full"))
        assert consultant.to_pdf(doc)[:4] == b"%PDF" and deck.to_pptx(doc)


def _har():
    def e(url, mime="text/html", status=200, post="", t="2026-01-01T00:00:00.000Z"):
        return dict(startedDateTime=t, time=50, request=dict(method="POST" if post else "GET", url=url, cookies=[], headers=[], postData=dict(text=post) if post else None),
                    response=dict(status=status, headers=[dict(name="Content-Type", value=mime)], content=dict(mimeType=mime), cookies=[dict(name="_fbp")], bodySize=10), _resourceType="document" if mime == "text/html" else "xhr")
    return json.dumps(dict(log=dict(entries=[
        e("https://shop.com/"), e("https://shop.com/cart"), e("https://shop.com/checkout"),
        e("https://www.facebook.com/tr/?id=1&ev=InitiateCheckout&eid=a", "image/gif"),
        e("https://shop.com/thank-you"), e("https://www.facebook.com/tr/?id=1&ev=Purchase&eid=b&cd[value]=9&cd[currency]=INR", "image/gif"),
        e("https://sgtm.shop.com/g/collect?v=2&tid=G-1&en=purchase", "text/plain")]))).encode()


def test_har_recording_feeds_the_team_views():
    from gga import evidence
    h = evidence.analyze_har(_har(), "j.har")
    assert h["requests"] == 7 and any(u.endswith("/thank-you") for u in h["pages"])
    pages = [dict(url=h["cap"]["final_url"], cap=h["cap"], an=h["an"], visited=h["pages"])]
    la = lenses.analyze("media", pages, {}, {})
    c = {f["check"]: f for f in la["findings"]}
    assert c["Meta Purchase value and currency"]["status"] == "PASS" and c["Meta event ID for deduplication"]["status"] == "PASS"
    assert c["Server-side tagging signal"]["status"] == "PASS"
    md = "\n".join(str(b) for b in la["sections"][0][1])
    assert "shop.com/thank-you" in md
    import pytest
    with pytest.raises(ValueError):
        evidence.analyze_har(b"nope")


def test_platform_export_shows_server_side_gap_and_journey_pick():
    from gga import evidence
    csv_ = "Event name,Connection method,Count\nPurchase,Browser,100\nPurchase,Server,80\nLead,Browser,40\n"
    r = evidence.analyze_platform_csv(csv_.encode(), "meta-events-manager.csv")
    c = {f["check"]: f for f in r["findings"]}
    assert r["platform"] == "Meta" and c["Meta server-side events"]["status"] == "PASS" and "Lead" in r["browser_only"]
    urls = ["https://x.com/", "https://x.com/cart", "https://x.com/checkout/pay", "https://x.com/order-confirmation", "https://x.com/blog/a"]
    chosen, note, missing = evidence.pick_journey(urls)
    assert "https://x.com/cart" in chosen and "Search" in missing and "HAR" in note
    assert lenses.find_email("name=hero@2x.webp") is None and lenses.find_email("e=a@b.com")


def test_server_container_export_flags_meta_tag_settings():
    from gga import evidence
    exp = dict(containerVersion=dict(container=dict(publicId="GTM-SRV", name="Server", usageContext=["SERVER"]),
                                     client=[dict(name="GA4", type="gaaw_client", clientId="1")],
                                     tag=[dict(name="Meta CAPI", type="cvt_abc", firingTriggerId=["2"], tagId="1", parameter=[
                                         dict(type="TEMPLATE", key="pixelId", value="123"), dict(type="TEMPLATE", key="accessToken", value="EAAB" + "x" * 40),
                                         dict(type="TEMPLATE", key="testId", value="TEST123"), dict(type="TEMPLATE", key="useOptimisticScenario", value="true")]),
                                          dict(name="No trigger", type="sgtmgaaw", tagId="2", parameter=[])],
                                     trigger=[dict(name="All", type="ALWAYS", triggerId="2")], variable=[]))
    f, cont = evidence.export_container(json.dumps(exp), "server.json")
    c = {x["check"]: x for x in f}
    assert cont["server"]["meta_tags"] == 1 and cont["server"]["clients"] == ["gaaw_client"]
    for k in ("Meta test event code left on", "Access token stored in the container", "Meta optimistic scenario", "Meta server tag ignores consent", "Server tags with no trigger"):
        assert c[k]["status"] == "WARN", k
    la = lenses.analyze("media", [], {}, {"GTM-SRV": cont})
    assert "Server containers read" in "\n".join(str(b) for b in la["sections"][0][1])


def test_platform_reader_handles_other_layouts():
    from gga import evidence
    wide = "Event,Browser events,Server events,Deduplication rate\nPurchase,100,90,85%\nLead,50,0,0%\n"
    r = evidence.analyze_platform_csv(wide.encode(), "meta.csv")
    assert r["by_source"]["server"] == 90 and "Lead" in r["browser_only"]
    google = "Conversion action,Conversion source,All conv.\nPurchase,Website,12\nPurchase,Import,4\n"
    g = evidence.analyze_platform_csv(google.encode(), "google-ads.csv")
    assert g["platform"] == "Google Ads" and g["by_source"]["server"] == 4
    odd = "Thing;Where from;Qty\nAddToCart;server;5\nAddToCart;browser;9\n"
    o = evidence.analyze_platform_csv(odd.encode(), "x.csv")
    assert o["notes"] and o["by_source"].get("server") == 5


def test_har_quality_and_journey_steps():
    from gga import evidence, journey
    h = evidence.analyze_har(_har(), "j.har")
    assert h["quality"]["stages"] and "Recording coverage" in {f["check"] for f in h["findings"]}
    steps, notes = journey.parse_steps("open https://x.com\naccept cookies\nclick Add to cart\ntype css=#q = shoes\nwait 99\nbogus line")
    assert [s[0] for s in steps] == ["open", "accept", "click", "type", "wait"] and steps[-1][1] == 20 and notes


def test_filter_for_lens_keeps_team_areas_only():
    from gga import consultant
    fs = [dict(check="media_pixels_missing", status="FAIL"), dict(check="zzz_unknown", status="FAIL")]
    assert len(consultant.filter_for_lens(fs, "full")) == 2
    assert len(consultant.filter_for_lens(fs, "media")) <= 2
    assert all(consultant._meta(f["check"])[0] in lenses.LENS_AREAS["media"] for f in consultant.filter_for_lens(fs, "media"))


def test_braze_eu_sdk_host_detected():
    cap = dict(requests=[dict(url="https://sdk.fra-01.braze.eu/api/v3/data", host="sdk.fra-01.braze.eu", type="XHR", method="POST", third_party=True)], cookies=[], console=[])
    assert any(h["platform"] == "Braze" for h in lenses.clm_hits(cap))


def _req(u, t="XHR"):
    from urllib.parse import urlparse
    return dict(url=u, host=urlparse(u).netloc, type=t, method="POST", third_party=True)


def test_server_side_no_false_positive_on_other_domain_or_words_in_path():
    cap = dict(requests=[_req("https://mosaic01.ztat.net/api/tracking-server-time"), _req("https://events.other.co.uk/x"), _req("https://img.cdn.net/tagging.js")], cookies=[], console=[])
    assert lenses.server_side([dict(cap=cap, an=dict(page_host="www.zalando.co.uk"))]) == []


def test_server_side_real_signals_still_found():
    cap = dict(requests=[_req("https://metrics.shop.co.uk/collect"), _req("https://abc.stape.io/g/collect"), _req("https://tagging.example.com/x")], cookies=[], console=[])
    kinds = {h for _k, h, _u in lenses.server_side([dict(cap=cap, an=dict(page_host="www.shop.co.uk"))])}
    assert {"metrics.shop.co.uk", "abc.stape.io", "tagging.example.com"} <= kinds


def test_google_tag_served_from_own_cdn_is_reported_as_such():
    cap = dict(requests=[_req("https://mosaic01.ztat.net/pnl/gtag/js?id=G-ABC", "Script")], cookies=[], console=[])
    out = lenses.server_side([dict(cap=cap, an=dict(page_host="www.zalando.co.uk"))])
    assert out and out[0][0].startswith("Google tag served")


def test_meta_api_connector_builds_server_side_report_and_hides_token():
    from gga import platformapi

    def fake(url, params=None, headers=None, timeout=0):
        class R:
            status_code = 200
            def json(self):
                if url.endswith("/stats"):
                    src = params["event_source"]
                    rows = [dict(value="Purchase", count=40 if src == "WEB_ONLY" else 30), dict(value="PageView", count=900 if src == "WEB_ONLY" else 0)]
                    return dict(data=[dict(start_time="t", aggregation="event", data=rows)])
                return dict(web=[dict(event_name="Purchase", event_match_quality=dict(composite_score=4.2), event_coverage=dict(percentage=60))])
        assert "access_token" not in (params or {})  # the token travels in a header, never in the URL
        assert headers["Authorization"] == "Bearer SECRET"
        return R()

    res = platformapi.meta_report("123456789012345", "SECRET", get=fake)
    checks = {f["check"]: f for f in res["findings"]}
    assert checks["Meta server-side events"]["status"] == "PASS"
    assert "Purchase" in res["both"] and "PageView" in res["browser_only"]
    assert checks["Meta event match quality"]["status"] == "WARN"
    assert checks["Meta deduplication rate"]["status"] == "WARN"
    assert "SECRET" not in str(res)


def test_meta_api_errors_are_readable_and_token_free():
    import pytest
    from gga import platformapi

    class R:
        status_code = 400
        def json(self):
            return dict(error=dict(message="Invalid token SECRET", code=190))
    with pytest.raises(platformapi.PlatformError) as e:
        platformapi.meta_report("123456789012345", "SECRET", get=lambda *a, **k: R())
    assert "SECRET" not in str(e.value) and "expired" in str(e.value)
    with pytest.raises(platformapi.PlatformError):
        platformapi.meta_stats("abc", "t")


def test_saved_session_formats_are_read_and_bad_ones_refused():
    import json
    import pytest
    from gga import journey
    st, note = journey.parse_session(json.dumps([dict(name="sid", value="x", domain="a.com", sameSite="no_restriction", expirationDate=1999999999.5)]))
    assert st["cookies"][0]["sameSite"] == "None" and st["cookies"][0]["expires"] == 1999999999.5 and "1 cookie" in note
    st2, _ = journey.parse_session(json.dumps(dict(cookies=[dict(name="a", value="b", url="https://a.com")], origins=[])))
    assert st2["cookies"][0]["url"] == "https://a.com"
    for bad in ("not json", "[]", json.dumps(dict(cookies="x")), json.dumps([dict(name="a")])):
        with pytest.raises(ValueError):
            journey.parse_session(bad)


def test_google_ads_ui_export_with_title_lines_totals_and_utf16():
    from gga import evidence
    rows = ["Conversion actions performance report", "1 October 2026 - 31 October 2026", "Conversion action\tConversion source\tConversions\tAll conv.",
            "Purchase\tWebsite\t1,234.50\t1,300.00", "Lead form submit\tImport\t210\t210", "Add to cart\tWebsite\t--\t5,430", "Total: Account\t--\t1,444.5\t6,940"]
    for blob in ("\r\n".join(rows).encode("utf-16"), "\r\n".join(rows).encode("utf-8")):
        r = evidence.analyze_platform_csv(blob, "google-ads-conversions.csv")
        assert r["platform"] == "Google Ads" and [e[0] for e in r["events"]] == ["Add to cart", "Purchase", "Lead form submit"]
        assert r["by_source"] == {"browser": 6664, "server": 210}


def test_meta_events_manager_export_ignores_total_row_and_names_meta():
    from gga import evidence
    csv_text = "Event name,Connection method,Count,Deduplicated\nPurchase,Browser,1200,\nPurchase,Server,1100,\nPageView,Browser,50000,\nLead,Server,40,\nTotal,,52340,"
    r = evidence.analyze_platform_csv(csv_text.encode(), "events-manager.csv")
    assert r["platform"] == "Meta" and r["both"] == ["Purchase"] and r["server_only"] == ["Lead"] and "unknown" not in r["by_source"]


def test_event_scan_lists_events_written_in_page_scripts():
    from gga import eventscan
    js = b"gtag('event','add_to_cart',{});dataLayer.push({event:'form_submit'});fbq('trackCustom','Lead');dataLayer.push({event:'gtm.js'})"
    cap = dict(requests=[dict(url="https://shop.com/app.js", host="shop.com", type="Script", third_party=False),
                         dict(url="https://www.googletagmanager.com/gtag/js?id=G-1", host="www.googletagmanager.com", type="Script", third_party=True),
                         dict(url="https://shop.com/logo.png", host="shop.com", type="Image")])
    calls = []

    def fake(u, limit=0):
        calls.append(u)
        return 200, u, js, ""
    r = eventscan.scan(cap, fetch=fake)
    assert calls == ["https://shop.com/app.js"]  # vendor library files and images are not read
    assert {(p, e) for p, e, _n, _f in r["events"]} == {("GA4 / gtag", "add_to_cart"), ("dataLayer", "form_submit"), ("Meta Pixel", "Lead")}


def test_server_proof_event_id_handoff_and_server_cookies():
    cap = dict(requests=[dict(url="https://www.facebook.com/tr/?id=1&ev=Purchase&eid=abc12345xyz&dl=x", host="www.facebook.com", type="Image", method="GET"),
                         dict(url="https://shop.com/collect", host="shop.com", type="Fetch", method="POST", post='{"event_id":"abc12345xyz","name":"Purchase"}'),
                         dict(url="https://shop.com/other", host="shop.com", type="Fetch", method="POST", post='{"x":1}')],
               cookies=[dict(name="FPID", domain=".shop.com", httpOnly=True), dict(name="_fbp", domain=".shop.com", httpOnly=False), dict(name="_ga", domain=".shop.com", httpOnly=True)])
    sp = lenses.server_proof([dict(cap=cap)])
    assert sp["handoff"] == [("abc12345xyz", "shop.com", "Meta Pixel")]
    assert [c[0] for c in sp["cookies"]] == ["FPID", "_ga"]
    assert lenses.server_proof([dict(cap=dict(requests=[], cookies=[]))]) == dict(handoff=[], cookies=[])


def test_basis_column_and_code_events_reach_the_reports():
    from gga import consultant, fulldata
    assert consultant.basis("Meta event match quality") == "Inferred from the site; platform data needed to confirm"
    assert consultant.basis("Meta event match quality", True) == "Platform data"
    assert consultant.basis("Meta event ID for deduplication") == "Confirmed from the site"
    an = dict(page_host="shop.com", static_events=dict(events=[["GA4 / gtag", "add_to_cart", 2, "app.js"]], notes=["floor"], scripts=1, scanned=1, failed=0))
    cap = dict(requests=[], cookies=[], console=[], datalayer=[], csp=[], doc_headers={}, final_url="https://shop.com/")
    page = dict(url="https://shop.com/", cap=cap, an=an)
    f = [dict(scope="PAGE", account="a", entity="e", entity_id="e", check="Meta event match quality", status="WARN", detail="x")]
    doc = consultant.build(f, dict(url="https://shop.com/"), cap, an, {}, dict(complete=True, pages=[page]))
    text = consultant.to_markdown(doc)
    assert "Events written into the page code" in text and "add_to_cart" in text and "platform data needed to confirm" in text
    import io
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(fulldata.to_xlsx(f, [page], None, [])))
    assert "Code events" in wb.sheetnames
