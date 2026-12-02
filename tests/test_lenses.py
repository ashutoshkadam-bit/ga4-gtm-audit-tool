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
