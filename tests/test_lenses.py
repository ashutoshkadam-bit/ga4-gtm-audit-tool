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
